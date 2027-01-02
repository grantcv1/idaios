# What IdaiOS does

A tour for people who want to know what is in it, and how close it is to Aegis.
To install it and take the first steps, see the [README](../README.md); to learn
to use it, [the tutorial](tutorial.md) *(extension)*, which opens beside a shell when you type
`tutorial`, or [Getting Started With IdaiOS](getting-started.pdf).

IdaiOS follows the 1987 DOMAIN manuals. What they don't have and we added is
marked **(extension)** below, and in the help pages with "Aegis extension" or
`[ext]`. `HELP EXTENSIONS` lists it all, with the few commands that do something
else than they did in Aegis.

## The Aegis shell

* **The Aegis shell** (`aegis`), written in Python from the 1987 manuals'
  descriptions: `;`, pipes, `< > >> >? >>?` redirection, `@` escapes and
  continuation lines, `'...'` and `"..."` quoting, `^name` variables (outside
  `(( ))` only after `EON`, as in Aegis) and `^1` parameters, `^"command"`
  active functions, `((expressions))`, `IF/THEN/ELSE/ENDIF`,
  `WHILE/DO/ENDDO`, `FOR ... ENDFOR` with `EXIT` and `NEXT`, scripts on the
  command search rules, `SOURCE` and `SH`.
* **Aegis names**: `//node_7ffa/path`, `~`, `\` for the parent directory,
  `/SYS` for IdaiOS's own files, wildcards (`?` `%` `*` `[ ]` `...`), name
  groups `(a b c)` and derived names (`=` and `@1`).
* **More than 100 commands**, over 80 of them Aegis's, including `LD`, `WD`, `ND`, `CATF`, `CPF`, `CPT`,
  `MVF`, `CHN`, `CRD`, `CRF`, `CRL`, `DLF`, `DLT`, `DLL`, `FPAT`, `CHPAT`, `ED`, `EDSTR`,
  `PST`, `SIGP`, `LLKOB`, `ULKOB`, `MTVOL`, `SALVOL`, `DATE`, `LVOLFS`, `ACL`, `HELP`, the variable and
  flag built-ins, and `XDMC` to give the DM a command. As in Aegis, the shell works on files, programs and nodes and the DM on the screen, and each command has one place; a DM command typed at `$` is told so (extension). Command names
  ignore case. Anything else runs as a Linux program (extension); `/bin/sh`
  drops into a Linux shell in the same pad (extension).
* **FPAT and CHPAT** use IdaiOS's own Aegis pattern translator
  (`idaios/aegis/regex.py`), not grep or sed: `%` `$` `?` `*` `[~...]`,
  `{tags}` with `@1`..`@9` and `&` in replacements, `@` escapes. The DM's
  searches and substitutes share it. `chpat file -out = ...` edits in place,
  safely (extension).
* **HELP**: `help ld` shows `/SYS/HELP/LD.HLP`. All the pages were written
  fresh for IdaiOS. Add your own `NAME.HLP` to `/SYS/HELP` or
  `~/user_data/help` (extension). With no page, HELP shows the Linux man page
  as plain text (extension; `help docker`), and `man` itself opens in the help window too, unless it is in a pipe or goes to a file (extension).
  `install.sh` puts man pages back on minimized Ubuntu Server images.
* **The IdaiOS screen** (`dm`): windows over a black desktop, with
  the DM strip along the bottom (the IdaiOS symbol (extension), `Command:`, bells, DM output), in the X11
  misc-fixed 7x13 font (6x10 on screens 768 pixels high or less). Color and
  monochrome looks. `Please log in:` at start, `LO` back to it, `EX` out to
  Linux (in Aegis, to the Boot Shell), and `SHUT` to turn the node off after asking.

## Pads

![An edit pad with a marked range](edit-pad.png)

Everything is a pad, and the same keys work in all of them:

* **Edit and read files**: EDIT (F10) or `ce name`, READ (F9) or `cv name`.
  SAVE, EXIT and ABORT; the file as it was is kept as `name.bak`. IdaiOS asks
  before dropping changes or writing over a file someone else changed.
* **Pictures, SVG drawings and PDFs in a window** (extension): READ and `cv` show them too. PgDn goes through the
  pages, `/text/` searches a PDF, dragging over its text marks it for COPY, and the DM commands `ZOOM` and `TURN`,
  or the keys + - F W and T, change how you see it. EDIT opens an SVG file as text.
* **Markdown, AsciiDoc and HTML, formatted** (extension): READ and `cv` show `.md`, `.adoc` and `.html` files with
  their headings, lists, tables, links and pictures. A click or Return follows a link. EDIT, the right mouse button and
  Shift+F9 open the text; with both windows open, SAVE brings the formatted one up to date.
  A drawing made for a white page takes on the color of the pad (extension), on web pages too; photos stay as they are.
  `paper` on the DM line (extension) puts documents and web pages on white paper instead, and back. `HELP MARKDOWN` has the rest.

  ![A Markdown file, formatted and as text](formatted.png)

* **Web pages** (extension): READ and `cv` take a web address too, and show the page in a pad,
  with its links, pictures and style sheets and no toolbar: colors, columns and boxes, in the pad's own font. A click or Return opens a link, in the same window or a new one, as
  the link asks, and Backspace goes back and Shift+Backspace forward again. The right mouse button always opens a window of its own. It keeps no cookies and runs no JavaScript. For a page that needs it, `browse` (extension)
  has Chrome, Chromium or Edge run it out of sight, and shows the result in the same kind of window. The installer
  offers Chromium for it. Sites that are
  programs, such as a map, still need a real browser. `HELP WEB` and `HELP BROWSE` have the rest.
  `CRL` makes a link to a web address (extension): `crl idaios https://idaios.org`, and `cv idaios` shows the page.

  ![A page from the web, and one in a directory](web.png)

