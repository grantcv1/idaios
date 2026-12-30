#!/usr/bin/env python3
"""Make the Getting Started manual, a PDF, from text/*.md.

    pip install weasyprint markdown pymdown-extensions pymupdf
    apt install fonts-urw-base35 fonts-texgyre fonts-liberation
    python3 docs/manual/build.py            writes docs/getting-started.pdf

The text is Markdown with a few marks of its own:

    «text»                          what the reader types
    k{EDIT}                         a key, shown as <EDIT>
    f{id}, t{id}                    "Figure 3-1", "Table 3-1"
    x{}                             the mark for an extension of Aegis
    i{term} or i{term!below it}     an entry in the index, for this place
    !fig(id | Title | file | width) a numbered figure from pictures/ or diagrams.py
    !table(id | Title)              the number and title of the table that follows
    !ext, !extnone                  "Extensions of Aegis in This Chapter", to the end

It is laid out twice: the first time to find out on which page everything
lands, the second to put those page numbers in the contents and the index.
"""

import html
import re
import sys
from datetime import date
from pathlib import Path

import markdown
from weasyprint import CSS, HTML

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import diagrams  # noqa: E402

VERSION = re.search(
    r'__version__ = "([\d.]+)"', (HERE.parents[1] / 'idaios/__init__.py').read_text()
).group(1)
TITLE = 'Getting Started With IdaiOS'
PICTURES = HERE / 'pictures'
OUT = HERE.parent / 'getting-started.pdf'

toc, figures, tables, index = [], [], [], {}


def slug(s):
    return re.sub(r'\W+', '-', s.lower()).strip('-')


def plain(s):
    return html.unescape(re.sub(r'<[^>]+>', '', s)).strip()


