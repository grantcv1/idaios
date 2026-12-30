#!/usr/bin/env python3
"""The IdaiOS keyboard map for a Samsung Galaxy Book5 Pro 14":  python3 galaxy_book5.py

Writes galaxy-book5-pro-14.pdf (US Letter, landscape) and a .png beside itself.
Key positions were measured on a straight-down photo of the NP940XHA-KG3US (US keyboard);
the function-key row is drawn taller than it is, to hold the legends. The legends follow
SYS/DM/STD_KEYS, HELP DM_KEYS and HELP DM_EDIT, IdaiOS version 0.39.
Needs Node with Playwright (Chromium).
"""

import os
import subprocess
from html import escape

from logo import logo

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1056, 816  # US Letter at 96 dpi
APOLLO, OURS, PLAIN, WIN = '#cfdccb', '#f3dfb4', '#fff', '#d9d9d9'
BLUE, GRAY, RED = '#1c4f8a', '#666', '#a33a12'
S = 0.79  # photo pixels to page pixels
X0, Y0 = 42 - 63 * S, 112.0
out = []


def text(x, y, s, size, weight=500, anchor='start', fill='#1c1c1c'):
    out.append(
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" '
        f'text-anchor="{anchor}" fill="{fill}">{escape(s)}</text>'
    )


def rect(x, y, w, h, fill, r=4, stroke='#444'):
    out.append(
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r}" '
        f'fill="{fill}" stroke="{stroke}"/>'
    )


F = [
    ('CMD', 'SHELL'),
    ('COPY', 'CUT'),
    ('PASTE', 'UNDO'),
    ('GROW', 'MOVE'),
    ('MARK', 'INS'),
    ('LINE|DEL', 'key card *'),
    ('CHAR|DEL', 'REDO *'),
    ('AGAIN', 'last cmd'),
    ('READ', 'at cursor'),
    ('EDIT', 'SAVE'),
    ('EXIT', 'ABORT'),
    ('HOLD', 'HELP'),
]
# Ctrl with a letter; * marks an extension of Aegis, + what isn't in the 1987 manuals
CTRL = {
    'Q': 'stop|program',
    'W': 'delete|word *',
    'R': 'search|again',
    'T': 'top of|pad',
    'Y': 'EXIT',
    'U': 'search|back',
    'I': 'ICON +',
    'O': 'paste',
    'P': 'POP',
    'A': 'hold each|screen',
    'S': 'hold *',
    'F': 'redraw',
    'G': 'last|output *',
    'J': 'real tab *',
    'K': 'next line',
    'L': 'window|before',
    'Z': 'end of|file',
    'X': 'cancel|mark',
    'C': 'copy',
    'V': 'latest|output',
    'B': 'bottom|of pad',
    'N': 'ABORT',
    'M': 'read-only',
}
FH = 58  # height of the function-key row here
ROW = [Y0, Y0 + FH + 7]
for _ in range(4):
    ROW.append(ROW[-1] + 66)
KH = 59


def key(a, b, row, cap, fill=PLAIN, h=None, dy=0):
    x, y, w = X0 + a * S, ROW[row] + dy, (b - a) * S
    rect(x, y, w, h or (FH if row == 0 else KH), fill)
    if cap:
        text(x + 5, y + 11.5, cap, 9, 500, fill=GRAY)
    return x, y, w


def legends(x, y, w, h, low, up='', size=9.6):
    parts = low.split('|')
    if up:
        text(
            x + w / 2,
            y + h - 18 - (len(parts) - 1) * (size + 0.6),
            up,
            size - 1.2,
            500,
            'middle',
            '#333',
        )
    for i, p in enumerate(parts):
        text(x + w / 2, y + h - 6 - (len(parts) - 1 - i) * (size + 0.6), p, size, 700, 'middle')


