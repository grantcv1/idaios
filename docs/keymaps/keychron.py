#!/usr/bin/env python3
"""The IdaiOS keyboard map for a Keychron K0 Max and K1 Max:  python3 keychron.py

Writes keychron-k0-k1-max.pdf (US Letter, landscape) beside itself and ../keychron-map.png.
Key positions come from Keychron's own QMK files (LAYOUT_tenkey_27, LAYOUT_ansi_87);
the legends follow HELP KEYPAD and HELP DM_KEYS, IdaiOS version 0.90.
Needs Node with Playwright (Chromium).
"""

import os
import subprocess
from html import escape

from logo import logo

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1056, 816  # US Letter at 96 dpi
U = 40.5  # one key
APOLLO, OURS, PLAIN = '#cfdccb', '#f3dfb4', '#fff'
out = []


def text(x, y, s, size, weight=500, anchor='start', fill='#1c1c1c'):
    out.append(
        f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" '
        f'text-anchor="{anchor}" fill="{fill}">{escape(s)}</text>'
    )


def key(x0, y0, x, y, cap, low='', up='', fill=PLAIN, w=1.0, h=1.0, prog='', size=8.2):
    """A key: its own label top left, Shift legend above, plain legend below."""
    px, py, pw, ph = x0 + x * U, y0 + y * U, w * U - 3, h * U - 3
    out.append(
        f'<rect x="{px:.1f}" y="{py:.1f}" width="{pw:.1f}" height="{ph:.1f}" rx="4" '
        f'fill="{fill}" stroke="#444" stroke-width="1"/>'
    )
    if not low:
        text(px + pw / 2, py + ph / 2 + 3, cap, 8.5 if len(cap) < 5 else 7.4, 500, 'middle', '#555')
        return
    text(px + 3.5, py + 8.5, cap, 6.6, 500, fill='#555')
    if prog:
        text(px + pw - 3, py + 8.5, prog, 6.4, 700, 'end', '#a33a12')
    if up and '|' in low:  # no room for three lines
        low, size = low.replace('|', ' '), 6.5
    cx, ls = px + pw / 2, low.split('|')
    mid = py + ph / 2 + (h - 1) * 2
    if up:
        text(cx, mid + 2.5, up, max(size - 1.2, 6.4), 500, 'middle', '#333')
    for i, part in enumerate(ls):
        base = py + ph - 5 if h == 1 else mid + 13
        text(
            cx,
            base - (len(ls) - 1 - i) * size if h == 1 else base + i * size,
            part,
            size,
            700,
            'middle',
        )


def board(x, y, w, h):
    out.append(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" fill="#e9e6df" stroke="#888"/>'
    )


def keypad(x0, y0):
    board(x0 - 9, y0 - 9, 5.25 * U + 15, 6.25 * U + 15)
    cx, cy = x0 + U / 2 - 1.5, y0 + U / 2 - 1.5
    out.append(f'<circle cx="{cx}" cy="{cy}" r="{U / 2 - 2}" fill="{OURS}" stroke="#444"/>')
    text(cx, cy - 1, 'scroll', 8, 700, 'middle')
    text(cx, cy + 9, 'wheel', 6.4, 700, 'middle', '#a33a12')
    A, O = APOLLO, OURS
    k = lambda *a, **b: key(x0, y0, *a, **b)
    k(1.25, 0, 'Esc', 'READ', 'at cursor', A, prog='F13', size=8)
    k(2.25, 0, 'Del', 'EDIT', 'SAVE', A, prog='F14')
    k(3.25, 0, 'Tab', 'EXIT', 'ABORT', A, prog='F15')
    k(4.25, 0, 'Bksp', 'HOLD', 'HELP', A, prog='F16')
    k(0, 1.25, 'M1', 'LINE|DEL', 'key card', A, prog='F18')
    k(0, 2.25, 'M2', 'POP', '', A, prog='F19')
    k(0, 3.25, 'M3', 'ICON', 'next icon', O, prog='Pause', size=8)
    k(0, 4.25, 'M4', 'AGAIN', 'last cmd', A, prog='F24', size=8)
    k(0, 5.25, 'Fn')
    k(1.25, 1.25, 'Num', '|◀—'.replace('|', '❘'), '', A, prog='F17', size=11)
    k(2.25, 1.25, '/', 'CMD', 'SHELL', A)
    k(3.25, 1.25, '*', '—▶❘', '', A, size=11)
    k(4.25, 1.25, '−', 'GROW', 'MOVE', A)
    k(1.25, 2.25, '7', '◀ scroll', '', A, size=7.6)
    k(2.25, 2.25, '8', '▲', 'scroll', A, size=11)
    k(3.25, 2.25, '9', 'scroll ▶', '', A, size=7.6)
    k(4.25, 2.25, '+', 'COPY', 'CUT', A, h=2)
    k(1.25, 3.25, '4', '◀', 'scroll', A, size=11)
    k(2.25, 3.25, '5', 'NEXT|WNDW', '', A, size=8)
    k(3.25, 3.25, '6', '▶', 'scroll', A, size=11)
    k(1.25, 4.25, '1', 'page ▲', 'top', A)
    k(2.25, 4.25, '2', '▼', 'scroll', A, size=11)
    k(3.25, 4.25, '3', 'page ▼', 'bottom', A)
    k(4.25, 4.25, 'Enter', 'PASTE', 'UNDO', A, h=2)
    k(1.25, 5.25, '0', 'MARK', 'INS', A, w=2)
    k(3.25, 5.25, '.', 'CHAR|DEL', 'REDO', A)
    # the 12 keys that match the Apollo's block, position for position
    out.append(
        f'<rect x="{x0 + 1.25 * U - 3}" y="{y0 + 1.25 * U - 3}" width="{3 * U + 3}" height="{4 * U + 3}" '
        'rx="6" fill="none" stroke="#a33a12" stroke-width="2.2"/>'
    )