def part(path):
    """One file as HTML, with its headings, figures, tables and index entries noted."""
    src = path.read_text()
    kind = 'appendix' if '.appendix}' in src else 'chapter' if '.chapter}' in src else 'front'
    no = (
        path.name[0].upper()
        if kind == 'appendix'
        else str(int(path.name[:2]))
        if kind == 'chapter'
        else ''
    )
    counts = {'fig': 0, 'table': 0}

    # index marks sit at the end of a line or a cell: hide them from Markdown
    def ix(m):
        n = sum(map(len, index.values()))
        index.setdefault(m.group(1), []).append(f'ix{n}')
        return f'<a id="ix{n}"></a>'

    def fig(m):
        ident, title, file, width = (x.strip() for x in m.group(1).split('|'))
        counts['fig'] += 1
        num = f'{no}-{counts["fig"]}'
        figures.append((num, title, 'fig-' + ident))
        cls = ' class="shot"' if file.startswith('f_') and file != 'f_strip.svg' else ''
        folder = 'drawn' if file.endswith('.svg') else 'pictures'
        return (
            f'<div class="fig" id="fig-{ident}"><div class="cap">Figure {num}: <span class="t">&nbsp;{title}</span></div>'
            f'<img{cls} src="{folder}/{file}" style="width:{width}" alt="{title}"></div>\n'
        )

    def tab(m):
        ident, title = (x.strip() for x in m.group(1).split('|'))
        counts['table'] += 1
        num = f'{no}-{counts["table"]}'
        tables.append((num, title, 'tab-' + ident))
        return f'<div class="cap tab" id="tab-{ident}">Table {num}: <span class="t">&nbsp;{title}</span></div>\n'

    src = re.sub(r'!fig\((.*)\)$', fig, src, flags=re.M)
    src = re.sub(r'!table\((.*)\)$', tab, src, flags=re.M)
    where = {'chapter': 'Chapter', 'appendix': 'Appendix'}.get(kind)
    src = re.sub(r'^!extnone\n', '\n@@EXT@@\n', src, flags=re.M)
    src = re.sub(
        r'^!ext\n', f'\n@@EXT@@\n\n## Extensions of Aegis in This {where}\n', src, flags=re.M
    )
    # a | inside `code` in a table row would end the cell
    src = '\n'.join(
        re.sub(r'`[^`]*`', lambda m: m.group().replace('|', '&#124;'), ln)
        if ln.startswith('|')
        else ln
        for ln in src.split('\n')
    )
    src = src.replace('``&#124;``', '`&#124;`')
    src = re.sub(r'i\{([^}]*)\}', ix, src)
    body = markdown.markdown(
        src,
        extensions=[
            'tables',
            'pymdownx.superfences',
            'attr_list',
            'md_in_html',
            'sane_lists',
            'smarty',
        ],
        extension_configs={
            'pymdownx.superfences': {'css_class': '', 'disable_indented_code_blocks': True},
            'smarty': {'smart_dashes': False, 'smart_ellipses': False},
        },
    )
    body = re.sub(
        r'<div[^>]*><pre>(<span></span>)?(.*?)</pre></div>', r'<pre>\2</pre>', body, flags=re.S
    )
    body = body.replace('&amp;#124;', '|')
    body = re.sub(r'«(.*?)»', r'<span class="u">\1</span>', body, flags=re.S)
    body = re.sub(r'k\{([^}]*)\}', r'<span class="key">&lt;\1&gt;</span>', body)
    body = re.sub(r' x\{\}', '&nbsp;x{}', body)
    body = body.replace('x{}', '<span class="x">ext</span>')
    body = re.sub(r'(<p>)?@@EXT@@(</p>)?(.*)$', r'<div class="extbox">\3</div>', body, flags=re.S)
    body = re.sub(
        r'(<div class="cap tab".*?</div>)\s*<table>', r'\1<table class="tbl">', body, flags=re.S
    )

    # keep a short table whole, and an example with the line that announces it
    body = re.sub(
        r'<div class="cap tab".*?</table>',
        lambda m: (
            f'<div class="whole">{m.group()}</div>' if m.group().count('<tr') <= 14 else m.group()
        ),
        body,
        flags=re.S,
    )
    body = re.sub(
        r'<p>((?:(?!</p>).)*:(?:<a[^>]*></a>|\s|<span class=.x.>ext</span>|&nbsp;)*)</p>(?=\s*(?:<pre|<ul|<ol))',
        r'<p class="lead">\1</p>',
        body,
        flags=re.S,
    )

    # a heading marked {.ext} puts the bar beside its whole section
    pieces = re.split(r'(?=<h[23]|<div class="extbox")', body)
    for i, p in enumerate(pieces):
        m = re.match(r'<h([23]) class="ext"', p)
        if m:
            j = i + 1
            while m.group(1) == '2' and j < len(pieces) and pieces[j].startswith('<h3'):
                j += 1
            pieces[i] = '<div class="ext">' + p.replace(' class="ext"', '', 1)
            pieces[j - 1] += '</div>'
    body = ''.join(pieces)

    title = ''

    def head(m):
        nonlocal title
        level, attrs, inner = int(m.group(1)), m.group(2), m.group(3)
        text = plain(re.sub(r'<span class="x">.*?</span>', '', inner))
        ident = f'{path.stem}-{slug(text)}'
        if level == 1:
            title = text
            label = f'<span class="no">{where} {no}</span>' if no else ''
            toc.append((1, f'{where} {no}' if no else '', text, ident))
            return f'<h1 id="{ident}">{label}{inner}</h1>'
        if kind != 'front':
            toc.append((level, '', text, ident))
        return f'<h{level}{attrs} id="{ident}">{inner}</h{level}>'

    body = re.sub(r'<h([1-3])([^>]*)>(.*?)</h\1>', head, body, flags=re.S)
    cls = 'part front' if kind == 'front' else 'part'
    prefix = f'{no}-' if no else ''
    style = f' style="page: p{no}"' if no else ''
    return f'<section class="{cls}"{style} data-foot="{html.escape(title)}" data-prefix="{prefix}">{body}</section>'


