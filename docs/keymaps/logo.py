"""The IdaiOS logo, to put in the corner of a map or a card."""

import re
from pathlib import Path

FILE = Path(__file__).resolve().parents[1] / 'logo/logo-on-white.svg'


def logo(right, top, height):
    """The logo as SVG, with its right edge and its top at a place in the drawing around it."""
    art = FILE.read_text()
    w, h = map(float, re.search(r'viewBox="\S+ \S+ (\S+) (\S+)"', art).groups())
    width = height * w / h
    return art.replace(
        '<svg ',
        f'<svg x="{right - width:.2f}" y="{top}" width="{width:.2f}" height="{height}" ',
        1,
    )
