# Using the Display Manager {.chapter}

The Display Manager is the part of the system that you see. This chapter explains how to arrange the screen: opening windows, changing their size and place, putting them away, and going between them. It also explains the commands behind the keys. i{Display Manager (DM)}

## Windows, Pads and Processes

Three words are worth keeping apart.

* A **pad** is a piece of text: a file, or the transcript of a shell. i{pad}
* A **window** is an opening through which you see part of a pad. The pad can be much longer than the window. You can even have two windows on one pad, showing different parts of it: the command `cc` opens another. i{windows} i{CC command}
* A **process** is a program that is running. Each shell is a process, and has a window for what you type and what it says. i{process}

When you close a window on a file, the file is still there. When you close a shell's window, the shell ends. When you turn a window into an icon, whatever runs in it goes on running.

## Reading the Legend

The bar along the top of a window is its **legend**. It has the window's name at the left, and letters in boxes at the right: i{legend}

!table(legend | Letters in the Legend)

| Letter | What it means |
|---|---|
| `I` | Insert: what you type pushes the rest of the line along. If it isn't there, you type over what is there. |
| `R` | Read-only: the pad can't be changed. CTRL/M changes this. |
| `S` | Scroll: new output moves the pad up as it arrives. |
| `H` | Hold: the output is waiting. k{HOLD} lets it go on. |
| `A` | Autohold: the window holds by itself at every full screen. |

The name of a shell's window is `pad0000` for the first one, `pad0001` for the next, and so on. If the shell is on another node, the legend says where it is. For a file, the legend has the file's name, and the number of the line at the top of the window.

Each new window has the next color in a fixed order, so that you can tell them apart. You don't choose the colors.

## Opening Windows

!table(open | Opening a Window)

| To open | Press | Or type at `Command:` |
|---|---|---|
| A shell | k{SHELL} (SHIFT/F1) | `cp` |
| A file to read | k{READ} (F9) | `cv` *name* |
| A file to edit | k{EDIT} (F10) | `ce` *name* |
| A program in a window of its own | | `cp` *program* |
| A shell on another node | | `cp crp -on` *node* x{} |
| A second window on this pad | | `cc` |

i{CP command} i{SHELL key}

New windows go to five standard places. The first is at the lower left, where the shell opens when you log in. On a large screen the next two are above it and beside it. On a smaller one, each is a little lower than the last, as in f{windows}.

!fig(windows | Three Windows | f_windows.png | 4.2in)

To choose the place yourself, use the mouse. Press the left button on the bare desktop, drag to the opposite corner, and let go. Then press k{SHELL}, k{READ} or k{EDIT}, and the window opens there. x{} Without a mouse, you can give the corners in the command, as distances from the top left of the screen: i{windows!placing}

```
Command: «(20,20)dr; (600,400) cp»
```

## Going Between Windows

What you type goes to the window that has the cursor, even if the window is partly behind another. i{windows!moving between}

* CTRL/TAB (k{NEXT WNDW}) goes to the next window. x{}
* CTRL/L goes back to the window you were in before.
* A click of the left mouse button puts the cursor where you point.

If the cursor would be hidden, its window comes to the top.

## Changing a Window

### Bringing It to the Top

Press CTRL/P, or the **middle button** of the mouse. A window that is partly covered comes to the top. One that isn't covered goes to the bottom, so if you press again and again, you go through the whole pile. Clicking a window's legend also brings it to the top. x{} On the Apollo the key was called k{POP}. i{POP key} i{windows!popping}

### Changing Its Size

1. Press k{GROW} (F4). An outline of the window appears, as in f{grow}, and the DM output window tells you how many characters it holds. i{GROW key} i{windows!changing the size}
2. Steer the corner of the outline with the arrow keys. With SHIFT, it takes bigger steps. HOME, END, PGUP and PGDN go all the way to an edge of the screen, and TAB changes to another corner. x{}
3. Press k{RETURN} to finish, or ESC to leave the window as it was.

!fig(grow | Growing a Window | f_grow.png | 4.0in)

With a mouse, drag an edge or a corner of the window.

