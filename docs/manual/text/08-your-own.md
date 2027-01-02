# Making It Your Own {.chapter}

Sooner or later you will want the system to start the way you like it, and a key to do the thing you do most. Everything you change is kept in text files in your own directory, so you can read them, edit them, and copy them to another node.

## Files That Run When You Log In

t{startup} lists four files that the system looks for. None of them is there until you make it. i{startup files} i{logging in!files that run}

!table(startup | Startup Files)

| File | What it holds | When it runs |
|---|---|---|
| `~/user_data/startup_dm` | DM commands | Each time you log in x{} |
| `~/user_data/windows_dm` x{} | The windows that WSAVE kept | Each time you log in, after `startup_dm` |
| `~/user_data/sh/startup` | Shell commands | In every shell you open |
| `~/user_data/sh/login` | Shell commands | Once, in the first shell, when you log in |

i{startup_dm file}

A line that says `mail` in `sh/login`, for example, lists your new mail each time you log in.

Each node reads these files from its own `user_data`. SYHDIR brings them from one node to another, except for `windows_dm`, which goes with the screen (see Chapter 6). x{} If your home is on another node, use the pathname `/local_user/`*name*`/user_data/...` to edit the files of the node you are on.

## Arranging the Screen

Put the windows you always want in `startup_dm`. This one was used for f{startup}: i{windows!standard places}

```
(0,0)dr; (598,480) wdf 1
(606,0)dr; (1020,480) ce ~/todo.txt
clock
```

The first line sets the place of the first shell. WDF, for window default, sets one of the five places where new windows go. The second opens a file in a place of its own, between two corners. The third starts the clock. x{} The numbers count dots, across and then down, from the top left corner of the screen. The command `=` tells you the numbers for the cursor. i{WDF command}

!fig(startup | A Screen Arranged by startup_dm | f_startup.png | 4.0in)

If you want the first shell to fill the screen, use numbers that are larger than the screen: `(0,0)dr; (9999,9999) wdf 1`.

To try the file without logging in again, close the windows it opened before, and run it: i{CMDF command}

```
Command: «cmdf ~/user_data/startup_dm»
```

## Keeping the Windows You Have

Instead of writing the places down, you can arrange the windows as you like them and have the system remember them. x{} i{WSAVE command} i{windows!keeping for the next log-in}

```
Command: «wsave»
```

They open again when you log in, in the same places: files at the line you were on, web pages from their address, and shells in the directory they were in. What was running in a shell does not come back. To keep the windows and leave at once, type `wsave; shut`.

WSAVE writes DM commands to `~/user_data/windows_dm`, which you can read and edit: i{windows_dm file}

```
wsave -for 1280 994
(0,500)dr; (800,955) cp -wd /user/grant/notes
(606,0)dr; (1200,480) ce /user/grant/todo.txt; [12,1]
```

The first line is the size of the screen. On a screen of another size the places are adapted. Any file that CMDF runs can have such a line. x{} CP takes the directory to start in after `-wd`. x{} The next WSAVE writes the file anew, and keeps the one before it as `windows_dm.bak`.

With a name, WSAVE keeps the windows in a file of their own, and your next log-in stays as it was. x{} You can have one for each kind of work, and put a link to it in the menu of links: i{action links}

```
Command: «wsave ~/desks/writing»
$ «crl ~/user_data/links/Writing ~/desks/writing»
```

A click on `Writing` then opens those windows beside the ones that are there. Make the directory `~/desks` first, with CRD.

Windows for files on another node open when that node answers. You can go on working meanwhile.

While `windows_dm` is there, `startup_dm` still sets keys, colors and standard places, but opens no windows. To go back to `startup_dm` alone, delete it: `dlf ~/user_data/windows_dm`.

## Defining Keys

A key is a line of DM commands. KD, for key definition, gives a key a new one. The definition goes between the name of the key and the letters KE, for key end. i{keys!defining} i{KD command}

```
Command: «kd F1 es 'ld -a'; en ke»
```

Now CTRL/F1 types `ld -a` and presses k{RETURN}. ES types text, and EN ends the line. i{ES command}

The eight keys CTRL/F1 to CTRL/F8 are free for you. They were F1 to F8 on the Apollo, and that is their name in KD. t{keynames} shows how to write the names of keys.

!table(keynames | Names of Keys for KD)

| Name | Key |
|---|---|
| `F1` to `F8` | CTRL/F1 to CTRL/F8 |
| `^P` | CTRL/P |
| `COPY`, `READ`, `SHELL` ... | The DM keys, by the names in t{keys1} |
| `NP0` to `NP9` | The numeric keypad |
| `F1S` | An S at the end means SHIFT |