* **Addresses with `file:`** (extension): `file:///home/grant/a.html` and `file://node_7ffa/user/grant/a.html` work
  wherever a pathname does. A directory with an `index.html`, `index.md` or
  `index.adoc` opens as that page with READ and `cv`; `opd` shows its files.

* **Directory types** (extension): a directory can show what is in it. Make one with
  `crd ~/notes; obty ~/notes notes`, and READ and `cv` show the directory as a page with its notes, the newest first, each by its
  first line. What you deleted is another one (see below), and so is a Git repository. A type is a small directory with an icon and a script in `~/user_data/types`, or in `/SYS/TYPES` for those that
  come with IdaiOS, so you can add your own: `crty` makes one, `inty` installs one that somebody else made, `lty` lists them and
  `dlty` deletes one, or turns off one that comes with IdaiOS. These were Aegis's commands for the types of files. A link to such a
  directory has its picture in the menu of links and in the window of links, and opens the page. The files stay plain files, and `opd` shows them.
  A type can also have a script `marks` that finds a word for some of the names, which `opd` shows beside them. Its page can lead to further pages, which the same script makes when you click. `HELP TYPES` has the rest.

* **Typed files** (extension): a file can have a page too. `cv accounts.csv` shows a table, with the columns of numbers set right,
  and `ce` still has the text. The name tells the type, or `obty accounts.txt table` sets it, and then `cpf`, `mvf`, `chn`,
  `dlf` and `rbak` keep it with the file. `crty bill -files` makes a type of your own, with a script that writes the page. `ld -st` and
  the tree of `opd` give each file's type. OBTY is Aegis's command; there a type named the program that read the file, and was stored with it, while
  ours is a line in a text file, `index.type`, beside it. `HELP TYPES` and `HELP OBTY` have the rest.

* **Git repositories** (extension): `cv` on a directory that holds `.git` shows what has changed since
  the last commit, all its branches, and the graph of commits. A click on a changed file shows its differences, and one on a commit what it changed. In `opd` the files are marked `changed`, `new` or `conflict`. The page also has Git's own commands
  for what you can do next, to commit, pull and push: a click writes one at a prompt, and Return runs it. When main has moved on there is the rebase,
  and if that stops at a conflict, the page says which files to sort out and has the command that goes on once you have. After it comes
  the push that replaces only your own commits, and never one on `main`. A click on a branch writes the command that switches to it,
  and there are some to make a branch and to rename yours. On main there is the merge of each branch that is on top of it. The page follows by itself when a command has ended. `dlty git` turns it off. `HELP GIT` has the rest.

* **Mark, copy, cut, paste, undo**, with named paste buffers, files (`-F`)
  and rectangles (`-R`). REDO (Shift+F7, extension) brings back what UNDO took away.
* **Copy and paste with other programs** (extension): what you copy in a pad can be pasted in the
  browser, and on a PC with Windows in any program there, and the other way round. Several lines
  from elsewhere wait on hold in a shell until you have seen them. Text only, apart from the
  pictures that XI and CPSCR make, which other programs can paste.
* **Tab finishes a name** (extension) at the `$` prompt and on the DM line: files, commands,
  `HELP` topics, users (`~`), nodes and their files (`//`), and containers. What it can still be is
  shown at the lower right. In a file, and with no name in front of it, Tab is a tab stop, as on
  the Apollo.