To make a window fill the screen, press k{GROW}, END, PGDN, TAB, TAB, HOME, PGUP, k{RETURN}. The first two keys after k{GROW} take the lower right corner as far as it goes, and the last two do the same for the upper left one.

### Moving It

Press k{MOVE} (SHIFT/F4), and steer the outline the same way. With a mouse, drag the legend. x{} i{MOVE key} i{windows!moving}

### Closing It

Press k{EXIT} (F11) to close a window on a file and save it, or k{ABORT} (SHIFT/F11) to close it without saving. For a shell, press CTRL/Z at the `$` prompt: the shell ends, and its window closes. x{} i{windows!closing}

If a program is still running, stop it first with CTRL/Q. If nothing else works, the command `wc -f` closes the window, whatever is running in it. i{WC command}

If you would like to keep the transcript of a shell, give it a name before you end the shell. It is then a file like any other. i{PN command}

```
Command: «pn monday_work»
```

## Using Icons

When the screen gets crowded, turn a window into an **icon**. Press CTRL/I. The window shrinks to a small picture at the right of the screen, like the one in f{icon}. i{icons} i{CTRL/I}

!fig(icon | A Window as an Icon | f_icon.png | 4.0in)

An icon isn't a program waiting to be started. It is a window that you have put away, and whatever was running in it goes on.

To open it again, click it x{}, or press SHIFT/CTRL/TAB until the cursor is on it and then k{RETURN}. x{} It goes back to the place it had.

## Answering the Bells

When a program writes something in a window that is partly hidden, or in an icon, two small bells appear at the bottom of the screen. i{bells} i{alarm window} i{AP command}

!fig(strip | The Bottom Line of the Screen, With the Bells On | f_strip.svg | 6.0in)

To see what it was, press k{CMD} and type `ap`, for "alarm, pop". The window comes to the top with the cursor in it. If more than one window has called, each `ap` goes to the next. The command `aa` turns the bells off and leaves you where you are.

This is useful when you start something slow. Turn its window into an icon, do something else, and let the bells tell you when it has finished.

## Reading the Indicators {.ext}

The symbol of IdaiOS, a mountain, stands to the left of `Command:`. Click it for a menu of your links, which Chapter 2 describes, and to see the version and the node. x{} i{symbol of IdaiOS}

At the right end of the bottom line, the DM output window shows a few small pictures when it has nothing to say. x{} i{status indicators} i{STATUS command}

<div class="deflist" markdown="1">

| | |
|---|---|
| A mailbox with its flag up | You have mail that you haven't read. Chapter 6 tells you about mail. |
| Bars | The strength of the Wi-Fi signal, from one bar to four. Four dots mean that the node isn't connected. |
| The Bluetooth sign | Bluetooth is on. With a dot on each side, a device such as a keyboard is connected. |
| A battery | How full it is. A bolt beside it means that it is charging; a plug, that the machine is on power but not charging, because the battery is full or is being spared. At 15% and below, the number is there too. |
| The time | The node's own clock. |

</div>

What your node doesn't have is left out. A message takes the whole window for ten seconds, and then the pictures come back. `status` shows the figures, `status -24` changes to a 24-hour clock, and `status -off` puts the indicators away.

## Changing the Size of the Text {.ext}

If the text is too small or too large, change it. x{} It changes at once, and the node remembers it for that screen. i{SCALE command} i{FL command} i{text, size of}

```
Command: «scale +»
Command: «scale -»
Command: «scale auto»
```

SCALE draws each dot of the letters two, three or four times as large, so they stay sharp. For a smaller step, change the font: `fl 7x13` is the larger one, and `fl 6x10` the smaller.

## When You Leave the Screen Alone

If you don't touch the keyboard or the mouse for 10 minutes, the **screen saver** starts: a line wanders over a black screen, with its trail behind it, as in f{saver}. x{} i{screen saver} i{SAVER command}

!fig(saver | The Screen Saver | f_saver.png | 4.0in)

After half an hour, the system turns the display off altogether. i{screen timeout} i{SCRTO command}

Nothing is lost, and your programs go on. Press any key, or move the mouse. That key does nothing else, so you can't spoil anything by pressing it. x{} The DM line then asks for the password that you log in with, and the screen is as you left it. x{} i{password!after the screen saver} i{locked screen}

