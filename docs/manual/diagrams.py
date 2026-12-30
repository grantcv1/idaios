"""The drawings in the manual, as SVG.  build.py writes them beside the pictures."""

SANS = 'Nimbus Sans, Liberation Sans, sans-serif'
MONO = 'Liberation Mono, monospace'
GRAY, INK, ACCENT = '#c9c9c4', '#111', '#8a3312'


def text(x, y, s, size=10, anchor='middle', weight='normal', font=SANS, fill=INK):
    s = s.replace('&', '&amp;').replace('<', '&lt;')
    return (
        f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}" '
        f'font-family="{font}" fill="{fill}">{s}</text>'
    )


def rect(x, y, w, h, fill='#fff', stroke=INK, sw=1, dash=''):
    d = f' stroke-dasharray="{dash}"' if dash else ''
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>'


def oval(x, y, s, rx=40, ry=16, size=9.5):
    return f'<ellipse cx="{x}" cy="{y}" rx="{rx}" ry="{ry}" fill="#fff" stroke="{INK}"/>' + text(
        x, y + size * 0.35, s, size, weight='bold'
    )


def box(x, y, s, w=74, h=24, size=9.5, fill='#fff', ink=INK):
    return rect(x - w / 2, y - h / 2, w, h, fill) + text(
        x, y + size * 0.35, s, size, weight='bold', fill=ink
    )


def line(x1, y1, x2, y2, sw=1, stroke=INK, dash=''):
    d = f' stroke-dasharray="{dash}"' if dash else ''
    return (
        f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{stroke}" stroke-width="{sw}"{d}/>'
    )


def arrow(x1, y1, x2, y2, sw=1, stroke=INK, dash=''):
    from math import atan2, cos, sin

    a = atan2(y2 - y1, x2 - x1)
    bx, by = x2 - 7 * cos(a), y2 - 7 * sin(a)
    px, py = 3 * sin(a), -3 * cos(a)
    return (
        line(x1, y1, bx, by, sw, stroke, dash)
        + f'<polygon points="{x2:.1f},{y2:.1f} {bx + px:.1f},{by + py:.1f} {bx - px:.1f},{by - py:.1f}" fill="{stroke}"/>'
    )


def svg(w, h, *parts, gray=True):
    back = rect(0.5, 0.5, w - 1, h - 1, GRAY) if gray else ''
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'viewBox="0 0 {w} {h}" width="{w}" height="{h}">{back}{"".join(parts)}</svg>'
    )


def layers():
    p, y = [], 14
    for name, what, fill in (
        ('Programs', 'Aegis commands, your scripts, Linux programs', '#fff'),
        ('Display Manager and shell', 'windows, pads and keys; commands and scripts', '#fff'),
        ('The network', 'one tree of names, //, for all the nodes', '#fff'),
        ('Ubuntu Linux', 'the disks, the screen, the processor', '#e9e9e4'),
    ):
        p += [
            rect(20, y, 340, 38, fill),
            text(190, y + 16, name, 11, weight='bold'),
            text(190, y + 30, what, 9),
        ]
        y += 44
    return svg(380, y + 8, *p)


def tree():
    p = [oval(250, 26, '//', 34), text(296, 29, '(network root directory)', 8.5, 'start')]
    xs = (92, 250, 408)
    for x, n in zip(xs, ('node_7ffa', 'node_32d8', 'node_4e0')):
        p += [arrow(250 + (x - 250) * 0.12, 42, x + (250 - x) * 0.1, 70), oval(x, 86, n, 42)]
    p.append(text(456, 89, '(entry', 8.5, 'start') + text(456, 99, 'directories)', 8.5, 'start'))
    p += [
        arrow(82, 102, 58, 126),
        arrow(102, 102, 140, 126),
        oval(48, 142, 'user', 34),
        oval(148, 142, 'tmp', 34),
    ]
    p += [
        arrow(250, 102, 250, 126),
        oval(250, 142, 'etc', 34),
        arrow(408, 102, 408, 126),
        oval(408, 142, 'tmp', 34),
    ]
    p += [arrow(48, 158, 48, 182), oval(48, 198, 'grant', 34)]
    p += [
        arrow(250, 158, 250, 184),
        box(250, 198, 'hosts'),
        arrow(408, 158, 408, 184),
        box(408, 198, 'sorted'),
    ]
    p += [
        arrow(44, 214, 42, 240),
        arrow(62, 212, 126, 240),
        oval(42, 256, 'projects', 36),
        box(140, 254, 'todo.txt'),
    ]
    p += [arrow(42, 272, 42, 296), box(42, 310, 'a.txt')]
    p += [
        rect(290, 262, 210, 52, '#fff'),
        oval(330, 288, '', 24, 11),
        text(360, 291, 'Directories', 9, 'start'),
        rect(422, 280, 30, 16),
        text(458, 291, 'Files', 9, 'start'),
    ]
    return svg(516, 334, *p)