* **Search and substitute** with Aegis patterns: `/text/`, `\text\`,
  `s/old/new/`, `so/old/new/`, over the marked range.
* **Shell pads**: the cursor goes up into the transcript to search and copy;
  lines typed ahead wait in the input pad, still editable, until the program
  reads them; HOLD freezes the output and keeps your lines back. AGAIN
  copies the rest of any line to the input pad.
* **Use it again**: Ctrl+Up or Shift+F8 brings back an earlier line and scrolls the
  transcript to show it with its output. Ctrl+G copies the last command's output to
  the input pad, on hold, so that `s/{?*}.old/mvf & @1.new/` can turn a listing into
  commands. The command behind them, RECALL, is an extension; the 1987 manuals have
  no such keys, but John Yates, who worked at Apollo,
  [remembers](https://lists.suckless.org/dev/1106/8766.html) that people made them.
* **Every key is a line of DM commands**, in `/SYS/DM/STD_KEYS`. `KD` changes
  one and keeps it in `~/user_data/key_defs`; `CMDF` runs a file of commands,
  and `~/user_data/startup_dm` runs at log-in by itself (in 1987 you had to
  switch it on; the SR10 manuals disagree about 1988, and a film shows SR10.4
  running it).
  `~/user_data/sh/login` holds shell commands to run once at log-in (from SR10, not in the 1987 manuals).

`HELP DM_KEYS` (Shift+F12) and `HELP DM_EDIT` have the details.

## Windows

![Shells, a file and help on one screen](windows.png)

* **The first shell opens at the lower left**, with a flashing blue cursor, a
  line on the node's disk and a short `Command:` window, as on a film of an HP
  Apollo 425t running SR10.4 (not in the 1987 manuals).
* **Overlapping windows**, each in the next colour. Two 80-column windows fit
  side by side on a 1280-wide screen; on the uConsole they step down over a
  full-size shell with every legend in view.
* **GROW and MOVE** (F4, Shift+F4) with an outline you steer with the arrow
  keys or the mouse, **POP** (Ctrl+P), and `WG`, `WM`, `WP` with points and
  names for scripts. Programs are told their window's new size.
* **Icons** (Ctrl+I): a small picture of the window's text (extension; Aegis
  had icon characters), a bar chart for `dspst`, a small network for
  `netmap`, a mailbox for mail, or a question mark for `ask`. A shell on another
  node has that node's ID under its icon. What runs in it goes on running. `WI` hides a window altogether.
* **Shell windows close** when their shell ends, unless you say `WC -S`
  (extension; in Aegis they stayed unless you said `WC -A`).
* **HELP opens in its own window**. One window is
  used again for every page (extension).
* **`CP program`** runs a program in a window of its own, and
  `~/user_data/startup_dm` can lay out your screen with `WDF` and `CP`.
* **`WSAVE`** keeps the windows you have now, with their places, files and directories, and they
  are there again at your next log-in (extension; an Apollo forgot them). They are DM commands in
  `~/user_data/windows_dm`, to read and edit. What was running in a shell doesn't come back.
  `WSAVE` with a pathname keeps them in a file of their own, to open when you want them.
  `HELP WSAVE` has the rest.
* **Mouse**: drag an edge or corner to grow, the legend to move (extension), click the legend to bring the window up (extension), the
  bare desktop to mark out a new window (extension); middle button pops, right button reads the file
  under the pointer. Everything can also be done from the keyboard.

`HELP DM_WINDOWS` has the details.

## The Domain network

![A shell on another node, then in a container there](network.png)

* **`//node_9e00/etc/hosts`** is a file on node 9E00, by the same name from every
  node, in the shell, in pads and in the arguments of Linux programs.
* **`crp -on 9e00`** is a shell on that node in the same pad ("creeping on"). The
  legend shows the node and your directory there, and EDIT, READ and HELP open on your own screen.
  `-me` takes your working and naming directories along; `crp "command" -on 9e00`
  runs one command, `pst -n` and `sigp -n` reach the processes there.
* **Names from `/`** are on the node you are on, also after `crp`, and that is how
  `wd`, `ld`, legends and messages show them: `/user/grant`. They show a `//` name
  only for a file on some other node.
* **Docker containers are nodes too** (extension): `ld //` lists the ones running on every
  node, and `crp -me //docker_5dc4` opens a shell in one from anywhere.
* **`ctnode node_9e00`** adds a node. Nodes find each other by mDNS; you compare a
  short code, type your password once, and CTNODE introduces the new node to all
  the others (all extensions; Aegis asked for a name and a node ID). `lcnode` shows
  who answers, and `uctnode` takes a node out, everywhere (extension).