If you come back within five seconds, the system doesn't ask. Nor does it if IdaiOS was started without a log-in.

The password keeps others from this screen and keyboard. It doesn't close other ways in, such as a Linux console where you are logged in. On a PC with Windows, lock Windows as well.

!table(idle | The Screen Saver and the Screen Timeout)

| Type | To |
|---|---|
| `saver` x{} | Start the screen saver now |
| `saver 5` x{} | Have it start after 5 minutes |
| `saver off` x{} | Keep it from starting by itself |
| `saver -nolock` x{} | Have any key bring the screen back, without a password |
| `saver -lock` x{} | Ask for the password again |
| `scrto` | Show when the display is turned off |
| `scrto 15` | Turn it off after 15 minutes |
| `scrto -none` | Never turn it off |

SCRTO, for SCREEN_TIMEOUT, is a shell command. SAVER is a DM command, for the DM line. The node remembers these settings. x{}

## Using the Mouse

!table(mouse | What the Mouse Does)

| Button | What it does |
|---|---|
| Left | Puts the cursor where you point. Drag across text to mark it x{}, drag an edge or corner of a window to change its size, drag a legend to move the window x{}, click a legend to bring its window to the top x{}, click an icon to open it x{}, or click the symbol of IdaiOS for the menu of links x{}. |
| Middle | Brings the window to the top, or sends it to the bottom. |
| Right | Reads the file whose name is under the pointer. |
| Wheel x{} | Scrolls the window under the pointer. |

i{mouse}

The mouse is never needed. Everything it does can be done from the keyboard.

## Entering DM Commands

Every key you have met in this chapter gives a command to the Display Manager. If you type the commands yourself, you can do some things that no key does. i{commands!Display Manager} i{DM commands}

* Put several commands on a line, with semicolons between them.
* Put a **point** in front of a command to say where it should work. A point can be a line number, `$` for the last line, a line and column such as `[12,40]`, a place on the screen such as `(600,400)`, or text to look for, such as `/Total/`. i{points}
* Name a window to work on one that the cursor isn't in: `icon pad0001`.

Three examples:

```
Command: «ce letter»
Command: «/Total/ dr; echo; $; tr; xc»
Command: «wp pad0001»
```

The first opens the file `letter`. The second marks everything from the word "Total" to the end of the pad, and copies it. The third pops the window `pad0001`.

The shell works on things, such as files, programs and nodes. The DM works on the screen. Each command belongs to one of the two, as in Aegis. If you type one of the DM's at the `$` prompt, the shell tells you where it is. x{} From a shell, XDMC gives a command to the DM, so a script can arrange the screen too: i{XDMC command}

```
$ «xdmc icon pad0000»
```

Appendix C lists the DM commands you are most likely to need. `help dm_commands` describes every one, and `help` with a name, such as `help wc`, just that one.

!ext

* In windows: Return and a mouse click to open an icon, dragging or clicking a legend, and marking out a new window on the bare desktop. HOME, END, PGUP, PGDN and TAB while growing or moving. CP CRP.
* The keys CTRL/TAB and SHIFT/CTRL/TAB, dragging to mark text, and the mouse wheel.
* A shell's window closing by itself when the shell ends. To have it stay, as in Aegis, type `wc -s` in it.
* What the shell says when you type a DM command at the `$` prompt.
* The symbol of IdaiOS on the bottom line, and the menu that it brings up.
* The indicators, and the STATUS command.
* The SCALE command, and FL's AUTO, its changing the whole screen at once, and its being remembered. In Aegis FL took any font file, for the pads that you opened after it.
* The SAVER command. The 1987 manuals have no screen saver, but somebody who used an Apollo remembers moving lines.
* The password after the screen saver, or after the display was turned off.
* In SCRTO, half an hour as the usual time, where Aegis had 15 minutes, and a setting that is still there after a restart. The Apollo manuals don't say what became of the key that lit the screen; ours does nothing else.
* Icons that are small pictures of their windows, the ones of their own for DSPST, NETMAP, MAIL and ASK, and the node's ID under a shell on another node. Aegis drew a character from an icon font, as ours for these programs are. CTRL/I for icons is not in the 1987 manuals; it is in a guide from 1990.