F = [
    ('CMD', 'SHELL'),
    ('COPY', 'CUT'),
    ('PASTE', 'UNDO'),
    ('GROW', 'MOVE'),
    ('MARK', 'INS'),
    ('LINE|DEL', 'key card'),
    ('CHAR|DEL', 'REDO'),
    ('AGAIN', 'last cmd'),
    ('READ', 'at cursor'),
    ('EDIT', 'SAVE'),
    ('EXIT', 'ABORT'),
    ('HOLD', 'HELP'),
]


def keyboard(x0, y0):
    board(x0 - 9, y0 - 9, 18.2 * U + 15, 6.25 * U + 15)
    k = lambda *a, **b: key(x0, y0, *a, **b)
    k(0, 0, 'Esc', 'input|line', '', OURS, size=8)
    for i, (low, up) in enumerate(F):
        k((2, 3, 4, 5, 6.5, 7.5, 8.5, 9.5, 11, 12, 13, 14)[i], 0, f'F{i + 1}', low, up, OURS)
    k(15.2, 0, 'PrtSc', 'screen|copy', '', OURS, size=8)
    k(16.2, 0, '', 'ICON', 'next icon', OURS, prog='Pause', size=8)
    k(17.2, 0, 'light')
    for i, c in enumerate('`1234567890-='):
        k(i, 1.25, c)
    k(13, 1.25, 'Backspace', w=2)
    k(0, 2.25, 'Tab', w=1.5)
    for i, c in enumerate('QWERTYUIOP[]'):
        k(1.5 + i, 2.25, c)
    k(13.5, 2.25, '\\', w=1.5)
    k(0, 3.25, 'Caps Lock', 'CTRL', '', APOLLO, w=1.75, prog='L Ctrl')
    for i, c in enumerate("ASDFGHJKL;'"):
        k(1.75 + i, 3.25, c)
    k(12.75, 3.25, 'Return', w=2.25)
    k(0, 4.25, 'Shift', w=2.25)
    for i, c in enumerate('ZXCVBNM,./'):
        k(2.25 + i, 4.25, c)
    k(12.25, 4.25, 'Shift', w=2.75)
    for x, w, c in (
        (0, 1.25, 'Ctrl'),
        (1.25, 1.25, 'Win'),
        (2.5, 1.25, 'Alt'),
        (3.75, 6.25, ''),
        (10, 1.25, 'Alt'),
        (11.25, 1.25, 'Win'),
        (12.5, 1.25, 'Fn'),
        (13.75, 1.25, 'Ctrl'),
    ):
        k(x, 5.25, c, w=w)
    k(15.2, 1.25, 'Ins', 'INS', '', OURS)
    k(16.2, 1.25, 'Home', '❘◀—', '', OURS, size=11)
    k(17.2, 1.25, 'PgUp', 'page ▲', 'top', OURS)
    k(15.2, 2.25, 'Del', 'CHAR|DEL', '', OURS)
    k(16.2, 2.25, 'End', '—▶❘', '', OURS, size=11)
    k(17.2, 2.25, 'PgDn', 'page ▼', 'bottom', OURS)
    k(16.2, 4.25, '', '▲', 'scroll', OURS, size=11)
    k(15.2, 5.25, '', '◀', 'scroll', OURS, size=11)
    k(16.2, 5.25, '', '▼', 'scroll', OURS, size=11)
    k(17.2, 5.25, '', '▶', 'scroll', OURS, size=11)


