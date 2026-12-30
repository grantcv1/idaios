#!/usr/bin/env python3
"""Printable function-key cards for IdaiOS:  python3 cards.py

Writes function-key-cards.pdf (US Letter, landscape) and a .png beside itself.

Sizes are in mm. The legends follow /SYS/HELP/DM_KEYS.HLP, version 0.39.
Needs Node with Playwright (Chromium) to write the PDF.
"""

import os
import subprocess

from logo import logo

HERE = os.path.dirname(os.path.abspath(__file__))

# F-key, uConsole key (with Fn), Shift legend, plain legend; "|" breaks a line
KEYS = [
    ('F1', '1', 'SHELL', 'CMD'),
    ('F2', '2', 'CUT', 'COPY'),
    ('F3', '3', 'UNDO', 'PASTE'),
    ('F4', '4', 'MOVE', 'GROW'),
    ('F5', '5', 'INS', 'MARK'),
    ('F6', '6', 'KEY|CARD', 'LINE|DEL'),
    ('F7', '7', 'REDO', 'CHAR|DEL'),
    ('F8', '8', 'LAST|CMD', 'AGAIN'),
    ('F9', '9', 'AT|CURSOR', 'READ'),
    ('F10', '0', 'SAVE', 'EDIT'),
    ('F11', '−', 'ABORT', 'EXIT'),
    ('F12', '=', 'HELP', 'HOLD'),
]