def letter(a, row, ch):
    x, y, w = key(a, a + 77, row, '')
    text(x + 6, y + 16, ch, 13, 500, fill=GRAY)
    parts = CTRL.get(ch, '').split('|')
    for i, p in enumerate(parts):
        if p:
            text(x + w / 2, y + KH - 8 - (len(parts) - 1 - i) * 10.5, p, 9.6, 700, 'middle', BLUE)


def keyboard():
    rect(X0 + 63 * S - 11, Y0 - 11, 1230 * S + 22, ROW[5] + KH - Y0 + 22, '#e9e6df', 9, '#888')
    p = 77.45
    x, y, w = key(63, 132, 0, 'Esc', OURS)
    legends(x, y, w, FH, 'input|line *')
    for i, (low, up) in enumerate(F):
        x, y, w = key(63 + (i + 1) * p, 132 + (i + 1) * p, 0, f'F{i + 1}', OURS)
        legends(x, y, w, FH, low, up)
    x, y, w = key(63 + 13 * p, 132 + 13 * p, 0, 'Insert', OURS)
    text(x + 5, y + 22, 'Prt Sc', 9, 500, fill=GRAY)
    legends(x, y, w, FH, 'INS')
    x, y, w = key(63 + 14 * p, 132 + 14 * p, 0, 'Del', OURS)
    legends(x, y, w, FH, 'CHAR|DEL')
    x, y, w = key(63 + 15 * p, 132 + 15 * p, 0, '', WIN)
    for i, t in enumerate(('power,', 'finger-', 'print')):
        text(x + w / 2, y + 22 + i * 11, t, 8.6, 500, 'middle', GRAY)

    u = 85.6
    key(63, 133, 1, '`')
    for i, c in enumerate('1234567890-='):
        key(142 + i * u, 219 + i * u, 1, c)
    key(1168, 1293, 1, 'Backspace')
    x, y, w = key(63, 168, 2, 'Tab')
    text(x + w / 2, y + KH - 18.5, 'NEXT', 9.6, 700, 'middle', BLUE)
    text(x + w / 2, y + KH - 8, 'WNDW *', 9.6, 700, 'middle', BLUE)
    for i, c in enumerate('QWERTYUIOP'):
        letter(177.5 + i * u, 2, c)
    key(177.5 + 10 * u, 254.5 + 10 * u, 2, '[')
    key(177.5 + 11 * u, 254.5 + 11 * u, 2, ']')
    key(1204, 1293, 2, '\\')
    key(63, 197, 3, 'Caps Lock')
    for i, c in enumerate('ASDFGHJKL'):
        letter(206 + i * u, 3, c)
    key(206 + 9 * u, 283 + 9 * u, 3, ';')
    key(206 + 10 * u, 283 + 10 * u, 3, "'")
    key(1147, 1293, 3, 'Enter')
    key(63, 240, 4, 'Shift')
    for i, c in enumerate('ZXCVBNM'):
        letter(249 + i * u, 4, c)
    for i, c in enumerate(',./'):
        key(249 + (7 + i) * u, 326 + (7 + i) * u, 4, c)
    key(1104, 1293, 4, 'Shift')
    x, y, w = key(63, 155, 5, 'Ctrl')
    text(x + w / 2, y + KH - 18.5, 'the blue', 9.6, 700, 'middle', BLUE)
    text(x + w / 2, y + KH - 8, 'legends', 9.6, 700, 'middle', BLUE)
    x, y, w = key(163, 240, 5, 'Fn')
    for i, t in enumerate(('the red', 'legends')):
        text(x + w / 2, y + KH - 18.5 + i * 10.5, t, 9.6, 700, 'middle', RED)
    x, y, w = key(249, 326, 5, 'Windows', WIN)
    text(x + w / 2, y + KH - 8, 'Start', 8.8, 500, 'middle', GRAY)
    key(334, 411, 5, 'Alt')
    key(420, 847, 5, '')
    key(856, 932, 5, 'Alt')
    x, y, w = key(941, 1018, 5, 'Copilot', WIN)
    text(x + w / 2, y + KH - 8, 'Windows', 8.8, 500, 'middle', GRAY)

    hh = 28
    for a, b, dy, arrow, fn in (
        (1026, 1110, 31, '◀', '❘◀—'),
        (1118, 1201, 0, '▲', 'page ▲'),
        (1118, 1201, 31, '▼', 'page ▼'),
        (1210, 1293, 31, '▶', '—▶❘'),
    ):
        x, y, w = key(a, b, 5, '', OURS, hh, dy)
        text(x + 13, y + 19, arrow, 12, 700, 'middle')
        text(x + w - 5, y + 18, fn, 8.8, 700, 'end', RED)


