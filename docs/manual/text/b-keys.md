# Keys {.appendix}

Every key can be changed with the KD command, as Chapter 8 explains. These are the standard definitions. The commands in the last column are the Display Manager's.

## The Function Keys

!fig(fkeys | The Function Keys | fkeys.svg | 6.2in)

f{fkeys} shows Apollo's DM keys as they are on the function keys. x{} i{keys!table of} i{function keys}

!table(fkeyst | What the Function Keys Do)

| Key | Name | Command | With SHIFT | Command |
|---|---|---|---|---|
| F1 | k{CMD} | `tdm` | k{SHELL} | `cp /com/sh` |
| F2 | k{COPY} | `xc` | k{CUT} | `xd` |
| F3 | k{PASTE} | `xp` | k{UNDO} | `undo` |
| F4 | k{GROW} | `wge` | k{MOVE} | `wme` |
| F5 | k{MARK} | `dr; echo` | k{INS} | `ei` |
| F6 | k{LINE DEL} | `cms; tl; xd -here` | the key card x{} | `keycard` |
| F7 | k{CHAR DEL} | `ed` | k{REDO} x{} | `redo` |
| F8 | k{AGAIN} | copies the rest of the line to the input pad | earlier line x{} | `recall` |
| F9 | k{READ} | `cv` | read the name here | `cv -here` |
| F10 | k{EDIT} | `ce` | k{SAVE} | `pw` |
| F11 | k{EXIT} | `pw; wc -q` | k{ABORT} | `wc -q` |
| F12 | k{HOLD} | `wh` | k{HELP} | `cv /SYS/HELP/DM_KEYS.HLP` |

Apollo's own F1 to F8 are CTRL/F1 to CTRL/F8. They are free for you, except in the mail window, where they pick its boxes. There, CTRL and SHIFT pressed together write out a short command. x{}

Hold down Ctrl or Shift by itself to see all of this on the screen, as a key card. x{} It shows your own definitions too. SHIFT/F6 has it stay, and `keycard -pad` puts the numeric keypad on it. x{} i{key card}

## Keys for Moving

!table(movekeys | Keys for Moving)

| Key | What it does |
|---|---|
| Arrows | Move the cursor one character or line |
| HOME, END x{} | The start and end of the line |
| PGUP, PGDN x{} | Half a window up or down. With SHIFT: the top or bottom line in the window |
| SHIFT/arrows | Move the pad under the cursor |
| CTRL/T, CTRL/B | The top and bottom of the pad |
| CTRL/V | The latest output, with the cursor on the input line |
| CTRL/HOME, CTRL/END x{} | The same as CTRL/T and CTRL/B |
| CTRL/K | The start of the next line |
| TAB x{} | Finishes the name you are typing; where there is none, the next tab stop |
| SHIFT/TAB x{} | The tab stop before |
| ESC x{} | The input line |
| CTRL/TAB x{} | k{NEXT WNDW}: the next window |
| CTRL/L | The window before |
| SHIFT/CTRL/TAB x{} | The next icon |

## Keys for Windows

!table(winkeys | Keys for Windows)

| Key | What it does |
|---|---|
| CTRL/P | k{POP}: brings the window to the top, or sends it to the bottom |
| CTRL/D x{} | The window with your links, and away with it |
| CTRL/E x{} | The transcript alone, without what OPD, EDFONT or MAIL -MENU shows above it. k{RETURN} on an empty line brings that back. |
| CTRL/I | Turns the window into an icon, and back |
| CTRL/Y | The same as k{EXIT} |
| CTRL/N | The same as k{ABORT} |
| CTRL/M | Read-only on or off |
| CTRL/F | Draws the screen again |
| Print Screen x{} | A picture of the screen, in `~/user_data/screens`. Windows may keep this key for itself: see `help cpscr`. |
| Pause x{} | The same as CTRL/I |
| Menu x{} | Reads the file whose name the cursor is on |

## Keys for Editing

!table(editkeys | Keys for Editing)

| Key | What it does |
|---|---|
| BACKSPACE | Deletes the character before the cursor |
| BACKSPACE, SHIFT/BACKSPACE in a web page x{} | Back to the page before, and forward again |
| DELETE | Deletes the character at the cursor, as k{CHAR DEL} does |
| DELETE on text you dragged over x{} | Deletes all of it |
| DELETE on a name in a directory's tree x{} | Types the command that deletes the selected names. k{RETURN} does it. |
| DELETE in the mail window x{} | Marks the message to be deleted |
| CTRL/W, CTRL/DELETE x{} | Deletes to the end of the word |
| SHIFT/DELETE, CTRL/INSERT, SHIFT/INSERT x{} | k{CUT}, k{COPY} and k{PASTE} |
| CTRL/C, CTRL/O | Copy, and paste |
| CTRL/X | Forgets the mark, or stops what you were doing |
| CTRL/R, CTRL/U | Repeats the last search, forward and backward |
| CTRL/J x{} | Types a tab character |

> **NOTE:** CTRL/V does *not* paste, as it does on many systems. Use k{PASTE} (F3) or CTRL/O. CTRL/C copies, and doesn't stop a program. For that, use CTRL/Q.

## Keys for Shells

!table(shellkeys | Keys for Shells)

| Key | What it does |
|---|---|
| CTRL/Q | Stops the program i{CTRL/Q} |
| CTRL/Z | End of file. At the `$` prompt, ends the shell. Also closes the mail window, and a window whose program has ended x{} i{CTRL/Z} |
| CTRL/up arrow, CTRL/down arrow x{} | Lines you typed before, each with its output in view |
| CTRL/G x{} | Copies the last command's output to the input pad, on hold |
| CTRL/S, Scroll Lock x{} | Hold |
| CTRL/A | Hold at every full screen |

CTRL/G and CTRL/S were other DM commands in 1987. Here they do what many Apollo users are said to have set them to do, and what other systems do.

## A Numeric Keypad on the Left {.ext}

The low-profile Apollo keyboard had a block of DM keys to the left of the letters. If you stand a separate numeric keypad there, it does their work. x{} f{keypad} shows it. The middle rows match the Apollo's, key for key. i{keypad}

!fig(keypad | The Keypad | keypad.svg | 3.6in)

The second name on a key is what it does with SHIFT. The keypad doesn't type digits, whatever Num Lock says, except when you are logging in.

If your keypad can be programmed, as the Keychron K0 Max can, its other keys can become k{READ}, k{EDIT}, k{EXIT}, k{HOLD} and more. `help keypad` lists the codes to give them.

## Maps to Print

There are keyboard maps to print in the folder `docs/keymaps` of the project, https://github.com/grantcv1/idaios: paper cards for F1 to F12 on any keyboard and on the uConsole, a map for the Keychron K0 Max and K1 Max, and one for a Samsung Galaxy Book5 Pro 14" laptop. Each shows which keys are extensions of Aegis. i{keyboard maps} i{printing!keyboard maps}
