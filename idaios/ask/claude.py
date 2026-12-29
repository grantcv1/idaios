"""Claude, over the internet.  The only file here that knows Anthropic's service.

Each request carries the whole conversation: the service keeps none of it for us.
What Claude sent is given back exactly as it came, because its thinking is only
good in the conversation it belongs to.
"""

from __future__ import annotations

import re

from . import AskError, api_key
from .models import Answers, Asked, Call, Entry, Model, Said, Show

NO_KEY = (
    'there is no API key yet.  Get one at platform.claude.com, then type ASK -KEY.\n'
    'HELP ASK has the steps.  Or ask a model of your own with ASK -MODEL local'
)
NOT_INSTALLED = (
    "the anthropic package isn't installed.  Run install/install.sh in the IdaiOS folder once"
)
#: When a safety check stops an answer, let the service try the model it advises
#: for that.  Haiku has no such stand-in.
FALLBACK = 'server-side-fallback-2026-07-01'


#: Dollars for a million tokens: read, kept in the cache, read from the cache,
#: written.  From platform.claude.com/docs/en/about-claude/pricing.
PRICES_FROM = 'December 2026'
PRICES = {
    'claude-fable-5-2': (8, 10, 0.20, 40),
    'claude-opus-5-6': (4, 5, 0.20, 20),
    'claude-opus-5-5': (4, 5, 0.20, 20),
    'claude-opus-5': (5, 6.25, 0.50, 25),
    'claude-sonnet-5-6': (2, 2.50, 0.10, 10),
    'claude-sonnet-5-5': (2, 2.50, 0.10, 10),
    'claude-sonnet-5': (2, 2.50, 0.20, 10),
    'claude-haiku-5-5': (0.10, 0.125, 0.01, 0.50),
    'claude-haiku-4-5': (1, 1.25, 0.10, 5),
}
#: Haiku 5.5 costs more when what it is given is over this many tokens.
LONG = 100_000
LONG_PRICES = {'claude-haiku-5-5': (0.50, 0.625, 0.05, 2.50)}


def cost(model: str, fresh: int, kept: int, cached: int, out: int) -> float | None:
    """About what one request came to, in dollars; None for a model not in the list."""
    name = re.sub(r'-\d{8}$', '', model)
    prices = PRICES.get(name)
    if prices and fresh + kept + cached > LONG:
        prices = LONG_PRICES.get(name, prices)
    if prices is None:
        return None
    return sum(n * p for n, p in zip((fresh, kept, cached, out), prices)) / 1_000_000


def library():
    try:
        import anthropic
    except ImportError:
        raise AskError(NOT_INSTALLED) from None
    return anthropic


def explain(exc: Exception) -> AskError:
    """What went wrong, in words for the person."""
    anthropic = library()
    if isinstance(exc, anthropic.AuthenticationError):
        return AskError("Anthropic doesn't accept the API key.  ASK -KEY takes a new one")
    if isinstance(exc, anthropic.PermissionDeniedError):
        return AskError(f'the API key may not do this: {exc.message}')
    if isinstance(exc, anthropic.NotFoundError):
        return AskError('Anthropic has no model by that name')
    if isinstance(exc, anthropic.RateLimitError):
        return AskError('too many requests for now.  Wait a minute and ask again')
    if isinstance(exc, anthropic.APIStatusError):
        if 'credit balance' in str(exc.message):
            return AskError(
                'the Anthropic account has no credit left.  Add some at platform.claude.com, under Billing'
            )
        if exc.status_code >= 500:
            return AskError("Anthropic's service has trouble at the moment.  Try again in a while")
        return AskError(f'Anthropic refused the request: {exc.message}')
    if isinstance(exc, anthropic.APITimeoutError):
        return AskError('Anthropic took too long to answer')
    if isinstance(exc, anthropic.APIConnectionError):
        return AskError("can't reach Anthropic.  Is this node on the internet?")
    return AskError(f'the answer broke off: {exc}')


