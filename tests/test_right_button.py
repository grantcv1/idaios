"""The right button on names in the output of LD: whatever a name is, it opens, or the DM
says why not."""

import driver
import pytest
from test_web_pages import site  # noqa: F401

from idaios.dm.webwin import WebWindow
from idaios.dm.window import EditWindow, ShellWindow

TEXT, SHELL, PAGE = EditWindow, ShellWindow, WebWindow


@pytest.fixture
def d(start, site, tmp_path):  # noqa: F811
    here = tmp_path / 'things'
    (here / 'folder').mkdir(parents=True)
    (here / 'file').write_text('some text\n')
    (here / 'two words').write_text('some text\n')
    for name, to in {
        'to_file': 'file',
        'to_folder': 'folder',
        'to_web': f'{site.at}/two.html',
        'to web too': f'{site.at}/two.html',
        'to_nothing': 'gone',
        'to_site': 'boeing.com',
    }.items():
        (here / name).symlink_to(to)
    d = start()
    d.here = here
    d.type('wd things\n')
    d.prompt()
    return d


def right(d, line, name, dx=0.5):
    """Press it on the last place where the transcript has this name in such a line."""
    out = d.dm.cur.out
    n = max(i for i, s in enumerate(out.pad.lines) if line in s and name in s)
    d.dm.go_view(out)
    out.go(n, out.pad.line(n).index(name) + int(dx * len(name)))
    out.show_cursor()
    d.dm.draw()
    x, y = d.dm.cursor_pixel(out)
    driver.Mouse(d).click((x + 1, y + 1), 3)


NAMES = [
    ('file', TEXT),
    ('two words', TEXT),
    ('folder', SHELL),
    ('to_file', TEXT),
    ('to_folder', SHELL),
    ('to_web', PAGE),
    ('to web too', PAGE),
]


@pytest.mark.parametrize('command', ['ld', 'ld -a', 'ld ~/things', 'opd; ld'])
@pytest.mark.parametrize('name, kind', NAMES)
def test_it_opens_what_the_name_is(d, command, name, kind):
    if command.endswith('~/things'):
        d.type('wd ~\n')  # the names are from another directory than the shell's
        d.prompt()
    d.type(command + '\n')
    d.prompt()
    first = d.dm.cur
    # in LD's columns another name may have this one in it
    line = f'  {name}' if command == 'ld -a' else name
    right(d, line, line)
    assert d.dm.cur is not first, d.dm.dm_output
    assert type(d.dm.cur) is kind
    if kind is SHELL:
        inside = d.here / 'folder', d.here / 'to_folder'
        assert d.wait(lambda: d.dm.cur.tree) and d.dm.cur.session.cwd() in map(str, inside)


@pytest.mark.parametrize('name, kind', NAMES[3:])
def test_what_the_link_leads_to_opens_too(d, site, name, kind):  # noqa: F811
    d.type('ld -a\n')
    d.prompt()
    first = d.dm.cur
    line = next(s for s in d.dm.transcript.lines if f'  {name} -> ' in s)
    right(d, line, line.partition(' -> ')[2])
    assert d.dm.cur is not first and type(d.dm.cur) is kind


@pytest.mark.parametrize(
    'name, said',
    [
        ('to_nothing', '"to_nothing" - leads to "gone", which is not there'),
        ('to_site', 'which is not there.  A web address begins with https://'),
    ],
)
def test_or_it_says_what_is_wrong_with_the_link(d, name, said):
    d.type('ld\n')
    d.prompt()
    first = d.dm.cur
    right(d, name, name)
    assert d.dm.cur is first and d.dm.dm_output.endswith(said), d.dm.dm_output