def apollo(x0, y0):
    """The low-profile keyboard's left-hand block, with the Apollo's key names."""
    rows = [
        [('L1', 'MARK', 'INS'), ('L2', 'LINE|DEL', ''), ('L3', 'CHAR|DEL', '')],
        [('L1A', 'COPY', 'CUT'), ('L2A', 'PASTE', 'UNDO'), ('L3A', 'GROW', 'MOVE')],
        [('L4', '❘◀—', ''), ('L5', 'CMD', 'SHELL'), ('L6', '—▶❘', '')],
        [('L7', '◀ scroll', ''), ('L8', '▲', 'scroll'), ('L9', 'scroll ▶', '')],
        [('LA', '◀', ''), ('LB', 'NEXT|WNDW', ''), ('LC', '▶', '')],
        [('LD', 'page ▲', 'top'), ('LE', '▼', 'scroll'), ('LF', 'page ▼', 'bottom')],
    ]
    board(x0 - 9, y0 - 9, 3 * U + 15, 6 * U + 15)
    for r, row in enumerate(rows):
        for c, (cap, low, up) in enumerate(row):
            size = 11 if low[0] in '❘—▲▼' or low in '◀▶' else 7.6 if 'scroll' in low else 8.2
            key(x0, y0, c, r, cap, low, up, APOLLO, size=size)
    out.append(
        f'<rect x="{x0 - 3}" y="{y0 + 2 * U - 3}" width="{3 * U + 3}" height="{4 * U + 3}" rx="6" '
        'fill="none" stroke="#a33a12" stroke-width="2.2"/>'
    )


def mouse(x, y):
    out.append(
        f'<rect x="{x}" y="{y}" width="112" height="152" rx="26" fill="#e9e6df" stroke="#888"/>'
        f'<path d="M{x} {y + 66}h112M{x + 38} {y}v66M{x + 74} {y}v66" stroke="#888" fill="none"/>'
    )
    for dx, a, b in ((19, 'point', 'mark'), (56, 'POP', ''), (93, 'READ', 'name')):
        text(x + dx, y + 36, a, 8.6, 700, 'middle')
        text(x + dx, y + 47, b, 7.6, 500, 'middle')
    text(x + 56, y + 100, 'wheel scrolls', 8.6, 500, 'middle')