def cover():
    from diagrams import INK, line, rect, svg, text

    p = [line(0, 20, 600, 20, 2)]
    for x, name in ((80, '4E0'), (230, '7FFA'), (380, '32D8'), (530, '9E00')):
        here = name == '7FFA'
        p += [
            line(x, 20, x, 46, 2),
            rect(x - 38, 46, 76, 32, INK if here else '#fff', INK, 2),
            text(x, 67.5, name, 16, font='TeX Gyre Adventor', fill='#fff' if here else INK),
        ]
    art = svg(600, 82, *p, gray=False)
    (HERE / 'drawn/cover.svg').write_text(art)
    today = date.today()
    return f"""<section class="cover"><img class="logo" src="../logo/symbol.svg" alt="The IdaiOS logo: a mountain with two peaks in front"><div class="title">Getting Started<br>With<br>IdaiOS</div>
<div class="nos">Revision 00<br>Software Version {VERSION}</div><img class="cable" src="drawn/cover.svg" alt=""></section>
<section class="legal"><p>Copyright © {today.year} Grant Vergottini.</p>
<p>First printing: {today:%B %Y}</p>
<p>IdaiOS and this manual are distributed under the MIT License. The file <code>LICENSE</code> in the IdaiOS folder has its
terms. They are provided “as is”, without warranty of any kind.</p>
<p>IdaiOS is an independent work, inspired by the Apollo workstations and their operating systems, Aegis and Domain/OS.
It is not affiliated with, or endorsed by, HP Inc., Hewlett Packard Enterprise or any other owner of rights in them. IdaiOS contains no
Apollo software. This manual was written new for IdaiOS. Its layout follows the style of the Apollo manuals of the 1980s, and none
of their text or pictures is reproduced here.</p>
<p>Apollo, Aegis, DOMAIN, Domain/OS, Claude, Claude Code, Docker, Firefox, Keychron, Linux, Mentor Graphics, NVIDIA, Raspberry Pi, Ubuntu, uConsole,
Windows and other names are used only to identify the products they belong to, and may be trademarks of their owners.</p>
</section>"""


def contents(page):
    def row(cls, no, text, ident):
        n = f'<span class="no">{no}</span>' if no else ''
        return f'<div class="{cls}"><a href="#{ident}" data-page="{page(ident)}">{n}{html.escape(text)}</a></div>'

    rows = []
    for level, no, text, ident in toc:
        if level == 1:
            rows.append(
                row('c', '', f'{no} — {text}' if no else text, ident)
                if no
                else row('c', '', text, ident)
            )
        else:
            rows.append(row('s' if level == 2 else 'ss', '', text, ident))
    rows.append(row('c', '', 'Index', 'index'))

    def sec(name, inner):
        return (
            f'<section class="part front" data-foot="{name}" data-prefix="" style="break-before:page">'
            f'<h1 id="{slug(name)}">{name}</h1><div class="toc">{inner}</div></section>'
        )

    return (
        sec('Contents', ''.join(rows))
        + sec('Illustrations', ''.join(row('', n, t, i) for n, t, i in figures))
        + sec('Tables', ''.join(row('', n, t, i) for n, t, i in tables))
    )


def back(page, order):
    """The index: every entry once, with each page once."""

    def pages(ids):
        seen = {}
        for i in sorted(ids, key=order):
            seen.setdefault(page(i), i)
        return ', '.join(f'<a href="#{i}">{p}</a>' for p, i in seen.items())

    key = lambda s: re.sub(r'[^a-z0-9 ]', '', s.lower()).strip() or ' '  # noqa: E731
    tops = {}
    for term, ids in index.items():
        top, _, sub = term.partition('!')
        tops.setdefault(top, {})[sub] = ids
    out, letter = [], None
    is_symbol = lambda t: not t[0].isalnum() and t[0] not in '.'  # noqa: E731
    for top in sorted(tops, key=lambda t: (not is_symbol(t), key(t))):
        first = 'Symbols' if is_symbol(top) else key(top)[0].upper()
        if first != letter:
            out.append(f'<h3>{first}</h3>')
            letter = first
        subs = tops[top]
        out.append(
            f'<p>{html.escape(top)}' + (f', {pages(subs[""])}' if '' in subs else '') + '</p>'
        )
        out += [f'<p class="sub">{html.escape(s)}, {pages(subs[s])}</p>' for s in sorted(subs) if s]
    return (
        f'<section class="part" style="page: pIndex" data-foot="Index" data-prefix="Index-"><h1 id="index">Index</h1>'
        f'<div class="index">{"".join(out)}</div></section>'
    )