def test_key(key: str) -> bool:
    """Is it a key Anthropic knows?  Costs nothing.  Raises AskError when it can't tell."""
    anthropic = library()
    try:
        anthropic.Anthropic(api_key=key, timeout=20).models.list(limit=1)
    except anthropic.AuthenticationError:
        return False
    except anthropic.APIError as exc:
        raise explain(exc) from None
    return True


class Claude(Model):
    name = 'Claude'
    where = 'over the internet, to Anthropic'

    def __init__(self, model_id: str) -> None:
        self.id = model_id
        self._client = None

    def ready(self) -> None:
        self.client()

    def client(self):
        if self._client is None:
            key = api_key()
            if not key:
                raise AskError(NO_KEY)
            self._client = library().Anthropic(api_key=key)
        return self._client

    def reply(self, system: str, entries: list[Entry], tools: list, show: Show) -> Said:
        client, anthropic = self.client(), library()
        request = {
            'model': self.id,
            'max_tokens': 64000,
            'system': system,
            'messages': messages(entries),
            'tools': [
                {'name': t.name, 'description': t.description, 'input_schema': t.schema}
                for t in tools
            ],
            'output_config': {'effort': 'medium'},
            # The conversation so far is read from Anthropic's cache, at a fraction of the price.
            'cache_control': {'type': 'ephemeral'},
        }
        if 'haiku' not in self.id:
            request |= {'betas': [FALLBACK], 'fallbacks': 'default'}
        try:
            with client.beta.messages.stream(**request) as stream:
                for event in stream:
                    if event.type == 'text':
                        show.text(event.text)
                    elif (
                        event.type == 'content_block_start'
                        and event.content_block.type == 'thinking'
                    ):
                        show.thinking()
                message = stream.get_final_message()
        except anthropic.APIError as exc:
            raise explain(exc) from None
        except ValueError as exc:  # a tool call that isn't JSON
            raise explain(exc) from None
        return said(message)


def said(message) -> Said:
    text = ''.join(b.text for b in message.content if b.type == 'text')
    calls = [Call(b.id, b.name, b.input) for b in message.content if b.type == 'tool_use']
    stop = {
        'end_turn': 'done',
        'stop_sequence': 'done',
        'tool_use': 'calls',
        'refusal': 'refused',
    }.get(message.stop_reason, 'cut')
    u = message.usage
    cached, kept = u.cache_read_input_tokens or 0, u.cache_creation_input_tokens or 0
    read = u.input_tokens + cached + kept
    whole = stop in ('done', 'calls')
    return Said(
        text,
        message.model,
        calls if stop == 'calls' else [],
        stop,
        read,
        u.output_tokens,
        cost(message.model, u.input_tokens, kept, cached, u.output_tokens),
        raw=message.content if whole else None,
    )


def messages(entries: list[Entry]) -> list[dict]:
    """The conversation as Anthropic's service wants it."""
    out: list[dict] = []
    for e in entries:
        if isinstance(e, Asked):
            parts = [{'type': 'text', 'text': t} for t in (e.context, e.text) if t.strip()]
            out.append({'role': 'user', 'content': parts or '(nothing)'})
        elif isinstance(e, Answers):
            out.append(
                {
                    'role': 'user',
                    'content': [
                        {
                            'type': 'tool_result',
                            'tool_use_id': a.id,
                            'content': a.text,
                            'is_error': a.failed,
                        }
                        for a in e.items
                    ],
                }
            )
        elif e.raw:
            out.append({'role': 'assistant', 'content': e.raw})
        else:  # from a saved chat, or another maker's model
            parts = [{'type': 'text', 'text': e.text}] if e.text.strip() else []
            parts += [
                {'type': 'tool_use', 'id': c.id, 'name': c.name, 'input': c.args} for c in e.calls
            ]
            out.append(
                {'role': 'assistant', 'content': parts or [{'type': 'text', 'text': '(no answer)'}]}
            )
    return out