# Full-size keyboard: standard 19.05 mm keys, half-key gaps after F4 and F8
U = 19.05
FULL_X = [(i + 0.5 * (i // 4)) * U for i in range(12)]
FULL_W, FULL_H = 13 * U, 25.0

# uConsole: key spacing measured on ClockworkPi's official 3D model
UC = 9.2
UC_LAST = 8.4  # F11 and F12 boxes, narrower to stay inside the case edge
UC_GAP = 0.6
UC_W, UC_H = 10 * UC + UC_GAP + 2 * UC_LAST, 10.4
WIN_W, WIN_H = 9.0, 7.0  # goes in the empty spot between Start and the speaker key

out = []


def text(x, y, s, cap, weight=600, anchor='middle', fill='#000'):
    out.append(
        f'<text x="{x:.3f}" y="{y:.3f}" font-size="{cap / 0.727:.3f}" font-weight="{weight}" '
        f'text-anchor="{anchor}" fill="{fill}">{s}</text>'
    )


def rect(x, y, w, h, stroke=0.25, fill='none', r=0.0, dash=''):
    out.append(
        f'<rect x="{x:.3f}" y="{y:.3f}" width="{w:.3f}" height="{h:.3f}" rx="{r}" fill="{fill}" '
        f'stroke="#000" stroke-width="{stroke}"{f" stroke-dasharray={dash!r}" if dash else ""}/>'
    )


def lines(cx, cy, s, cap, weight=600):
    """A legend of one or two lines, centred on cx, cy."""
    parts = s.split('|') if s else []
    step = cap * 1.42
    y = cy + cap / 2 - step * (len(parts) - 1) / 2
    for p in parts:
        text(cx, y, p, cap, weight)
        y += step


def full_card(x0, y0, xs=FULL_X, keys=None):
    rect(x0, y0, FULL_W, FULL_H, 0.15, dash='1.2 1')
    for i, ((f, _, up, low), x) in enumerate(zip(KEYS, xs)):
        x += x0 + 0.6
        w = U - 1.2
        rect(x, y0 + 1.4, w, 17.4)
        out.append(f'<path d="M{x:.3f} {y0 + 8.9:.3f}h{w}" stroke="#000" stroke-width="0.15"/>')
        lines(x + w / 2, y0 + 5.2, up, 2.0, 500)
        lines(x + w / 2, y0 + 12.5, low, 2.0 if '|' in low else 2.3, 700)
        text(
            x + w / 2,
            y0 + 17.9,
            f if keys is None else keys[i],
            1.3 if keys is None else 1.7,
            500,
            fill='#333',
        )
    y = y0 + 22.7
    for i, (key, what) in enumerate(
        (
            ('Upper legend', 'hold Shift'),
            ('Ctrl+Tab', 'next window'),
            ('Ctrl+P', 'pop'),
            ('Ctrl+I', 'icon'),
            ('Shift+Ctrl+Tab', 'next icon'),
        )
    ):
        x = x0 + (1.0, 54.0, 106.0, 146.0, 188.0)[i]
        out.append(
            f'<text x="{x}" y="{y}" font-size="2.7"><tspan font-weight="700">{key}</tspan>'
            f'<tspan dx="1.4">{what}</tspan></text>'
        )


def uconsole_card(x0, y0):
    rect(x0, y0, UC_W, UC_H, 0.12, dash='0.8 0.7')
    for i, (_f, key, up, low) in enumerate(KEYS):
        w = UC if i < 10 else UC_LAST
        x = x0 + (i * UC if i < 10 else 10 * UC + UC_GAP + (i - 10) * UC_LAST)
        rect(x + 0.35, y0 + 0.45, w - 0.7, UC_H - 0.9, 0.18)
        cx = x + w / 2
        out.append(
            f'<path d="M{x + 0.35:.3f} {y0 + 4.5:.3f}h{w - 0.7:.3f}" stroke="#000" stroke-width="0.1"/>'
        )
        lines(cx, y0 + 2.5, up, 1.2, 500)
        lines(cx, y0 + 6.5, low, 1.15 if '|' in low else 1.5, 700)
        text(cx, y0 + 9.6, key, 1.1, 500, fill='#333')


def window_card(x0, y0):
    rect(x0, y0, WIN_W, WIN_H, 0.12, dash='0.8 0.7')
    rect(x0 + 0.35, y0 + 0.35, WIN_W - 0.7, WIN_H - 0.7, 0.18)
    for i, (key, what) in enumerate((('^TAB', 'NEXT'), ('^P', 'POP'), ('^I', 'ICON'))):
        y = y0 + 2.2 + i * 1.95
        text(x0 + 0.7, y, key, 0.95, 500, 'start')
        text(x0 + WIN_W - 0.7, y, what, 0.95, 700, 'end')


def svg(body, w, h):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{h}mm" viewBox="0 0 {w} {h}" '
        f'font-family="Inter, Arial, sans-serif">{body}</svg>'
    )


def page():
    out.clear()
    W, H = 279.4, 215.9
    left = (W - FULL_W) / 2
    out.append(logo(left + FULL_W, 9.5, 9.5))
    text(left, 18, 'IdaiOS function-key cards', 3.2, 700, 'start')
    text(
        left,
        24.5,
        'Print at 100% (“Actual size”), landscape. This bar must measure 100 mm:',
        2.1,
        400,
        'start',
    )
    out.append(
        f'<path d="M{left + 120} 24h100m-100 -1.5v3m100 -3v3" stroke="#000" stroke-width="0.3" fill="none"/>'
    )
    text(left, 38, 'Full-size keyboard', 2.5, 700, 'start')
    text(
        left,
        43,
        'Cut on the dashed line and lay it just above F1–F12, with the F1 box over F1.',
        2.0,
        400,
        'start',
    )
    full_card(left, 47)
    text(
        left,
        76.5,
        'Extensions of Aegis: REDO, these names on F1 to F12 (the Apollo had keys of their own for them), Ctrl+Tab and '
        'Shift+Ctrl+Tab.',
        2.0,
        400,
        'start',
    )
    text(
        left,
        80.5,
        "Paper cards aren't new: Apollo programs came with them, for a holder on the keyboard.",
        2.0,
        400,
        'start',
    )
    text(left, 88, 'uConsole', 2.5, 700, 'start')
    text(
        left,
        93,
        'Long strip: tape it just below the keyboard, with the 1 box in line with the 1 key. '
        'Hold Fn with the key shown.',
        2.0,
        400,
        'start',
    )
    text(
        left,
        97.5,
        'Small label: the empty spot between Start and the speaker key. ^ means Ctrl. '
        'There are two sets, one spare.',
        2.0,
        400,
        'start',
    )
    for y in (103, 121):
        uconsole_card(left, y)
        window_card(left + UC_W + 14, y + 1.7)
    text(left, 146, 'uConsole, large', 2.5, 700, 'start')
    text(
        left,
        151,
        'Easier to read: stand it behind the uConsole or lay it in front. Hold Fn with the key shown. '
        'For the upper legend press Shift first, then Fn.',
        2.0,
        400,
        'start',
    )
    step = (FULL_W - U) / 11
    full_card(left, 155, [i * step for i in range(12)], ['Fn ' + k for _, k, _, _ in KEYS])
    return svg(''.join(out), W, H)


JS = """const {chromium}=require('playwright');(async()=>{const b=await chromium.launch();const p=await b.newPage({viewport:{width:1056,height:816},deviceScaleFactor:2});
await p.goto('file://'+process.argv[2]);await p.screenshot({path:process.argv[3]+'.png'});
await p.pdf({path:process.argv[3]+'.pdf',width:'11in',height:'8.5in',
printBackground:true,pageRanges:'1'});await b.close()})()"""

if __name__ == '__main__':
    html, js = '/tmp/keycards.html', '/tmp/keycards.js'
    with open(html, 'w', encoding='utf-8') as f:
        f.write(
            '<!doctype html><meta charset=utf-8><style>@page{size:11in 8.5in;margin:0}body{margin:0}'
            'svg{display:block}</style>' + page()
        )
    with open(js, 'w') as f:
        f.write(JS)
    subprocess.run(['node', js, html, os.path.join(HERE, 'function-key-cards')], check=True)