* **`/user/grant`** is your home, the same place from every node, and `crp` starts you there.
  It is a link to the node where your account lives; `chhdir` moves it (the link, and telling
  every node, are extensions). The homes themselves are in `/local_user` on each node, which only
  whoever looks after the nodes needs to know. Neither directory is in the 1987 manuals; they
  are a custom an Apollo user remembers.
* **`syhdir`** (extension) makes your homes on two nodes the same, for when a laptop has been on a trip.
  It shows what it will do and asks first. What was changed or deleted on one node follows on the other,
  a file that changed on both is kept twice. Your setup in `user_data` comes along: links, keys, start-up files and directory types. What is only
  about one node, such as its screen's settings, stays. If a node goes away in the middle, type it again.

* **`netmap`** (extension) draws the network: a line for each network, the nodes on it by their
  hex IDs, and their containers. Yours is the filled box, and one that stops answering turns
  dashed. The cable, if you have one, is a line of its own. `cp netmap` on the DM line gives it a window of its own.

![The network map: three nodes, one of them switched off, and two containers](netmap.png)

* **A cable goes before Wi-Fi** (extension). Nodes plugged into one network switch find each other
  there without a router and with nothing to set up, because each one's address follows from its node
  ID. Pull the cable out, and the next command goes by Wi-Fi. `lcnode` shows which
  nodes are reached which way (extension). When a node leaves the cable, the others say so on the DM line,
  `//node_32d8 has left the cable.`, and again when it is back (extension). Apollo's ring had
  something like it: the node behind a break told the rest where to look.

* **A node that doesn't answer** doesn't hold you up (extension). The DM says which one it is waiting
  for, and you go on; the file opens, or is saved, when the node answers. At the `$`, a command says
  the same, and Ctrl+Q stops it. If your home is out of reach, the DM uses the home on this node
  and says where the file went. A node that is known to be off is not waited for again: new
  shells start at once in the home on this node, and the DM says when the other is back.

There is no IdaiOS daemon: everything goes over ssh, with keys kept in
`~/.ssh/idaios`, and files over sshfs under `/net`. Plain `ssh node-9e00`, `scp` and
`git` work too. `HELP NETWORK` has the details.

## Mail

![New mail in a shell, a message in a read pad, and the mailbox at the lower right](mail.png)

`mail grant` opens an edit pad to write in, and `mail` lists what you haven't read; `mail 12` opens
message 12. The mailbox is in your home, so every node shows the same mail, and your nodes can write to
you: `catf build.log | mail grant -s "Build done"` at the end of a job on one node shows up on
the screen of another. The DM says which user it is from (a line in the message names the node), and then a small mailbox with its flag up stands beside the
Wi-Fi bars until you have read everything.

Messages are numbered text files in `~/user_data/mail`, which `fpat` can search. There is no mail
server: a node hands the message to your home node over ssh, and if that is off, keeps it and
tries every few minutes (`mail -waiting`). For now mail goes only to yourself, not to other people or the internet.

![The mail window: boxes, the list, a message, the transcript and the Mail prompt](mailwin.png)

`mail -menu` does the same in a window of its own. The arrow keys choose a message and Return reads it.
The eight boxes are Ctrl+F1 to Ctrl+F8, and each one only types a command at the `Mail>` prompt, so the
transcript has everything you did, and `do cleanup.do` can do it again from a file. As an icon it is a
mailbox, with its flag up while there is unread mail.

You type only as much of a command as tells it from the others. `rep 12` will do, and the transcript shows
`REPly 12`: the letters that are needed are the capitals, so you learn them as you go. Ctrl+Shift writes
out what you have typed before you press Return. Both are extensions, after the programs that Mentor
Graphics made for the Apollo.

MAIL is not in the 1987 manuals. Apollo sold mail as a product of its own, DPSS/Mail, whose manual we haven't
seen; its 1988 index lists a mail command. The options, the numbered files, drafts, waiting mail and the
sign for unread mail are extensions, and so is the whole mail window: that index says Apollo's mail had
menus too, but we haven't seen them. `HELP MAIL` has the details.

## What you deleted or replaced

`rbak ~/notes/plan` brings back a file that `dlf` or `dlt` deleted, or one that `cpf`, `cpt` or `mvf`
replaced with `-r`, for 30 days (extension). Nothing of it is on the screen and there is nothing to empty: it waits
in `~/user_data/deleted`, a plain directory for each day, and goes by itself. `rbak -index` lists what can
come back, and `-nkeep` deletes for good. `cv ~/user_data/deleted` shows that list as a page (extension), and
`crl ~/user_data/links/deleted ~/user_data/deleted` puts it in the menu of links with a wastebasket in front. What Linux programs such as `rm` delete isn't kept. In Aegis,
RBAK read only backups.

