<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo/logo-on-black.svg">
    <img src="docs/logo/logo-on-white.svg" alt="IdaiOS" width="360">
  </picture>
</h1>

**The look and feel of a 1980s Apollo workstation, on small Linux computers.**

![IdaiOS: a file, a map of the network, a shell and a clock](docs/idaios.png)

Apollo's Domain system made a room full of workstations feel like one computer.
Every file had the same name from every machine, every piece of text on the screen
could be searched, copied and edited the same way, and everything could be done from
the keyboard. IdaiOS brings that way of working to a Raspberry Pi, a ClockworkPi
uConsole, an NVIDIA Jetson or a PC with Ubuntu:

* **The Display Manager** draws straight to the screen, with no desktop underneath.
  It has windows, icons, and one editor for everything you see.
* **The Aegis shell** has more than 80 of the original commands, with their patterns
  and scripts. Linux programs work in it too *(extension)*.
* **The network** makes your computers one system. `//node_7ffa/etc/hosts` is a file on
  node 7FFA from wherever you are, and `crp -on 7ffa` puts you in a shell there.
* **More that Apollo never had** *(extensions)*: Docker containers as nodes, web pages and
  formatted documents in windows, a directory shown as a tree on top of a shell, a web
  browser on a borrowed screen, and `ask`, a language model at the prompt. `rbak` brings back
  what you deleted, and `syhdir` brings a laptop's files up to date after a trip.
  A Git repository shows its branches, changes and commits, zip and tar files open like
  directories, and `notes.txt/yesterday` is a file as it was yesterday.

IdaiOS is written from scratch, in Python. It is not an emulator and contains no
Apollo software. It follows the 1987 manuals, and whatever it adds to Aegis, Apollo's
operating system, is marked as an extension here, in the manual and in the help.

