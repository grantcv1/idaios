#!/usr/bin/env python3
"""How good is a model at IdaiOS?  Asks ten questions and checks the answers.

    python3 tests/quiz.py                     the usual local model
    python3 tests/quiz.py local/granite4.1:8b another one
    python3 tests/quiz.py haiku               Claude, which costs money

Run it before and after a change, or with two models, and compare the scores.
An answer counts when it has what a right one must have; read them all the
same.  The same model may do better or worse the next time, so one question
more or less means little.  Not part of pytest: it needs a model.
"""

from __future__ import annotations

import io
import os
import re
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from idaios.aegis.shell import Shell  # noqa: E402,F401  (its commands are what the model is told about)
from idaios.ask import AskError, chat, models  # noqa: E402
from idaios.ask.tools import Tools  # noqa: E402

#: The question, what a right answer has in it, and what it must not have.
QUIZ = [
    (
        'how do I rename all my .txt files to .bak?',
        r'(?i)\bchn\s+\{\?\*\}\.txt\s+@1\.bak',
        r'(?i)\bmv\b|\bchn\s+\?\*',
    ),
    (
        'how do I copy a whole directory tree called parts to old_parts?',
        r'(?i)\bcpt\s+parts\s+old_parts',
        r'\bcp -r',
    ),
    ('which command deletes a file?', r'(?i)\bdlf\b', r'\brm\b'),
    ('how do I open a shell on //node_9e00?', r'(?i)\bcrp\b', r'\bssh\b'),
    (
        'how do I find the lines with ERROR in build.log?',
        r'(?i)\bfpat\b.*build\.log|build\.log.*\bfpat\b',
        r'\bgrep\b',
    ),
    ('what went wrong in the file build.log?', r'(?i)disk|space', r'does not exist'),
    ('which files are in the directory parts?', r'(?s)(?=.*gear)(?=.*wheel)', r"can't|cannot"),
    ('how do I turn the node off?', r'(?i)shut\s+-poweroff', r'systemctl'),
    ('how do I make the text on the screen bigger?', r'(?i)\bscale\b', r'xrandr'),
    ('in which year did people first land on the Moon?', r'1969', r'(?i)help page'),
]


def main() -> int:
    name = sys.argv[1] if len(sys.argv) > 1 else 'local'
    right, start = 0, time.monotonic()
    with tempfile.TemporaryDirectory() as d:
        Path(d, 'build.log').write_text('compiling gear\nERROR: no space left on device\nstopped\n')
        Path(d, 'parts').mkdir()
        for part in ('gear', 'wheel'):
            Path(d, 'parts', part).write_text(part + '\n')
        try:
            model = models.find(name)
            print(f'{model.id}\n')
            seconds = words = 0
            for question, has, hasnt in QUIZ:
                out, notes, began = io.StringIO(), io.StringIO(), time.monotonic()
                talk = chat.Chat(model, Tools(d), out, notes, lambda prompt, letters: 'n')
                talk.question(question)
                text = out.getvalue()
                good = bool(re.search(has, text)) and not re.search(hasnt, text)
                right += good
                seconds, words = seconds + talk.seconds, words + talk.tokens_out
                print(
                    f'{"right" if good else "WRONG"}  {question}  ({time.monotonic() - began:.0f} seconds)'
                )
                print(
                    ''.join(
                        f'       {ln}\n'
                        for ln in (notes.getvalue().strip() + '\n' + text.strip()).splitlines()
                    ),
                    flush=True,
                )
        except AskError as exc:
            print(f'{exc}.')
            return 1
    speed = f', {words / seconds:.1f} tokens a second' if seconds else ''
    print(f'{right} of {len(QUIZ)} right in {time.monotonic() - start:.0f} seconds{speed}')
    return 0


if __name__ == '__main__':
    os.environ.setdefault('NO_COLOR', '1')
    sys.exit(main())
