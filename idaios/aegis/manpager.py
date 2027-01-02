"""The pager that ``man`` has in a shell pad: its page goes to the DM's help window, like those
that HELP shows, and not into the transcript.

``man`` starts it only if it would write to the pad itself, so a pipe or a file gets the page
as ever.  Git's ``help`` and other programs that run ``man`` come here too.
"""

import base64
import os
import re
import sys

from .commands.help import plain_text
from .shell import dm_note


def main() -> None:
    page = sys.stdin.buffer.read()
    token = os.environ.get('IDAIOS_DM', '')
    if not (token and sys.stdout.isatty() and page.strip()):
        sys.stdout.buffer.write(page)
        return
    # man says which one it is, such as "git-switch(1)"
    name = re.sub(r'\(.*|[^\w .+-]', '', os.environ.get('MAN_PN', ''))
    text = plain_text(page.decode('utf-8', 'replace'))
    said = base64.b64encode(text.encode()).decode()  # the DM may be on another node
    print(dm_note(token, 'help', f'man {name};{said}'), end='', flush=True)


if __name__ == '__main__':
    main()