A bit of history: in 1984 Acorn's engineers took turns at one Apollo DN600 to lay out
the first ARM processor, [says Wikipedia](https://en.wikipedia.org/wiki/Apollo/Domain).
The Raspberry Pi, the uConsole and the Jetson all run on ARM processors, so IdaiOS
brings the Apollo's way of working to descendants of a chip that was designed on one.

**The name** is Greek for "of Mount Ida", and said *ih-DYE-oss*. It was a title of Zeus,
who carried the aegis, and the raspberry is *Rubus idaeus* after the same name. The logo is
the mountain, in peaks that overlap as windows do, in the colors of IdaiOS windows.

**The address** of the project is [idaios.org](https://idaios.org). The program itself comes from GitHub,
as below.

## Try it in a window

The quickest look, on the Linux desktop you have. IdaiOS stays in its own folder, and keeps
your settings in `~/user_data`. You need Python 3.10 or later (3.11 for `ask`). For Windows, see
[Installing](docs/installing.md#windows).
On Ubuntu:

```sh
sudo apt install git python3-venv
git clone https://github.com/grantcv1/idaios.git ~/idaios
cd ~/idaios
python3 -m venv .venv && . .venv/bin/activate
pip install -e '.[display]'
dm --no-login
```

`aegis` instead of `dm` gives you only the shell, in your own terminal. The network
needs the full installation.

## Install it on a node

A **node** is a computer in the network. You need:

* **Ubuntu** 24.04 or 26.04 on a Raspberry Pi, a uConsole, a Jetson or a PC. Ubuntu Server is enough.
  If there is a desktop, it can stay.
* **A screen and keyboard**, unless you will only use the node from the others.
* **A node ID** that you choose, of up to eight digits 0-9 and a-f, such as `7ffa`.
  Each node needs its own.

| To use | Computer | Memory | Free disk |
|---|---|---|---|
| A node without a screen | Raspberry Pi 3 or newer, or a 64-bit PC | 1 GB | 1 GB |
| IdaiOS with its screen | Raspberry Pi 4, CM4 or newer, or a PC of the last ten years | 2 GB | 2 GB |
| Also a web browser (extension) | The same | 4 GB, better 8 GB | 5 GB |
| IdaiOS inside Windows (extension) | A PC with Windows 10 or 11 | 8 GB, better 16 GB | 10 GB |
| A language model on the node (extension) | NVIDIA Jetson Orin Nano Super | 8 GB | 15 GB, on an SSD |

These are recommendations, with room to spare. For the first two rows we measured what IdaiOS
takes on a fresh Ubuntu Server 26.04: about 0.2 GB of disk without a screen, and 0.8 GB with one. The whole
system then had 0.3 GB and 0.4 GB of memory in use. The other three rows are mostly estimates.
[Installing: the details](docs/installing.md#what-it-needs) has the figures.

* **A PC with Ubuntu** is supported. Other kinds of Linux are not: the installer is made for Ubuntu.
* **A Mac** is untested. IdaiOS needs Ubuntu there too, in a virtual machine. In our test of
  a virtual machine on a PC, IdaiOS's own full screen stayed black. See the details first.

```sh
sudo apt install git
git clone https://github.com/grantcv1/idaios.git ~/idaios
cd ~/idaios
./install/install.sh --node-id 7ffa
```

For a node without a screen, add `--headless`. Then restart the computer.

> **Know before you install:** on a node with a screen, the installer makes the
> computer start to IdaiOS instead of a desktop, and logs you in on its console by
> itself. It also turns on an ssh server. `./install/install.sh --uninstall` undoes
> the start-up changes. [Installing: the details](docs/installing.md) lists every
> change and option, and has notes for the uConsole and for Windows.

## New to this?

If you never used a computer of the 1980s, type `tutorial` at the `$` *(extension)*. Six short
lessons open beside a shell to practice in, and longer paths lead on from them for those who
want more. You can also [read them here](docs/tutorial.md).

![The tutorial: a lesson at the right, a shell at the left](docs/tutorial.png)

## Your first five minutes

1. At `Please log in:`, at the bottom of the screen, type your Linux user name, then
   your password.
2. A shell opens. Type `ld` to list your files, and `help ld` to read about the command.
   **F11** closes the help.
3. Press **F10**, type `notes.txt`, and write something. **F11** saves and closes it.
4. Press **Shift+F1** for a second shell, and **Ctrl+Tab** to go from window to window.
5. Press **Shift+F12** to see what all the keys do. *(Having them on F1 to F12 is an
   extension: the Apollo had keys of its own for them.)*
6. Click the mountain to the left of `Command:` for a menu with the manual, the help pages and
   your own links. *(Extension.)*
7. To leave, press **F1** and type `lo` to log off, or `ex` for the Linux prompt.
   There, `dm` brings IdaiOS back.

Hold **Ctrl** down by itself to see the function keys along the bottom of the screen *(extension)*.
On a uConsole, F1 to F10 are Fn and the number keys, F11 is Fn and -, and F12 is Fn and =.

With a second node, type `ctnode node_32d8` in a shell to introduce the two. It
shows a code to compare and asks for your password once. Then `ld //` lists them both.

## Read more

* **[Getting Started With IdaiOS](docs/getting-started.pdf)** (PDF) is the manual:
  windows, files, the shell, the network, and what to do when something goes wrong.
* [A tutorial](docs/tutorial.md) for people who missed the 1980s. In IdaiOS, type `tutorial`.
* [What IdaiOS does](docs/features.md) is a tour of everything in it, with pictures.
* [Keyboard maps to print](docs/keymaps/README.md): cards for F1 to F12 on any keyboard and the uConsole,
  and maps for two Keychrons and a Samsung laptop.
* [Installing: the details](docs/installing.md)
* `help` in IdaiOS has a page for every command, and `help extensions` lists what isn't
  Aegis.

## How far along it is

IdaiOS is young. It runs on a uConsole, a Jetson Orin Nano and a Windows laptop, joined in one
network. Not every part of it has been tried on all three.

## For developers

```
idaios/aegis/     the Aegis shell: parser, interpreter, names, patterns, commands
idaios/net/       the Domain network: finding, trusting and reaching other nodes
idaios/prt/       PRF: pages, and the printers of every node
idaios/bak/       WBAK, RBAK, the nightly backup, and what was deleted
idaios/homes/     SYHDIR: the same home on two nodes
idaios/mail/      MAIL: the mailbox, sending, and noticing new mail
idaios/borrow/    desktop programs on the borrowed screen: the prompt and the runner
idaios/ask/       ASK: the tools, the models, the chat, and the MCP server
idaios/dm/        the Display Manager: screen, pads, DM commands, keys, PTY session, login
SYS/DM/           the standard key definitions
SYS/HELP/         help pages (/SYS/HELP inside IdaiOS)
SYS/LINKS/        what the menu of links has from the start
SYS/TYPES/        directory types, each an icon and a script
SYS/COM/          shared scripts on every shell's search rules
fonts/            X11 misc-fixed bitmap fonts (public domain)
install/          install.sh, update.sh and local-model.sh
docs/keymaps/     keyboard maps to print, and the scripts that draw them
docs/manual/      source of the manual, docs/getting-started.pdf
tests/            pytest suite; two_nodes/nodes.sh simulates nodes on one machine
```

[CONTRIBUTING.md](CONTRIBUTING.md) has the coding standard and how to run the tests. To make
the manual's PDF again after changing `docs/manual/text`:

```sh
sudo apt install fonts-urw-base35 fonts-texgyre fonts-liberation
pip install weasyprint markdown pymdown-extensions pymupdf pillow
python docs/manual/build.py
```

## License

[MIT](LICENSE), copyright 2026 Grant Vergottini. IdaiOS is an independent work, inspired
by the Apollo workstations and Domain/OS. It is not affiliated with, or endorsed by,
HP Inc., Hewlett Packard Enterprise or any other owner of rights in them. Apollo's manuals
of 1987 are its specification, but no manual text, Apollo software or Apollo font files are
copied into it.

What comes from others:

* The fonts in `fonts/` are X11's misc-fixed, which are in the public domain.
* The manual's PDF has parts of the Nimbus, TeX Gyre and Liberation fonts in it, whose licenses
  allow that. The keyboard maps have parts of Inter, under the SIL Open Font License.
* pygame (LGPL), the `anthropic` package (Apache 2.0) and the `mcp` package (MIT) are fetched
  when you install, and so are Ubuntu's own packages. They keep their own licenses, and none of
  them is in this repository.
