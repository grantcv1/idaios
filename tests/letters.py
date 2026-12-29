"""Mail to try things on."""

import time

from idaios.mail import box

MAIL = {
    1: ('Ribbon cable', 'The ribbon cable came.', False),
    2: (
        'Parts list for the keypad',
        'The parts are in\n/tmp/parts.txt\n\nstabilizers first',
        False,
    ),
    3: ('Test', 'Test.', False),
    4: ('Model download finished', 'It took 41 minutes.', True),
}


def put(folder, n, subject, body, new=False, ago=0):
    (folder / '.new').mkdir(mode=0o700, parents=True, exist_ok=True)
    (folder / str(n)).write_text(
        f'From:     grant\nTo:       grant\nDate:     {box.long_date(time.time() - ago)}\n'
        f'Subject:  {subject}\nNode:     //node_32d8\n\n{body}\n'
    )
    if new:
        (folder / '.new' / str(n)).touch()