def swatch(x, y, fill, label):
    rect(x, y - 9, 12, 12, fill, 2)
    text(x + 17, y + 1, label, 9.6)


def apollo(x0, y0):
    """The low-profile Apollo's left-hand block; each key says where it is on this laptop."""
    rows = [
        [('F5', 'MARK'), ('F6', 'LINE DEL'), ('F7', 'CHAR DEL')],
        [('F2', 'COPY'), ('F3', 'PASTE'), ('F4', 'GROW')],
        [('Fn ◀', '❘◀—'), ('F1', 'CMD'), ('Fn ▶', '—▶❘')],
        [('Shift ◀', '◀ scroll'), ('▲', '▲'), ('Shift ▶', 'scroll ▶')],
        [('◀', '◀'), ('Ctrl Tab', 'NEXT WNDW'), ('▶', '▶')],
        [('Fn ▲', 'page ▲'), ('▼', '▼'), ('Fn ▼', 'page ▼')],
    ]
    kw, kh = 70, 29.5
    rect(x0 - 7, y0 - 7, 3 * kw + 11, 6 * kh + 11, '#e9e6df', 8, '#888')
    for r, row in enumerate(rows):
        for c, (here, name) in enumerate(row):
            x, y = x0 + c * kw, y0 + r * kh
            rect(x, y, kw - 3, kh - 3, APOLLO)
            text(x + (kw - 3) / 2, y + 11, name, 8.2, 500, 'middle', '#333')
            text(x + (kw - 3) / 2, y + 22.5, here, 9.6, 700, 'middle')


def table(x, y, rows, gap, step=14.6, size=9.6, fill='#1c1c1c'):
    for i, (a, b) in enumerate(rows):
        text(x, y + i * step, a, size, 700, fill=fill)
        text(x + gap, y + i * step, b, size)