If a definition needs to ask for something, use an ampersand and the question. Your answer goes in its place. This makes CTRL/F2 ask for a node and open a shell there:

```
Command: «kd F2 cp crp -on &'Node: ' ke»
```

And this makes CTRL/F3 go to the input line and type `help`, so that only the name is missing:

```
Command: «kd F3 ti; es 'help ' ke»
```

`kd F1` by itself shows what a key does, and `kd F1 ke` leaves the key with nothing to do. Your definitions are kept in `~/user_data/key_defs`. The standard ones are in `/SYS/DM/STD_KEYS`, which is worth reading for ideas.

### CTRL/X, CTRL/V and CTRL/Y as on a PC

These three keys are the Apollo's. CTRL/X cancels the mark, CTRL/V goes to the latest output, and CTRL/Y is k{EXIT}, which saves and closes the window. On most systems today they cut, paste and redo. If your fingers expect that, type these lines once: i{CTRL/X, CTRL/V and CTRL/Y as on a PC} i{keys!as on a PC}

```
Command: «kd ^X xd ke»
Command: «kd ^V xp ke»
Command: «kd ^Y redo ke»
```

REDO is an extension. x{} The keys no longer do what they did on the Apollo. F11 is still k{EXIT}, and `abrt` and `ti; pb` on the DM line do the work of the other two. To have the Apollo's keys back, give them their standard definitions again:

```
Command: «kd ^X abrt ke»
Command: «kd ^V ti; pb ke»
Command: «kd ^Y pw; wc -q ke»
```

> **CAUTION:** CTRL/Z doesn't undo. It is end of file, and ends a shell. k{UNDO} is SHIFT/F3.

## Adding Commands of Your Own

A script in `~/com` is a command, as you saw in Chapter 5. If you want the shell to look for commands in other places too, add them, and put the line in your `sh/startup` file to make it last: i{CSR command} i{commands!adding your own}

```
$ «csr -a ~/bin»
```

## Adding Help Pages {.ext}

If you write commands, write help for them. x{} A help page is a plain text file with a name in capitals that ends in `.HLP`. Put it in `~/user_data/help`. This makes a page for the command `greet`: i{help!writing pages}

```
Command: «ce ~/user_data/help/GREET.HLP»
```

From then on, `help greet` shows it, and `help -search` finds it.

## Adding Types of Directories and Files {.ext}

Chapter 3 showed a directory of notes that opens as a page. You can teach the system other kinds of directories. x{} CRTY makes a type, here one for photos: i{directory types!making} i{types!of directories} i{CRTY command}

```
$ «crty photos»
Type "photos" created.  Edit its files in /user/grant/user_data/types/photos
```

It works as it is, and shows a list of the files. To make it your own, change its text files with CE:

<div class="deflist" markdown="1">

| | |
|---|---|
| `type` | What it is, in one line. Below that, names or wildcards, one to a line: a directory that has all of them is of this type. |
| `files` | Names or wildcards of files, one to a line. A file with any one of them is of this type. You can leave it out. |
| `icon` | 18 lines of 24 characters, where `#` is a dot. The window shows it as an icon. |
| `small` | The same in small, for the menu of links and the tree: 10 lines, each of up to 13 characters. You can leave it out. |
| `show` | A script. It gets the name of the directory or file as `^1` and writes a page, `index.md` or `index.html`. |
| `marks` | Another script, which you can leave out. It finds words for names in the directory, such as `paid` for a bill, and OPD shows them under Mark. |

</div>

This `show` puts the photos of a directory on a page:

```
ld ^1/?*.jpg -c | edstr 's/?*/![](<&>)/' >index.md
```

The name of the directory and that of the type are in the title bar, so the page doesn't repeat them.

Now `crd ~/crete -type photos` makes a directory that opens as such a page. The script works in an empty directory that goes away with the window, so it leaves nothing among your files.

For a type of file, add -FILES. This one is for files whose names end in `.bill`, and its page shows how the file begins: i{types!of files} i{CRTY command!-FILES}

```
$ «crty bill -files»
Command: «cv water.bill»
```

What is in a file may come from anybody. A script should put it on the page as text, and never run it.

LTY lists the types, and DLTY deletes one. A type that comes with IdaiOS it turns off instead, until you type INTY and the name. INTY installs one that somebody else has made, from a directory or a zip file. Read its scripts `show` and `marks` first, since CV and OPD run them with all the rights you have. i{INTY command} i{LTY command} i{DLTY command}

```
$ «inty kicad ~/downloads/kicad-type.zip»
$ «lty»
```

`help types` has the rest.

## Drawing Icons

