import io

import pytest

from idaios.aegis.shell import Shell


class Run:
    """Run Aegis text in a fresh shell and collect what it wrote."""

    def __init__(self, cwd, stdin=''):
        self.out = io.StringIO()
        self.err = io.StringIO()
        self.shell = Shell(io.StringIO(stdin), self.out, self.err)
        self.shell.cwd = str(cwd)
        self.shell.nd = str(cwd)

    def __call__(self, text):
        self.out.seek(0)
        self.out.truncate()
        self.err.seek(0)
        self.err.truncate()
        self.status = self.shell.run_toplevel(text)
        return self.out.getvalue()

    @property
    def errors(self):
        return self.err.getvalue()


@pytest.fixture
def sh(tmp_path, monkeypatch):
    monkeypatch.setenv('IDAIOS_NODE_ID', '7ffa')
    monkeypatch.setenv('IDAIOS_ETC', str(tmp_path / 'etc'))
    monkeypatch.setenv('IDAIOS_SSH', str(tmp_path / '.ssh' / 'idaios'))
    monkeypatch.chdir(tmp_path)
    return Run(tmp_path)


@pytest.fixture
def files(tmp_path):
    def make(**contents):
        for name, text in contents.items():
            p = tmp_path / name.replace('__', '/')
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        return tmp_path

    return make
