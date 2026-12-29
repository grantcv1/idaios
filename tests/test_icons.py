"""The icons of a shell on another node, of ASK, and of a message in a pad."""

import pytest

pygame = pytest.importorskip("pygame")

from test_mail import me  # noqa: E402,F401
from test_mailwin import folder, start  # noqa: E402,F401


@pytest.fixture(params=[(1280, 1024), (640, 360)])
def d(folder, start, request):  # noqa: F811
    return start(size=request.param)


def picture(dm, win):
    """The icon's picture, without the label under it."""
    dm.draw()
    box = dm.box(win)
    paper = dm.colors_of(win)[1]                              # each window has a colour of its own
    return [[dm.screen.get_at((x, y))[:3] != paper for x in range(box.x + 2, box.right - 2)]
            for y in range(box.y + 2, box.bottom - 2 - dm.font.h)]


def test_crp_has_the_other_nodes_id(d):
    win = d.dm.cur
    assert win.icon_label() == "SHELL"
    d.type("crp //node_4e0\n")
    assert d.wait(lambda: win.session.where and win.node == "//node_4e0")
    assert win.icon_label() == "4E0"
    d.type("lo\n")
    assert d.wait(lambda: not win.node)
    assert win.icon_label() == "SHELL"
    win.take_note("node", "//docker_5dc4")
    assert win.icon_label() == "DOC 5DC4"
    win.take_note("ask", "on")
    assert win.icon_label() == "ASK"
    win.take_note("node", "")                                 # it was lost with ASK running there
    assert win.icon_label() == "SHELL"


def test_ask_has_a_question_mark(d, monkeypatch):
    win, notes = d.dm.cur, []
    take = win.take_note
    monkeypatch.setattr(win, "take_note", lambda kind, what: (notes.append((kind, what)), take(kind, what)))
    d.type("ask\n")                                           # there is no key, so it ends at once
    assert d.wait(lambda: ("ask", "") in notes)
    assert notes.index(("ask", "on")) < notes.index(("ask", ""))
    d.cmd("icon")
    shell = picture(d.dm, win)
    win.take_note("ask", "on")
    assert win.icon and win.icon_label() == "ASK" and picture(d.dm, win) != shell
    win.take_note("ask", "")
    assert win.icon_label() == "SHELL" and picture(d.dm, win) == shell


def test_a_message_is_a_mailbox(d, folder, tmp_path):  # noqa: F811
    pics = []
    (tmp_path / "7").write_text((folder / "2").read_text())
    for line, label in (("mail 1", "READ"), ("mail 2", "READ"), ("mail grant", "EDIT"), (f"cv {tmp_path}/7", "READ")):
        shell = d.dm.cur
        d.type(line + "\n")
        assert d.wait(lambda: d.dm.cur is not shell)
        win = d.dm.cur
        d.cmd("icon")
        assert win.icon and win.icon_label() == label
        pics.append(picture(d.dm, win))
        d.cmd("wp pad0000")
    assert pics[0] == pics[1] == pics[2] != pics[3]           # a file elsewhere is only a file