The mailbox, the calculator and the other fixed icons are characters of a font, as they were on the Apollo. The DM command ICON gives a window any of them. This makes the window an icon with the calculator on it: i{ICON command} i{icons!choosing}

```
Command: «icon -c $»
```

EDFONT, for EDIT_FONT, draws them. Type it in a shell, with the character to begin with: i{EDFONT command} i{icons!drawing} i{fonts!drawing}

```
$ «edfont icons $»
```

!fig(edfont | Drawing an Icon | f_edfont.png | 4.6in)

Pick a tool in the menu Draw, and drag on the character. Each move becomes a command below, such as `line 2 3 9 3`, so you can also type it, and run a piece of the transcript again with SOURCE. x{} UNDO takes back the last one. `<<<` and `>>>` go to the character before and after. CTRL/E puts the drawing away for a longer look at the transcript, and k{RETURN} on an empty line brings it back. x{} i{CTRL/E}

```
Edfont> «quit -save»
```

This keeps your drawing in `~/user_data/fonts`, and the icons on the screen change at once. x{} The standard ones are never written over: DELETE brings the standard character back.

The picture of a directory type is drawn in the same way: x{}

```
$ «edfont ~/user_data/types/photos/icon»
```

`help edfont` lists the commands, and `help icons` the characters.

## Choosing How It Looks

SCALE and FONT x{} set the size of the text, and STATUS x{} the indicators, as Chapter 4 explained. The system remembers all three, and the minutes that you gave SAVER x{} and SCRTO.

The DM command MONO turns the whole screen black and white, and back. That lasts until you log off. To have it every time, put `mono -on` in `~/user_data/startup_dm`. i{MONO command} i{black and white}

Two more DM commands go with it. INV shows the windows white on black, and BGC makes the desktop grey. Give either again to go back. i{INV command} i{BGC command}

PAPER x{} puts documents and web pages on white paper, and back. The system remembers this one too. i{PAPER command}

## Setting Up the Key Card {.ext}

The key card shows when you hold CTRL or SHIFT. x{} KEYCARD changes that, on the DM line: i{KEYCARD command} i{key card!setting up}

!table(keycardopts | Options of KEYCARD)

| Command | What it does |
|---|---|
| `keycard` | Shows the card to stay, or sends it away. SHIFT/F6 does the same. |
| `keycard -hold ctrl` | Only CTRL brings it up. You can name CTRL, SHIFT and ALT, or several of them. |
| `keycard -off` | No key brings it up; `keycard` and SHIFT/F6 still do. `-on` goes back to CTRL and SHIFT. |
| `keycard -wait 1` | Hold the key for one second first. `-wait` alone goes back to the usual time. |
| `keycard -pad` | Shows the numeric keypad too. For a Keychron K0 Max, `-pad k0` has all of its keys. `-npad` leaves it out. |
| `keycard -s` | Shows the settings |

A card that stays moves out of the way when the cursor comes under it, and a click sends it away. The settings are remembered.

## Setting Variables for Every Shell

EXPORT gives a variable to the programs that you start from one shell. The DM command ENV gives it to every shell that opens afterwards. In `~/user_data/startup_dm` it reaches the first one too: i{ENV command} i{variables!for every shell}

```
env EDITOR vi
env GREETING 'good morning'
```

You can also type it on the DM line. x{} The shells that are already open keep what they have. With only a name, ENV shows what the shell in the window was given.

!ext

* `startup_dm` in `user_data`, run without being asked for. In 1987 the line that ran it was switched off until you changed the log-in script.
* The clock.
* WSAVE and `windows_dm`, windows kept in a file with a name, and `-wd` for CP. When you logged off an Apollo, your windows were gone.
* The black desktop after MONO. In Aegis it was grey until you gave BGC -OFF.
* ENV on the DM line to set a variable. In Aegis it could only show one there.
* Help pages in `~/user_data/help`.
* Types of directories and files with a script in `~/user_data/types`, and CRTY with -FILES, INTY, LTY and DLTY for them. On the Apollo these commands were for the types of files, and a compiled program stood behind each type.
* In EDFONT, the commands in the transcript for what the mouse does, SAVE, CUT, PASTE, your own icons over the standard ones, BDF as the format, and the icons of directory types. The rest follows the manual of 1988, because the one of 1987 doesn't describe the menus.
* CTRL/E for the transcript alone, and k{RETURN} to bring the rest back.
* KEYCARD, and SHIFT/F6 for it.
* SCALE, FONT, STATUS, SAVER and PAPER, and that SCRTO's setting is remembered.

The `sh/login` file is not in the 1987 manuals. It came with SR10, in 1988.