def layout(parts, page, order):
    body = cover() + contents_after_preface(parts, page) + ''.join(parts[1:]) + back(page, order)
    doc = (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{TITLE}</title>'
        f'<meta name="author" content="Grant Vergottini"><meta name="description" content="Version {VERSION}"></head>'
        f'<body>{body}</body></html>'
    )
    # each chapter numbers its pages from 1
    resets = ''.join(
        f'@page :nth(1 of p{n}) {{ counter-reset: page 1 }}\n' for n in [*'12345678ABCDE', 'Index']
    )
    return HTML(string=doc, base_url=str(HERE) + '/').render(
        stylesheets=[CSS(filename=str(HERE / 'manual.css')), CSS(string=resets)]
    )


def contents_after_preface(parts, page):
    return parts[0] + contents(page)


def numbers(document):
    """Where each anchor landed: {id: (sheet, printed page number)}."""
    at, starts = {}, {}
    names = [('index', 'Index-')] + [
        (i, n.split()[-1] + '-') for lv, n, _, i in toc if lv == 1 and n
    ]
    for sheet, p in enumerate(document.pages):
        for a in p.anchors:
            at[a] = sheet
    for ident, prefix in names:
        starts[at[ident]] = prefix
    label, roman = (
        {},
        ('', 'i ii iii iv v vi vii viii ix x xi xii xiii xiv xv xvi xvii xviii xix xx'.split())[1],
    )
    begin, prefix = 0, None
    for sheet in range(len(document.pages)):
        if sheet in starts:
            begin, prefix = sheet, starts[sheet]
        label[sheet] = f'{prefix}{sheet - begin + 1}' if prefix else roman[sheet]
    return {a: (s, label[s]) for a, s in at.items()}, label


def main():
    drawn = HERE / 'drawn'
    drawn.mkdir(exist_ok=True)
    for name, art in diagrams.all_of_them(PICTURES.as_uri() + '/').items():
        (drawn / f'{name}.svg').write_text(art)
    files = sorted((HERE / 'text').glob('0*.md')) + sorted((HERE / 'text').glob('[a-e]-*.md'))
    parts = [part(f) for f in files]
    named = {**{i: f'Figure {n}' for n, _, i in figures}, **{i: f'Table {n}' for n, _, i in tables}}

    def reference(m: re.Match) -> str:
        ident = {'f': 'fig-', 't': 'tab-'}[m[1]] + m[2]
        return f"<a href='#{ident}'>{named[ident].replace(' ', '&nbsp;')}</a>"

    parts = [
        re.sub(
            r'\b([ft])\{(\w+)\}',
            reference,
            p,
        )
        for p in parts
    ]
    where, _ = numbers(layout(parts, lambda i: '0-00', lambda i: 0))
    document = layout(parts, lambda i: where[i][1], lambda i: where[i][0])
    again, label = numbers(document)
    if again != where:
        document = layout(parts, lambda i: again[i][1], lambda i: again[i][0])
        assert numbers(document)[0] == again, "the page numbers don't settle"
    document.write_pdf(str(OUT))

    import pymupdf  # so that a reader's page box says 3-2, as the paper does

    pdf = pymupdf.open(OUT)
    rules, prev = [], None
    for sheet, name in label.items():
        prefix = name.rpartition('-')[0]
        if prefix != prev or sheet == 0:
            rules.append(
                {
                    'startpage': sheet,
                    'prefix': prefix + '-' if prefix else '',
                    'style': 'D' if prefix else 'r',
                    'firstpagenum': 1,
                }
            )
            prev = prefix
    pdf.set_page_labels(rules)
    pdf.save(str(OUT) + '.new', garbage=3, deflate=True)
    pdf.close()
    Path(str(OUT) + '.new').replace(OUT)
    print(f'{OUT}: {len(label)} pages, {OUT.stat().st_size // 1024} KB')


if __name__ == '__main__':
    main()