def path():
    p, x = [], 22
    parts = (
        ('//', 'Start at the', 'network root'),
        ('node_7ffa', 'Go to this', 'node'),
        ('/user', 'In its entry', 'directory, find', 'this directory'),
        ('/grant', 'In that,', 'find this one'),
        ('/todo.txt', 'And in that,', 'find this file'),
    )
    for s, *why in parts:
        w = len(s) * 10.8
        p.append(text(x, 34, s, 18, 'start', 'bold', MONO, ACCENT))
        mid = x + w / 2
        n = parts.index((s, *why))
        cx = 48 + n * 94
        p += [line(x + 2, 41, x + w - 2, 41, 1.2), arrow(cx, 82, mid, 46)]
        p.append(rect(cx - 44, 82, 88, 48))
        for k, t in enumerate(why):
            p.append(text(cx, 98 + k * 12 + (0 if len(why) > 2 else 5), t, 8.5))
        x += w
    return svg(472, 142, *p)


def keyrow(names, x0, y, w=44, h=46, gap=4):
    p = []
    for i, (f, up, low) in enumerate(names):
        x = x0 + i * (w + gap) + (i // 4) * 8
        p += [
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" fill="#fff" stroke="{INK}"/>',
            text(x + w / 2, y + 17, up, 7.4, weight='bold'),
            line(x + 7, y + 23, x + w - 7, y + 23, 0.5),
            text(x + w / 2, y + 35, low, 7.4, weight='bold'),
            text(x + w / 2, y + h + 12, f, 8.5),
        ]
    return p


FROW = (
    ('F1', 'SHELL', 'CMD'),
    ('F2', 'CUT', 'COPY'),
    ('F3', 'UNDO', 'PASTE'),
    ('F4', 'MOVE', 'GROW'),
    ('F5', 'INS', 'MARK'),
    ('F6', 'key card', 'LINE DEL'),
    ('F7', 'REDO', 'CHAR DEL'),
    ('F8', 'earlier', 'AGAIN'),
    ('F9', 'this name', 'READ'),
    ('F10', 'SAVE', 'EDIT'),
    ('F11', 'ABORT', 'EXIT'),
    ('F12', 'HELP', 'HOLD'),
)


def fkeys():
    return svg(
        618,
        104,
        *keyrow(FROW, 14, 14),
        text(309, 94, 'Upper name: with SHIFT.   Lower name: alone.', 8.5),
    )


def keypad():
    p, u = [], 54
    keys = [
        (0, 0, 1, 1, '', 'Num Lock', 'not used'),
        (1, 0, 1, 1, 'SHELL', 'CMD', '/'),
        (2, 0, 1, 1, '', 'line end', '*'),
        (3, 0, 1, 1, 'MOVE', 'GROW', '-'),
        (0, 1, 1, 1, '', 'scroll left', '7'),
        (1, 1, 1, 1, 'scroll line', 'up', '8'),
        (2, 1, 1, 1, '', 'scroll right', '9'),
        (3, 1, 1, 2, 'CUT', 'COPY', '+'),
        (0, 2, 1, 1, '', 'left', '4'),
        (1, 2, 1, 1, '', 'NEXT WNDW', '5'),
        (2, 2, 1, 1, '', 'right', '6'),
        (0, 3, 1, 1, 'top line', 'page up', '1'),
        (1, 3, 1, 1, 'scroll line', 'down', '2'),
        (2, 3, 1, 1, 'bottom line', 'page down', '3'),
        (3, 3, 1, 2, 'UNDO', 'PASTE', 'Enter'),
        (0, 4, 2, 1, 'INS', 'MARK', '0'),
        (2, 4, 1, 1, 'REDO', 'CHAR DEL', '.'),
    ]
    for x, y, w, h, up, low, cap in keys:
        X, Y, W, H = 12 + x * u, 12 + y * u, w * u - 4, h * u - 4
        mid = Y + H / 2
        p += [
            f'<rect x="{X}" y="{Y}" width="{W}" height="{H}" rx="4" fill="#fff" stroke="{INK}"/>',
            text(X + 5, Y + H - 5, cap, 7, 'start', fill='#666'),
            text(X + W / 2, mid + (5 if up else 0), low, 7.4, weight='bold'),
        ]
        if up:
            p += [
                text(X + W / 2, mid - 9, up, 7.4, weight='bold'),
                line(X + 8, mid - 5, X + W - 8, mid - 5, 0.5),
            ]
    return svg(24 + 4 * u - 4, 24 + 5 * u - 4, *p)


def screen(x, y, s=1.0):
    """A node with a display."""
    return (
        rect(x - 30 * s, y - 24 * s, 60 * s, 42 * s, '#fff')
        + rect(x - 25 * s, y - 19 * s, 50 * s, 32 * s, '#111')
        + rect(x - 22 * s, y - 16 * s, 24 * s, 18 * s, '#dce8cc')
        + rect(x - 14 * s, y - 10 * s, 26 * s, 17 * s, '#f0ead2')
        + rect(x - 25 * s, y + 10 * s, 50 * s, 3 * s, '#f0ead2', 'none')
        + rect(x - 10 * s, y + 18 * s, 20 * s, 5 * s, '#fff')
        + rect(x - 34 * s, y + 26 * s, 68 * s, 8 * s, '#fff')
    )


def small(x, y):
    """A node without one."""
    return (
        rect(x - 30, y - 9, 60, 26, '#fff')
        + ''.join(rect(x - 24 + i * 9, y + 6, 6, 5, '#111') for i in range(3))
        + f'<circle cx="{x + 22}" cy="{y - 1}" r="2" fill="{ACCENT}"/>'
    )


def network():
    p = [line(30, 34, 486, 34, 3), text(30, 24, 'Your local network', 9, 'start')]
    for x, nid, what in (
        (100, '7FFA', ('with a screen;', 'you are here')),
        (258, '32D8', ('no screen;', 'runs a container')),
        (416, '4E0', ('no screen;', 'holds the backups')),
    ):
        p += [line(x, 34, x, 74, 1.5)]
        p.append(screen(x, 98) if nid == '7FFA' else small(x, 104))
        p += [text(x, 152, '//node_' + nid.lower(), 10.5, weight='bold', font=MONO)]
        p += [text(x, 168 + k * 12, w, 9) for k, w in enumerate(what)]
    p += [line(288, 108, 298, 108, 1), box(331, 108, 'docker_ae35', 66, 20, 8)]
    return svg(516, 192, *p)


def home():
    p = []
    for x, nid in ((90, '7ffa'), (258, '32d8'), (426, '4e0')):
        p += [
            rect(x - 72, 14, 144, 176, '#dcdcd7'),
            text(x, 32, '//node_' + nid, 10, weight='bold', font=MONO),
            oval(x, 62, '/user/grant', 44, 15, 9),
        ]
    p += [
        arrow(90, 77, 90, 118, 1.5, ACCENT),
        arrow(226, 74, 148, 126, 1.5, ACCENT),
        arrow(390, 72, 152, 138, 1.5, ACCENT),
    ]
    p += [
        rect(26, 120, 128, 58, '#fff'),
        text(90, 135, 'Your files', 10, weight='bold'),
        text(90, 149, 'projects   names', 8.5),
        text(90, 162, 'report.txt   todo.txt', 8.5),
    ]
    p += [
        text(258, 164, 'The same files,', 8.5),
        text(258, 176, 'by the same name', 8.5),
        text(426, 164, 'The same files,', 8.5),
        text(426, 176, 'by the same name', 8.5),
    ]
    return svg(516, 204, *p)


def number(x, y, n):
    return (
        f'<circle cx="{x}" cy="{y}" r="15" fill="#fff" stroke="{ACCENT}" stroke-width="2.5"/>'
        + text(x, y + 6.5, str(n), 18, weight='bold', fill=ACCENT)
    )


def shown(picture, w, h, marks, below=0):
    p = [f'<image xlink:href="{picture}" href="{picture}" x="0" y="0" width="{w}" height="{h}"/>']
    for n, (x, y), (tx, ty) in marks:
        p += [
            line(x, y, tx, ty, 2.5, ACCENT),
            f'<circle cx="{tx}" cy="{ty}" r="3.5" fill="{ACCENT}"/>',
            number(x, y, n),
        ]
    return svg(w, h + below, *p, gray=False)


def initial(folder):
    return shown(
        folder + 'f_first.png',
        1024,
        800,
        [
            (1, (690, 60), (330, 106)),
            (2, (690, 330), (430, 330)),
            (3, (690, 660), (480, 758)),
            (4, (120, 690), (26, 754)),
            (5, (250, 725), (150, 786)),
            (6, (640, 730), (580, 786)),
            (7, (880, 730), (940, 786)),
        ],
    )


def strip(folder):
    p = [
        f'<image xlink:href="{folder}f_strip.png" href="{folder}f_strip.png" x="0" y="0" width="1024" height="24"/>'
    ]
    for x, s in ((270, 'DM input window'), (578, 'alarm window'), (810, 'DM output window')):
        p += [line(x, 26, x, 40, 2), text(x, 58, s, 17)]
    return svg(1024, 66, *p, gray=False)


def all_of_them(folder):
    return {
        'layers': layers(),
        'tree': tree(),
        'path': path(),
        'fkeys': fkeys(),
        'keypad': keypad(),
        'network': network(),
        'home': home(),
        'f_initial': initial(folder),
        'f_strip': strip(folder),
    }
