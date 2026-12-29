"""What Ollama, which runs the local model, would say."""


def says(text='', calls=(), done='stop', **more):
    """The rows Ollama streams for one answer."""
    rows = [{'message': {'role': 'assistant', 'content': ch}} for ch in text]
    rows += [
        {
            'message': {
                'role': 'assistant',
                'content': '',
                'tool_calls': [{'function': {'name': n, 'arguments': a}}],
            }
        }
        for n, a in calls
    ]
    return [
        *rows,
        {
            'message': {'content': ''},
            'done': True,
            'done_reason': done,
            'prompt_eval_count': 100,
            'eval_count': 20,
            'eval_duration': 2000000000,
        }
        | more,
    ]


class Ollama:
    def __init__(self):
        self.models = [
            {'name': 'tiny:latest', 'size': 5e8},
            {'name': 'granite4.1:3b', 'size': 2.1e9},
        ]
        self.can = ['completion', 'tools', 'thinking']
        self.replies, self.asked, self.loaded = [], [], []