def page():
    out.append(logo(W - 40, 26, 40))
    text(40, 44, 'IdaiOS on a Keychron K0 Max and K1 Max', 19, 700)
    text(
        40,
        63,
        "Keypad on the left as the Apollo's left-hand keys, mouse on the right. Lower legend: the key alone. "
        'Upper legend: with Shift.',
        10.5,
    )
    text(
        40,
        77,
        'Using a keypad and F1 to F12 as DM keys is an extension of Aegis; so are REDO and the keys marked [ext].',
        10.5,
    )
    py = 114
    text(31, py - 16, 'K0 Max', 11, 700)
    keypad(40, py)
    text(275, py - 16, 'K1 Max, switch on Win', 11, 700)
    keyboard(284, py)
    y = py + 6.25 * U + 34
    for i, (fill, label) in enumerate(
        ((APOLLO, 'a key the Apollo had'), (OURS, 'a key the Apollo did not have, or not here'))
    ):
        out.append(
            f'<rect x="{31 + i * 170}" y="{y - 9}" width="12" height="12" rx="2" fill="{fill}" stroke="#444"/>'
        )
        text(48 + i * 170, y + 1, label, 9.5)
    out.append(
        f'<rect x="466" y="{y - 9}" width="12" height="12" rx="2" fill="none" stroke="#a33a12" stroke-width="2"/>'
    )
    text(483, y + 1, "same keys in the same places as the Apollo's block", 9.5)
    text(745, y + 1, 'F13', 9.5, 700, fill='#a33a12')
    text(766, y + 1, 'code to program once in the Keychron Launcher', 9.5)

    top = y + 40
    text(31, top, "The Apollo's left-hand block", 11, 700)
    apollo(40, top + 18)

    x = 210
    text(x, top, 'To program, once', 11, 700)
    text(x, top + 16, 'USB cable, switch on Cable, Chrome or Edge,', 9.2)
    text(x, top + 28, 'launcher.keychron.com, Keymap.', 9.2)
    rows = [
        ('K0 Max, layer 0', ''),
        ('Esc  Del  Tab  Bksp', 'F13  F14  F15  F16'),
        ('NumLock', 'F17'),
        ('M1  M2', 'F18  F19'),
        ('M3', 'Pause'),
        ('M4', 'F24'),
        ('Knob left, right', 'Mouse wheel up, down'),
        ('K1 Max, layer 2', ''),
        ('Caps Lock', 'Left Ctrl'),
        ('Key right of PrtSc', 'Pause'),
    ]
    for i, (a, b) in enumerate(rows):
        yy = top + 48 + i * 15.5
        text(x, yy, a, 9.4, 500 if b else 700)
        text(x + 112, yy, b, 9.4, 700, fill='#a33a12')
    text(x, top + 214, 'Unprogrammed, the rest of the keypad', 9.2)
    text(x, top + 226, 'and all of F1 to F12 work as they are.', 9.2)

    x = 464
    text(x, top, 'With Ctrl', 11, 700)
    ctrl = [
        ('^P', 'POP', ''),
        ('^Y  ^N', 'EXIT, ABORT', ''),
        ('^C  ^O', 'copy, paste', ''),
        ('^T  ^B', 'top, bottom of the pad', ''),
        ('^K', 'start of the next line', ''),
        ('^R  ^U', 'search again, backwards', ''),
        ('^L', 'window before', ''),
        ('^M', 'read-only on, off', ''),
        ('^X', 'cancel the mark', ''),
        ('^Q  ^Z', 'stop a program, end of file', ''),
        ('^F1 to ^F8', "the Apollo's F1 to F8", 'ext'),
        ('^I', 'icon and back', 'not in the 1987 manuals'),
        ('^Tab', 'next window; with Shift, icon', 'ext'),
        ('^V', 'the latest output', ''),
        ('^S', 'hold', 'ext'),
        ('^W', 'delete a word', 'ext'),
        ('^▲  ^▼', 'earlier lines, with their output', 'ext'),
        ('^G', 'last output, to edit and run', 'ext'),
        ('^ held', 'F1 to F12, shown; or Shift', 'ext'),
    ]
    for i, (a, b, c) in enumerate(ctrl):
        yy = top + 18 + i * 14.2
        text(x, yy, a, 9.4, 700)
        text(x + 62, yy, b, 9.4)
        if c:
            text(x + 206, yy, '[ext]' if c == 'ext' else c, 8, 500, fill='#777')

    text(862, top, 'Mouse', 11, 700)
    mouse(862, top + 14)
    text(862, top + 184, 'Dragging to mark and', 9, fill='#555')
    text(862, top + 196, 'the wheel are extensions.', 9, fill='#555')
    text(W - 40, H - 22, 'IdaiOS 0.90 · HELP KEYPAD · HELP DM_KEYS', 8.5, 500, 'end', '#777')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'font-family="Inter, Arial, sans-serif" xml:space="preserve">{"".join(out)}</svg>'
    )


JS = """const {chromium}=require('playwright');(async()=>{const b=await chromium.launch();
const p=await b.newPage({viewport:{width:1056,height:816},deviceScaleFactor:2});await p.goto('file://'+process.argv[2]);
await p.screenshot({path:process.argv[4]});
await p.pdf({path:process.argv[3]+'.pdf',width:'11in',height:'8.5in',printBackground:true,pageRanges:'1'});
await b.close()})()"""

if __name__ == '__main__':
    html, js = '/tmp/keychron-map.html', '/tmp/keychron-map.js'
    with open(html, 'w', encoding='utf-8') as f:
        f.write(
            '<!doctype html><meta charset=utf-8><style>@page{size:11in 8.5in;margin:0}body{margin:0;background:#fff}'
            'svg{display:block}</style>' + page()
        )
    with open(js, 'w') as f:
        f.write(JS)
    subprocess.run(
        [
            'node',
            js,
            html,
            os.path.join(HERE, 'keychron-k0-k1-max'),
            os.path.join(HERE, '..', 'keychron-map.png'),
        ],
        check=True,
    )