## Older versions of a file

Each SAVE keeps a version (extension), and a longer name leads to it: `catf notes.txt/-1` shows the version before
this one, and `/yesterday`, `/2026-12-30` and `/original` work too. `ld notes.txt/` lists them, and
`cpf notes.txt/-1 notes.txt -r` puts one back. Every command that reads takes such names, and so do CV and Linux
programs started from the shell. In a Git repository the commits are the versions. Elsewhere Git keeps them out
of sight in `~/user_data/versions`, all of them for 30 days and then the last of each day. What a program such as
VS Code saves there isn't seen until the next SAVE. Aegis by itself kept no versions, but Apollo's DSEE did, and
had such names for them. `HELP VERSIONS` has the rest.

## Backups

`backup -on` (extension) has your home saved every night to another node, in full once a week and only
what changed on the other nights, as the operators of Apollo sites did with tapes. A node that was off
or away from home at the set time makes up for it when it can reach the other one. `backup` shows how
it stands, and mail tells you if there has been no backup for a week.

`rbak ~/notes/plan` brings a file back from the newest backup that has it, `rbak -index ~/notes/plan`
lists its earlier versions (extension), and `wbak` makes a backup by hand. A backup is an ordinary
compressed tar file, checked on the other node after it is written.

WBAK and RBAK are Aegis's. A folder in place of the tape, incremental backups that go by what is on
the tape, finding the right backup without its number, and tar as the format are extensions.
`HELP BACKUP`, `HELP WBAK` and `HELP RBAK` have the details.

## Printing

`prf report.txt` prints a file, with a heading and page numbers, and `fmt memo | prf -npag` a document
that is already in pages. A printer on the Wi-Fi network needs no setting up: a node that you carry from
one house to another finds the printer of the house it is in. A printer that only one node can see,
on its USB port for instance, prints for all of them. `prf -read` lists what is waiting on every node,
with what the printer says when it is stuck, and `prf -cancel 12` calls a job back.

PRF, its options and its `PRF>` prompt are Aegis's. Ubuntu's CUPS does the work of Aegis's print
server. Finding printers by itself, asking the other nodes, `-sides 2` for both sides of the paper, and printing PDF
files and pictures are extensions, and so are `-read` and `-cancel` outside the prompt. `HELP PRF` has the details.

## A browser, and other desktop programs (extension)

![IdaiOS, then the browser it lent the screen to](borrowed-screen.png)

Type `firefox` in a shell and it borrows the whole screen, the way big programs did on
the Apollo. **Ctrl+E** goes back to IdaiOS with the browser still running. The pad it
was started from shows a `Firefox>` prompt: Return goes back to it, an address opens
there, `SCALE 1.5` changes its size and `QUIT` ends it. Any installed program with
an entry among the desktop's applications works the same way, and `BORROW program` runs
one that doesn't have one. `HELP BORROW` has the details.

It is set up once with `./install/install.sh --apps`, which adds Sway (a small Wayland
window system that shows just the one program), wl-clipboard (for copy and paste between it and the
pads) and Firefox if there is no browser. With `--chromium` as well it is Chromium, started with `chromium`. The
program runs as you, on a console and in a log-in session of its own; a sudo rule
lets you do two things without a password, show that console and go back.

## On a Windows PC (extension)

