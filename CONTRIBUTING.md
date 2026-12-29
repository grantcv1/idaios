# Working on IdaiOS

You need Python 3.11 or later, and Linux. (Without ASK, IdaiOS runs on 3.10.) The tests also use `ssh` and `git`. They need no
screen, no second node and no network.

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -e '.[display,ask,test,lint]'
pytest
```

## Style

[Ruff](https://docs.astral.sh/ruff/) formats the code and checks it. Its settings are in
`pyproject.toml`: PEP 8, 4 spaces, single quotes, lines of up to 100 characters.

```sh
ruff check --fix .
ruff format .
```

GitHub runs both, and the tests, on every pull request.

Ruff can't check the rest:

* **A comment says why, not what.** What the Apollo did, what a manual says, what a piece of
  hardware or a library gets wrong. The history of a change belongs in its commit message.
* **An exception that is ignored says why**, unless the line before makes it plain. If the user
  loses something by it, tell them.
* **A function does one thing.** Ruff stops at a complexity of 20; most are far below.
* **A test has a sentence for a name**, and checks what a user would see. Fixtures are in
  `tests/conftest.py`, and `tests/driver.py` types and clicks in a Display Manager without a screen.
* **Try it.** Code that opens the screen, or goes by a keyboard's or a radio's habits, has to
  run on the hardware before it is merged. Say in the pull request what you ran it on.

## Aegis, and what we add to it

IdaiOS follows Apollo's manuals of 1987. Say so wherever something isn't in them:

* A help page that is ours has "Aegis extension" at the end of its first line. One option of
  ours on an Aegis page is marked `[ext]`. Both have a section "Extensions to Aegis" and a line
  in `SYS/HELP/EXTENSIONS.HLP`. A test checks that they agree.
* In the README and in `docs/`, write *(extension)*.
* Write help in your own words. No text from Apollo's manuals, and no Apollo fonts or software.

## Versions

The version is in `idaios/__init__.py` and `pyproject.toml`. `VERSIONS` has a line for each
minor version. A tag `vX.Y` lets `idaios-update` find it again.
