# Extensions of Aegis {.appendix}

This appendix lists everything in IdaiOS that isn't from Aegis, as the 1987 manuals describe it. In IdaiOS itself, `help extensions` shows the same list, and the help page of each command has the details. i{extensions of Aegis}

## Commands That Are Extensions

!table(extcmds | Commands That Aegis Didn't Have)

| Command | What it does |
|---|---|
| ASIDE | Goes to the Linux desktop, or on a PC to Windows. DESKTOP is its other name. |
| ASK | Asks a language model a question, or holds a conversation. The model is Claude, or one on your own node. At the `$` prompt, a line that ends in `?` and is no command goes to ASK by itself. |
| BACKUP | Backs up your home every night, to another node or disk |
| BLUETOOTH | Connects a Bluetooth device, picked from a list |
| BORROW | Runs a browser or other desktop program on the whole screen |
| BROWSE | Shows a web page after its JavaScript has run |
| CALC | Opens a pocket calculator in a window |
| CASEMODE | Has wildcards and the search for commands ignore case |
| CLOCK | Shows a clock |
| COMPRESS, UNCOMPRESS | Make a zip or tar file, and unpack one. The names are from the Unix environment of Domain/OS. |
| FONT | Picks the font for all text |
| KEYCARD | Shows the key card to stay, or sets which keys bring it up and whether the numeric keypad is on it |
| LINKS, LINK | A window or a menu with the links you use most, action links among them, and making one |
| NETMAP | Draws a map of the nodes and their containers |
| OPD, CLD, SEL, UNSEL | Show a directory at the top of a shell's window, open and close directories in it, and select names. The mouse types them. |
| PAPER | Puts documents and web pages on white paper, or on the color of the pad |
| SAVER | Starts the screen saver, a moving line, or sets when it starts and whether it takes your password to end it |
| SCALE | Makes the text larger or smaller |
| STATUS | Controls the pictures at the lower right |
| SYHDIR | Makes your homes on two nodes the same |
| TUTORIAL | Opens six lessons for newcomers, beside a shell to practice in |
| VERSION | Shows the version. The program `idaios-update` changes it. |
| WIFI | Joins a Wi-Fi network, picked from a list |
| WIN | Starts a Windows program, or copies files to Windows, where IdaiOS runs inside Windows |
| WIRE | Shows which nodes are reached by cable, and turns the messages about who leaves it on or off |

XI is Aegis's, but its PNG files, pasting them in other programs, and copying a part of the screen between two points are ours. Some smaller DM commands are ours too: GRAPHICS, behind CTRL/E, which leaves the transcript alone; ZOOM and TURN, for pictures and PDF files; BACK and FORWARD, which go to the web page before and after; TOW, which goes to the transcript, and RECALL, which is behind CTRL/up arrow, CTRL/down arrow, SHIFT/F8 and CTRL/G. The program `idaios-mcp`, which lets other programs use your nodes, is ours, and so is DM, which starts the Display Manager, with its options. Addresses that begin with `file:` are taken wherever a pathname is, and so are names that lead into a zip or tar file, such as `parts.zip/readme`, and names of the older versions of a file, such as `todo.txt/-1` and `todo.txt/yesterday`. Types with a script, in `/SYS/TYPES` and `~/user_data/types`, and the file `index.type` are ours. Aegis had types only for files, and a program for each.

## Commands That Work Differently

!table(extdiff | The Same Name, but a Different Meaning)

| Command | In IdaiOS | In Aegis |
|---|---|---|
| SHUT | Returns to Linux. -POWEROFF turns the node off. | Shut the node down |
| CPT -R | Copies over the target and leaves its other files alone | Deleted the target first. -MS did what -R does here. |
| CPT -DU | Copies only files that are newer | Not in CPT. In CPF, -DU meant something else. |
| CRTY, INTY, LTY, DLTY, OBTY | For types of directories and files, each with a script and an icon. -FILES for CRTY. OBTY keeps what it sets in `index.type`. `notes`, `git`, `deleted` and `table` come with IdaiOS, and DLTY turns them off. | For types of files, each with a program. The type was part of the file |
| LVOLFS -A | Adds the file systems in memory | Reported on the whole network |
| LD -DTC | When the attributes last changed | When the file was created |
| CHN, CPF, MVF -L | Lists what is done | CHN used -S; CPF and MVF used -LF |
| ULKOB -F | Ends the process that has the lock, after asking | Took the lock away and let the process run on |
| ACL, EDACL | Linux permissions, with three entries | Lists as long as you liked |

## Additions to Aegis Commands

!table(extadd | Additions to Aegis Commands)

| Command | What we added |
|---|---|
| CV | Shows directories, zip and tar files, pictures, SVG drawings and PDF files, Markdown, AsciiDoc and HTML files formatted, web pages, and the index page of a directory or the page of its type, and the pages of files that are of a type |
| CHHDIR | Changes a link in `/user`, on every node |
| CHPAT | -I, and -OUT = to change a file in place |
| CRD | -TYPE |
| CP | A shell when no program is named; options after the name; CP CRP, CP NETMAP and CP DSPST |
| CPSCR | PNG files, with the name IdaiOS at the bottom; a name with the node and the time; -R; its keys; pasting the picture in other programs |
| CRL | A web address, which the link then leads to |
| CRP | Containers; a `//` name without -ON; windows opening on your own screen |
| CSR | `/SYS/COM` and the Linux PATH |
| CTNODE | -AT, -LOGIN, network codes, telling the other nodes |
| DATE | -UTC |
| DSPST | Figures as text outside a pad; its own rows for the network; its icon |
| ED | The reason after the `?`; a status for scripts; files of any size |
| EDFONT | Fonts in the format BDF; your own icons over the standard ones; the icons of directory types; a command in the transcript for each move of the mouse; SAVE, CUT, PASTE, OPEN -NEW, and lines with many points |
| EDSTR | A pattern in front of a command meaning every line that matches; several W for one file |
| EQS | -I |
| EXPORT | *name*`=`*value*; names keep their case |
| HELP | Linux manual pages, man in the help window, your own pages, TOPICS, EXTENSIONS, -SEARCH, one window for all pages |
| ICON | -R, which reads the icons again |
| LCNODE | Containers, silent nodes, nodes not added yet; the code and address in -ME |
| DLF, DLT, DLL | Keeping what they delete for 30 days, for RBAK; -NKEEP |
| CPF, MVF, CHN | Taking the type along that OBTY has set, in `index.type` |
| CPF, CPT, MVF, CPL, CRL | Keeping what -R replaces for 30 days, for RBAK; -NKEEP |
| LD, WD, CPT | Zip and tar files, as if they were directories |
| LD | The types other than `uasc`, `dir` and `link`; containers in `ld //` |
| LLKOB | The process that holds each lock |
| MAIL | All of the options and what they do, and the mail window. Apollo's mail was a separate product (see the end of this appendix). |
| MTVOL, DMTVOL | What the letters W, S and F stand for; the list of volumes; drives of Windows, with C: as `/windows`; images of disks; -FU ending the processes that use the volume |
| PRF | Finding printers by itself; printing through another node without being told; part of a printer's name; PDF files and pictures; -SIDES; -READ and -CANCEL outside the prompt; HELP at the prompt; job, printer and cut lines in its messages |
| RBAK | What was deleted or replaced, for 30 days; a folder as the tape; finding the backup that has the file; -BEF; -INDEX without a name, and for the versions of a file. Files keep their rights without -SACL, and -R deletes nothing until the saved copy is there. |
| PST | -ALL, -U and -LONG |
| SALVOL | A check before it asks about repairs; files that hold the image of a disk |
| SCRTO | Half an hour where Aegis had 15 minutes; the setting is remembered; the key that lights the screen does nothing else; your password; works with a borrowed screen |
| SEND_ALARM | Works without an alarm server; the sender and the time; longer text; -USER and -ME reach every screen of that user |
| SET | The prompt `OPD>` while OPD shows a directory |
| SIGP | -PAUSE and -C; process numbers |
| STCODE | -LINUX |
| TZ | Changes one shell and not the node |
| UCTNODE | Takes the node out on every node |
| WBAK | A folder as the tape, on which nothing is written over; incremental backups that go by the tape; several names in one backup; full names; tar as the format |

## Extensions in the Display Manager

* F1 to F12 as the DM keys, and Apollo's F1 to F8 on CTRL/F1 to CTRL/F8.
* Copying and pasting between pads and other programs, and XD -HERE, which keeps a deletion from them.
* The key card, which shows the function keys while Ctrl or Shift is held down, and SHIFT/F6, which has it stay.
* COMPLETE, which finishes a name, and TAB for it. `kd TAB th ke` makes TAB only the next tab stop again, as it was in Aegis.
* REDO, and SHIFT/F7 for it.
* A numeric keypad as the left-hand keys, and the names F13 to F24.
* ESC, HOME, END, PGUP, PGDN, CTRL/TAB, SHIFT/CTRL/TAB, SHIFT/TAB, CTRL/J, CTRL/W, CTRL/up and down arrow, SHIFT/F8, CTRL/G and CTRL/S. CTRL/E and k{RETURN} for the transcript alone. Print Screen, Scroll Lock, Pause and the menu key. DELETE on a name, a message and dragged text. INSERT and DELETE with CTRL or SHIFT. CTRL/HOME and CTRL/END. In a web page, BACKSPACE to go back and SHIFT/BACKSPACE to go forward.
* With the mouse: marking text by dragging, also in a PDF, moving a window by its legend, bringing it up with a click there, marking out a new window on the bare desktop, opening an icon with a click, and the wheel.
* Shell windows that close when the shell ends. In Aegis that was a choice, WC -A; the usual way was WC -S.
* TAB, HOME, END, PGUP and PGDN while growing and moving.
* ENV on the DM line to set a variable for the shells to come. In Aegis that worked only in a start-up file.
* The IdaiOS symbol to the left of the DM's prompt. A click on it brings up a menu of links, and shows the version. A link to a directory of some type has the type's picture there, such as the wastebasket for what you deleted.
* The pictures at the lower right, the mailbox for unread mail among them, and messages that go away by themselves.
* Icons that are pictures of their windows, a second size of the icons for small screens, and `~/user_data/fonts`.
* The standard places of the second to fifth windows, and the size of the first on a small screen.
* `startup_dm` in `user_data`, run without being asked for.
* WSAVE, which keeps the windows there are for the next log-in or in a file with a name, and CP's `-wd`. With `wsave -for` in it, a file for CMDF fits every screen.
* One DM for a built-in screen and a monitor, and unsaved pads that survive an accident.

## Extensions in the Shell and the Network

* Linux programs as commands, and `/bin/sh` in the same window.
* `/SYS` for IdaiOS's own folder, and `~`*name* for a person's home.
* Docker containers as nodes.
* Going by cable where there is one and by Wi-Fi where there isn't, and addresses on the cable that follow from node IDs.
* Reaching a node that runs inside Windows, through a call that it makes to the others.
* Going on with your work while a node doesn't answer, being told what a command waits for, and waiting only once for a node that is off.
* mDNS, ssh, sshfs and `/net` underneath the network, and CUPS underneath PRF.

## Not in the 1987 Manuals

These aren't ours, but the 1987 manuals don't have them. We know them from later manuals, or from people who used the machines.

* CTRL/I for icons, from a guide of 1990.
* The menus and commands of EDFONT, from the manual of 1988. The 1987 manual has the command itself and leaves its menus to another book.
* Bringing back a command with its output, and copying the last output to the input pad. John Yates, who worked at Apollo, remembers keys for both that people made with DM commands.
* HELP COMMANDS, which was there by 1990.
* The `sh/login` file, from the manuals of 1988.
* The layout of the mail window, from the debugger in a brochure of 1988. Boxes that only type a command, DO, short commands that the transcript writes out, and CTRL with SHIFT to write them out, from the programs of Mentor Graphics.
* A mail command, from Apollo's index of manuals of 1988, for a product called DPSS/Mail. A user name as the address, and writing in the text editor, as an Apollo user remembers. The mailbox picture follows the MAIL icon in a brochure of 1988, but the drawing is ours.
* In PRF: -CHECK, -LIST_PRINTERS, job numbers and the file `startup.prf`, from the manuals of 1988.
* -TID in WBAK and RBAK, from the manuals of 1988. A nightly backup, in full once a week, as an Apollo user remembers an operator making it.
* `/user` and `/local_user`, as an Apollo user remembers.
* Moving lines on an idle screen, as an Apollo user remembers. The command is ours.
* SALVOL -V, from the manuals of 1988.
* A window that opens, pops, moves or grows lighting the dark screen, from a manual of 1988.
* CTRL/E and k{RETURN} for borrowed screens, from the programs of Mentor Graphics.