In WSL, the Ubuntu that Windows can run, IdaiOS takes the whole screen from an icon in the
Windows Start menu. Type `slack`, `code`, `gitkraken`, `chrome` or any other name from the Start
menu and the Windows program opens; Alt+Tab comes back. `WIN` lists them and starts one whose
name you only half know, the disk of Windows is `/windows`, and `ASIDE` puts IdaiOS aside. The other
nodes reach the PC like any node while IdaiOS is open there, with no setting in Windows. `HELP WIN` has the details, and
[Installing](installing.md#windows) the steps.

## ASK: a language model at the $ prompt (extension)

![A chat in a shell pad (the answers here are scripted)](ask.png)

* **`ask how do I rename all my .txt files?`** gives one answer. **`ask`** alone starts a
  chat, kept as a pad that `ask -resume` goes on with. `catf log | ask what went wrong?`
  sends text along.
* **`what's a pad?`** works without `ask` (extension). A line typed at the prompt that ends in
  `?` goes to ASK if it could not have worked as a command. `?` is also a wildcard, so
  commands come first: `ld notes?` lists files as ever. `HELP ASK` has the exact rule.
* **It works here, not just talks.** It reads the help pages, files on any node, and runs
  commands. What only looks runs at once. Everything else, Linux programs included, is
  shown to you first and waits for `y`.
* **The model is a part you can change.** Claude is the usual one (`-model claude`, `sonnet`,
  `haiku`). The prompt, `Claude>`, and the pad say who answered. Without an API key the usual
  one is the model on your own node.
* **`-model local` is a model on one of your own nodes** (extension), such as a Jetson, run by
  [Ollama](https://ollama.com). Every node can ask it, over the Domain network's ssh; Ollama
  itself stays closed to the network. A small model gets the fitting help pages with each
  question and can only look, not change anything. `HELP LOCAL` sets it up, with IBM's
  Granite 4.1, and explains how it works; `tests/quiz.py` measures how good a model is at IdaiOS.
* **`help -search rename files`** finds help pages by what they say, for you and for the model.
* **`idaios-mcp`** is an MCP server that gives other programs, such as Claude Code, the same
  tools by the same rules. It opens no port; other machines start it over ssh.

How it fits together (`idaios/ask/`):

```
  you, in a pad          another program (Claude Code)
       |                          |
   chat.py  <-->  models.py    server.py
       |          claude.py       |          who talks to whom
       |          local.py        |
       +--------- tools.py -------+          run_command, read_pad, write_pad, help ...
                  gate.py                    what needs your yes
```

The model never touches the node. It can only ask for a tool; IdaiOS checks the request,
asks you if need be, does it, and sends back the result. To add a model, write a subclass of
`Model` with one method, `reply`.

To use Claude, `ask` needs an Anthropic API key, which `ask -key` keeps in `~/user_data/ask/key`, readable only
by you. `HELP ASK` has the steps and says what leaves the node; `HELP MCP` has the server's.
If a safety check stops one of Claude's answers, the request lets Anthropic try the fallback
model it recommends for that; the pad shows which model answered.

## More tools

![The statistics display and the clock](dspst.png)

* **Text tools** that join with `|`: `SRF` sorts, `DLDUPL` drops repeated lines, `TLC` changes
  characters, `EXFLD` picks out fields, `LAMF` puts files side by side, `REVL` reverses each
  line, `FPATB` finds whole blocks, `PAGF` and `FMC` lay out pages and columns, `TEE` keeps a
  copy.
* **Comparing**: `CMF` for files, `CMT` for trees.
* **FMT**, the text formatter, with its dot requests and macros, and **DCALC**, the desk
  calculator, in any number base.
* **DSPST**, the statistics display, draws bar charts of what the node is doing over the shell's
  window; `CLOCK` (extension) is a clock in a small one.
* **A directory on top of a shell** (extension): `OPD` shows it as a tree of names, and CV,
  READ or the right button on a directory open a window with one. A click selects a name, a
  box goes to a directory, and a name dragged to another directory moves there. Each of these is
  a command typed for you (`SEL`, `WD`, `OPD`, `MVF`), so the transcript has all you did and
  its lines can be run again as a script. A command that changes files waits for Return.
  A directory of some type has the type's small picture in place of the box, and may have words beside
  the names in it.
  The prompt is `OPD>` as long as the directory is there. `QUIT` takes it away, and the prompt
  is `$` again.

  ![A directory at the top of a shell's window](directory.png)
* **Zip and tar files open like directories** (extension): `ld parts.zip`, `wd parts.zip/lib`, `cv parts.zip/readme`,
  and in the tree of `OPD` an archive has a box like a directory. `CPF` and `CPT` copy out of it, and nothing has to be
  unpacked first. An archive can only be read. `COMPRESS` makes one (`compress notes` makes `notes.zip`) and `UNCOMPRESS`
  unpacks one (both extensions, with names from Apollo's Unix environment). `HELP ARCHIVES` has the rest.
* **LINKS** (extension, Ctrl+D) is a window with the links you use most, in the directory `~/user_data/links`
  (`~/links` before 0.87, which moves them):
  web pages, files and directories. `LINK` adds what is in the window you are in, and Aegis's `CRL` a web address.
  A click on the IdaiOS symbol, to the left of `Command:`, brings up the same links as a menu
  (extension, `LINKS -MENU`). Directories among them open beside their names, and what you pick
  is a CV command, as if you had typed it. The tutorial, the manual, the keys, what is new and the help pages are in the menu from
  the start, out of `/SYS/LINKS`.

  **Action links** do something (extension). A link to a script in `~/com` runs it, and a link to
  windows that `WSAVE` kept in a file opens them. So a page that needs BROWSE, or a desk laid out for some
  work, is one click in the menu. A triangle marks them. The files themselves are still shown
  like any other. The tutorial is one of these. `HELP LINKS` tells how to make them.

  ![The menu of links](links.png)
* **EDFONT**, the font editor, draws the icons, which are characters of a font as on an Apollo.
  `ICON -C` gives a window any of them. What the mouse draws is typed as a command
  (`circle 15 15 8`), so the transcript can be run again *(extension)*. Fonts in BDF, your own
  icons over the standard ones, and drawing the icon of a directory type are extensions too.

  ![EDFONT with the mail icon](edfont.png)
* **Ctrl+E** (extension) puts away what EDFONT, `MAIL -MENU` or `OPD` shows and leaves the
  transcript. Return on an empty line brings it back.
* **CALC** (extension) is a pocket calculator in a window: trigonometry, logarithms, powers and a
  memory, with keys to click or type. COPY takes its number, PASTE brings one, and UNDO takes
  back a key.

  ![The calculator](calc.png)

* **WIFI** and **BLUETOOTH** (extensions) list what is near and join or connect the one you pick
  by its number, through NetworkManager and BlueZ.
* **EDACL** changes rights (they are Linux permissions underneath), `UMASK` those of new files,
  and `TZ` the shell's time zone.
* **Help for every DM command**: `help dm_commands` for all of them, `help xc` for one.

Not built, of the Aegis commands that would make sense here: `SELECT`, `MACRO`, `PPRI`
and `ABTSEV`, among others.

## The indicators at the lower right (extension)

![Wi-Fi, Bluetooth, battery and the time](status.png)

Unread mail, Wi-Fi strength, Bluetooth, battery and the time stand in the DM's output window while it has
nothing to say. A message takes the whole window for ten seconds, then they come back. What a
node doesn't have is left out. `status` gives the numbers, `status -off` puts them away, and
`status -24` shows a 24-hour clock. A bolt beside the battery means that it is charging, and a
plug that the node is on power without charging. All of it is an extension of Aegis.

## The screen saver, and the screen timeout

![A white line on black, with its trail](saver.png)

After 10 minutes without a key or the mouse, a line wanders over a black screen with its trail
behind it (extension; not in the 1987 manuals, but a user remembers moving lines on the Apollo).
`saver` starts it now, `saver 5` after five minutes, `saver off` keeps it away. Any key ends it,
and does nothing else.

Then the DM line asks for your password, and the screen comes back as it was (extension; the
manuals have nothing like it). It asks only if you typed a password to log in, so `dm --no-login`
never does. `saver -nolock` does without it, and `saver -lock` has it again. It guards this screen
and keyboard, not a Linux console where you are logged in, not Windows underneath on a PC, and
not a memory card that somebody takes out.

After half an hour the display is turned off: the light behind a built-in panel, or a monitor's
signal, so that it goes to sleep. `scrto` is the Aegis command for that; `scrto 15` is Aegis's own
setting, and `scrto -none` leaves the display on. Our half hour, remembering the setting, the password, and
turning the display off while a browser has it are extensions. `HELP SAVER` and `HELP SCRTO` have
the details.

## Pictures of the screen

`cpo cpscr` on the DM line, or CPSCR in a shell, copies the screen to a file, as on the Apollo. Here it is a PNG picture (extension; Aegis
wrote its own GMF and GPR files), upright and dot for dot the size of the screen. With CPO, or
on the Print Screen key (extension), the command itself isn't in the picture.
Without a name the picture goes to `~/user_data/screens` (extension), which is the same folder from every node.
If the node with your home is off, it goes to your home on this one, and CPSCR says so (extension).
The picture has the symbol and the name of IdaiOS at the bottom (extension), so that nobody takes it
for one of an Apollo. The symbol is on the screen too, and a click on it shows your links and the version.
The picture goes to the paste buffer as well (extension): on a Windows PC, and in a program that has
borrowed the screen, Ctrl+V puts it in an e-mail, in Slack or on a web page. PASTE in a pad still
gives the last text.
`xi` on the DM line, also as on the Apollo, does the same with one window, or with the part of it
that is marked, without the cursor and the windows in front. `xi -f name` writes a file instead. PNG
files, pasting in other programs, and a part of the screen between two points are extensions; Aegis
wrote a GMF file each time.
On a Windows PC, `cpf ~/user_data/screens/desk.png /windows/Users/tom/Pictures/=` puts one in the Pictures
folder of Windows, ready to upload to a web page.

## Alarms

`send_alarm 'The build is done.' -me` puts a line of text in a small window on your screen,
wherever you are logged in; `-node 9e00` sends it to whoever is at that node. It takes neither the
cursor nor your place. SEND_ALARM is Aegis's. The DM showing alarms itself is an extension: in
Aegis a separate program, the alarm server, did it.

## Editing in scripts

`edstr` changes text on its way through a pipe, and `ed` is the line editor, for scripts that change
a file: both with Aegis patterns. `stcode 80001` says what an old Apollo status code meant, and
`stcode -linux 13` (extension) does it for Linux's.

## Black and white, and variables for every shell

`mono` on the DM line turns the whole screen black and white, and back again; it is in color when
you log in. After it, `inv` turns the windows white on black and `bgc` the desktop grey. `env EDITOR vi` gives a variable to every shell opened afterwards, and in
`~/user_data/startup_dm` to the first one as well. In Aegis, `ENV` could set variables only in a
start-up file; on the DM line that is an extension.

## Locks and disks

`llkob` lists the files that are locked, and by which process (the process is an extension).
`lkob` locks a file and `ulkob` unlocks it. Linux doesn't let anybody take a lock away from a
running process, so `ulkob -f` offers to end the process instead, and asks first (an extension; Aegis
took only the lock). `salvol` checks a disk that isn't mounted, writes nothing while it looks, and
asks before it repairs. Checking first, and checking the image of a disk in a file, are extensions.

`mtvol f /floppy` mounts a USB stick under a name of your own, as Aegis did with its disks, and
`dmtvol f` dismounts it. A volume is known again by its name, whatever it is plugged in to. What the
letters stand for (F a stick or card, S a USB disk, W a disk inside) is an extension, and so are the
list that `mtvol` alone shows, and drives of Windows: on a PC the C: drive is `/windows`.

## Keys

F1 to F12 carry the low-profile Apollo keyboard's legends, plain / shifted:
CMD/SHELL, COPY/CUT, PASTE/UNDO, GROW/MOVE, MARK/INS, LINE DEL, CHAR DEL/REDO (REDO is an extension),
AGAIN/recall, READ, EDIT/SAVE, EXIT/ABORT, HOLD/HELP. Having them on F1 to F12 is an
extension: the Apollo had separate keys for them, and its own F1 to F8 are Ctrl+F1 to
Ctrl+F8 here. Esc goes back to the input line from anywhere (extension).

The other keys of a PC do DM work too (extension). Delete is CHAR DEL in text, deletes all of what
you dragged over, types `dlf` with the selected names in a directory's tree and waits for Return, and marks
a message in the mail window. Print Screen is CPSCR, Scroll Lock is HOLD, Pause is ICON, and the menu key reads
the file whose name the cursor is on. Shift+Delete, Ctrl+Insert and Shift+Insert are CUT, COPY and PASTE,
and Ctrl+Home and Ctrl+End go to the top and bottom of the pad. `SYS/HELP/DM_KEYS.HLP` lists the rest.

**The key card** (extension): hold Ctrl or Shift down by itself and a card along the bottom of
the screen shows what F1 to F12 do, alone, with Shift and with Ctrl. The line for the key you hold
stands out. Let go and it is gone. Typing capitals doesn't bring it up.
Apollo applications came with paper cards for a holder on the keyboard, each with the
application's name on a tab. This one has no tab, to save a line of the screen. It changes by itself, and has the colors of the window it is for: in the mail window it is the card for
mail, and a key that you changed with `KD` shows what it does now.

`KEYCARD` (extension) says how it behaves: `-HOLD CTRL` leaves Shift out, `-OFF` leaves it to the
command, and `-WAIT 1` has it come later. `KEYCARD` alone, or Shift+F6 (extension), shows the card
to stay; it then keeps out of the cursor's way. `-PAD` adds the numeric keypad and `-PAD K0` the whole
Keychron K0 Max. `HELP KEYCARD` has the rest.

![The key card with the keypad](keycard-pad.png)

![The key card for the mail window](keycard.png)

A numeric keypad standing on the left does the work of the Apollo's left-hand key block
(extension): the middle rows match it key for key, with CMD above the up arrow and NEXT WNDW in
the middle of the arrows. `HELP KEYPAD` has the layout, and what to program on a Keychron
K0 Max and K1 Max.

![The Keychron K0 Max and K1 Max as an Apollo keyboard](keychron-map.png)

[Keyboard maps to print](keymaps/README.md) has this one, one for a Samsung laptop, and paper cards for
F1 to F12 on any keyboard and the uConsole.

`SCALE [1|2|3|4|+|-|AUTO]` (extension) and `FL [7x13|6x10|AUTO]`, on the DM line, change the text size at
once and remember it in `~/user_data/dm/settings`. Aegis's `FL` loaded any font file, for the pads opened after it;
AUTO and remembering it are ours.
