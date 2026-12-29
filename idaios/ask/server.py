"""``idaios-mcp``: IdaiOS's tools for other programs, as an MCP server.

MCP (the Model Context Protocol) is an open standard by which a program such as
Claude Code finds out what tools there are, and calls them.  This server offers
the same tools ASK has, by the same rules.

It talks over its standard input and output and opens no port: whoever wants to
use it has to be able to start it, on this node or through ssh from another.
Its answers reach every node, by their // names.

What needs a person's yes is asked through the program that calls (MCP names
this elicitation).  If that program can't ask, the answer is no.
"""

# No "from __future__ import annotations": the MCP library reads these types as it goes.

import os
import sys
from typing import Annotated

from .. import __version__
from .tools import TOOLS, Question, ToolError, Tools

INSTRUCTIONS = """\
IdaiOS is an environment for Linux modelled on Apollo Domain/OS: an Aegis shell, pads (text files), and nodes that \
share one network of names under //. Its commands are its own: read a command's page with help, or find one with \
search_help, before you use it. A person is asked before anything is changed. If they say no, don't try another \
way to the same end."""


def server(tools: Tools):  # noqa: C901 - a small function for each tool, no logic of its own
    import anyio.to_thread
    from mcp.server.elicitation import AcceptedElicitation, ElicitationResult
    from mcp.server.mcpserver import Context, MCPServer
    from mcp.server.mcpserver.exceptions import ToolError as Failed
    from mcp.server.mcpserver.resolve import Elicit, Resolve
    from mcp_types import ToolAnnotations
    from pydantic import BaseModel, Field

    class Yes(BaseModel):
        go_ahead: bool = Field(description='Let it happen')

    mcp = MCPServer(
        'idaios',
        title='IdaiOS',
        version=__version__,
        instructions=INSTRUCTIONS,
        log_level='WARNING',
    )

    def look(name: str, args: dict) -> Question | None:
        problem = tools.problem(name, args)
        if problem:
            raise Failed(f'{problem}.')
        try:
            return tools.question(name, args)
        except ToolError as exc:
            raise Failed(f'{exc}.') from None

    async def consent(ctx: Context, name: str, args: dict):
        q = await anyio.to_thread.run_sync(look, name, args)
        if q is None:
            return Yes(go_ahead=True)
        able = ctx.client_capabilities and ctx.client_capabilities.elicitation
        if not able:
            raise Failed(
                "This needs a person's yes, and the program you run in can't ask for one. "
                'Tell them what you wanted to do, so that they can do it themselves.'
            )
        return Elicit(
            f'Allow this on IdaiOS: {q.title}'
            + (f' ({q.why})' if q.why else '')
            + f'?\n\n{q.detail}',
            Yes,
        )

    async def call(name: str, args: dict, answer) -> str:
        if not (isinstance(answer, AcceptedElicitation) and answer.data.go_ahead):
            raise Failed('The person said no to this.')
        try:
            return await anyio.to_thread.run_sync(tools.run, name, args)
        except ToolError as exc:
            raise Failed(f'{exc}.') from None

    def given(**args) -> dict:
        return {k: v for k, v in args.items() if v is not None}

    def tool(name: str):
        t = TOOLS[name]
        return mcp.tool(
            name=name,
            description=t.description,
            structured_output=False,
            annotations=ToolAnnotations(
                readOnlyHint=t.looks, destructiveHint=not t.looks, openWorldHint=False
            ),
        )

    def arg(name: str, param: str):
        return Field(description=TOOLS[name].params[param]['description'])

    async def may_run(ctx: Context, command: str, node: str | None = None) -> Yes | Elicit[Yes]:
        return await consent(ctx, 'run_command', given(command=command, node=node))

    async def may_read(ctx: Context, name: str, first_line: int = 1) -> Yes | Elicit[Yes]:
        return await consent(ctx, 'read_pad', given(name=name, first_line=first_line))

    async def may_write(ctx: Context, name: str, text: str) -> Yes | Elicit[Yes]:
        return await consent(ctx, 'write_pad', given(name=name, text=text))

    yes = AcceptedElicitation(data=Yes(go_ahead=True))

    @tool('run_command')
    async def run_command(
        command: Annotated[str, arg('run_command', 'command')],
        answer: Annotated[ElicitationResult[Yes], Resolve(may_run)],
        node: Annotated[str | None, arg('run_command', 'node')] = None,
    ) -> str:
        return await call('run_command', given(command=command, node=node), answer)

    @tool('read_pad')
    async def read_pad(
        name: Annotated[str, arg('read_pad', 'name')],
        answer: Annotated[ElicitationResult[Yes], Resolve(may_read)],
        first_line: Annotated[int, arg('read_pad', 'first_line')] = 1,
    ) -> str:
        return await call('read_pad', given(name=name, first_line=first_line), answer)

    @tool('write_pad')
    async def write_pad(
        name: Annotated[str, arg('write_pad', 'name')],
        text: Annotated[str, arg('write_pad', 'text')],
        answer: Annotated[ElicitationResult[Yes], Resolve(may_write)],
    ) -> str:
        return await call('write_pad', given(name=name, text=text), answer)

    @tool('help')
    async def help(topic: Annotated[str, arg('help', 'topic')]) -> str:
        return await call('help', {'topic': topic}, yes)

    @tool('search_help')
    async def search_help(words: Annotated[str, arg('search_help', 'words')]) -> str:
        return await call('search_help', {'words': words}, yes)

    @tool('list_nodes')
    async def list_nodes() -> str:
        return await call('list_nodes', {}, yes)

    return mcp


def main() -> int:
    if sys.argv[1:]:
        print(
            'idaios-mcp: an MCP server on standard input and output.  HELP MCP in IdaiOS says how to use it.'
        )
        return 0 if sys.argv[1:] in (['-h'], ['--help']) else 2
    os.chdir(os.path.expanduser('~'))
    from ..aegis.shell import Shell

    Shell()  # the commands register themselves
    try:
        mcp = server(Tools(os.getcwd()))
    except ImportError as exc:
        sys.stderr.write(f'idaios-mcp: {exc}.  Run install/install.sh in the IdaiOS folder once.\n')
        return 1
    mcp.run('stdio')
    return 0


if __name__ == '__main__':
    sys.exit(main())