def page():
    out.append(logo(W - 31, 22, 40))
    text(31, 40, 'IdaiOS on a Samsung Galaxy Book5 Pro 14"', 19, 700)
    text(452, 40, 'Windows laptop, model NP940XHA, US keyboard', 11, 500, fill=GRAY)
    text(31, 60, 'Black: the key alone, and above it with Shift.', 10.5)
    text(272, 60, 'Blue: with Ctrl.', 10.5, 700, fill=BLUE)
    text(362, 60, 'Red: with Fn.', 10.5, 700, fill=RED)
    text(
        31,
        76,
        'Extensions of Aegis: every key in yellow and every legend with *. '
        "Ctrl+I (+) isn't in the 1987 manuals, but isn't ours either.",
        10.5,
    )
    text(31, 91, '', 9)
    keyboard()
    y = ROW[5] + KH + 32
    swatch(31, y, OURS, 'a DM key where the Apollo had none (extension)')
    swatch(300, y, WIN, 'belongs to Windows or the laptop')
    swatch(500, y, PLAIN, 'types as usual')
    text(612, y + 1, 'The top row is drawn taller than it is, to fit the names.', 9.6, fill=GRAY)

    top = y + 32
    text(31, top, "The Apollo's left-hand block, here", 11, 700)
    apollo(38, top + 17)

    x = 300
    text(x, top, 'The arrow keys', 11, 700)
    table(
        x,
        top + 18,
        [
            ('▲ ▼ ◀ ▶', 'move the cursor'),
            ('Shift', 'scroll the window'),
            ('Fn ◀ ▶', 'start, end of the line *'),
            ('Fn ▲ ▼', 'half a window up, down *'),
            ('Fn Shift ▲ ▼', 'top, bottom line of the window *'),
            ('Ctrl ▲ ▼', 'earlier lines, with their output *'),
        ],
        76,
    )
    text(x, top + 120, 'Also', 11, 700)
    table(
        x,
        top + 138,
        [
            ('Ctrl F1 to F8', "the Apollo's own F1 to F8 *"),
            ('Shift Tab', 'tab stop before *'),
            ('Ctrl Shift Tab', 'next icon *'),
            ('Ctrl, held', 'F1 to F12, on the screen; or Shift *'),
        ],
        76,
    )

    x = 562
    text(x, top, 'Touchpad', 11, 700)
    table(
        x,
        top + 18,
        [
            ('Click', 'put the cursor there'),
            ('Drag', 'mark, or move a window *'),
            ('Two-finger tap', 'READ the name there'),
            ('Two fingers', 'scroll *'),
            ('Three-finger tap', 'POP, once set in Windows:'),
        ],
        86,
    )
    text(x + 86, top + 18 + 5 * 14.6 - 2, 'Settings, Bluetooth & devices,', 8.8, fill=GRAY)
    text(x + 86, top + 18 + 5 * 14.6 + 9, 'Touchpad, middle mouse button', 8.8, fill=GRAY)
    text(x, top + 120, "Samsung's, with Fn", 11, 700)
    table(
        x,
        top + 138,
        [
            ('F2 F3', 'screen dimmer, brighter'),
            ('F6 F7 F8', 'mute, quieter, louder'),
            ('F9', 'keyboard light'),
            ('F12', 'Fn Lock: see right'),
        ],
        86,
    )

    x = 812
    text(x, top, 'If F1 to F12 do the wrong thing', 11, 700)
    text(x, top + 18, 'F1 opens Settings, F2 dims the screen:', 9.6)
    text(x, top + 32, 'Fn Lock is on. Press Fn F12 once.', 9.6, 700)
    text(x, top + 58, 'Windows keeps', 11, 700)
    table(
        x,
        top + 76,
        [
            ('Windows key', 'the Start menu'),
            ('Ctrl Esc', 'the Start menu too'),
            ('Alt Tab', 'next Windows window'),
            ('Alt F4', 'closes all of IdaiOS'),
            ('Prt Sc', 'takes a screenshot'),
        ],
        74,
    )
    text(x, top + 162, 'The Copilot key can be a second Ctrl:', 9.6)
    text(x, top + 175, 'Windows Settings, Bluetooth & devices,', 9.6)
    text(x, top + 188, 'Keyboard, if your Windows offers it.', 9.6)
    text(W - 31, H - 14, 'IdaiOS 0.39 · HELP DM_KEYS', 8.5, 500, 'end', '#777')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'font-family="Inter, Arial, sans-serif" xml:space="preserve">{"".join(out)}</svg>'
    )


JS = """const {chromium}=require('playwright');(async()=>{const b=await chromium.launch();
const p=await b.newPage({viewport:{width:1056,height:816},deviceScaleFactor:2});await p.goto('file://'+process.argv[2]);
await p.screenshot({path:process.argv[3]+'.png'});
await p.pdf({path:process.argv[3]+'.pdf',width:'11in',height:'8.5in',printBackground:true,pageRanges:'1'});
await b.close()})()"""

if __name__ == '__main__':
    html, js = '/tmp/galaxy-book5.html', '/tmp/galaxy-book5.js'
    with open(html, 'w', encoding='utf-8') as f:
        f.write(
            '<!doctype html><meta charset=utf-8><style>@page{size:11in 8.5in;margin:0}body{margin:0;background:#fff}'
            'svg{display:block}</style>' + page()
        )
    with open(js, 'w') as f:
        f.write(JS)
    subprocess.run(['node', js, html, os.path.join(HERE, 'galaxy-book5-pro-14')], check=True)
