# Introduction {.chapter}

IdaiOS turns small computers that run Linux into a network of workstations that work together as one system. Each computer is called a **node**. A node can use the files and run the programs of every other node, and a file has the same name wherever you are. i{node}

You work at a node through its screen and keyboard. The screen can show many **windows** at once, and each window can hold a different piece of work: a file you are editing, a program that is running, a help page. You can move the windows, change their size, and let them overlap like papers on a desk.

IdaiOS recreates the way Apollo workstations worked in the 1980s. It contains no Apollo software. The name is Greek for "of Mount Ida", a title of Zeus, who carried the aegis; say *ih-DYE-oss*. Two programs do most of what you see:

* The **Display Manager**, or **DM**, runs the screen. It opens, moves and closes windows, and it is the editor you use on every kind of text. It listens to the keys, and to commands you type on the bottom line of the screen. i{Display Manager (DM)}
* The **shell** runs in a window. It listens for commands such as DATE or COPY_FILE, runs them, and shows what they answer. You can have as many shells as you like. i{shell}

f{layers} shows how these parts fit. The programs you use are at the top. The Display Manager and the shell are in the middle, and under them is the network that makes many nodes one system. Ubuntu Linux, at the bottom, runs the hardware. You seldom need to think about it, but it is always there, and every Linux program works from the shell.

!fig(layers | The Parts of IdaiOS | layers.svg | 4.6in)

This chapter takes you from logging in to logging off. It assumes that IdaiOS is installed on your node. If it isn't, see Appendix A.

## Logging In

Turn on your node. After Linux has started, the screen goes black except for one line along the bottom, as in f{login}. The `Please log in:` prompt means that nobody is using the node. i{logging in}

!fig(login | The Display Before You Log In | f_login.png | 4.3in)

To log in:

1. Type your user name and press k{RETURN}. This is your name on the Linux system underneath.

    ```
    Please log in: «grant»
    ```

2. Type your password and press k{RETURN}. The password doesn't show as you type it.

    ```
    Password:
    ```

If the name or the password was wrong, the prompt comes back, with the reason beside it. Only the person the node was set up for can log in at its screen.

If your node has started to a Linux prompt instead, type `dm` and press k{RETURN}. x{}

## Understanding the Initial Display

After you log in, the display looks like f{initial}. i{display, parts of}

!fig(initial | The Display After You Log In | f_initial.svg | 6.0in)

The first lines in the window tell you which version of IdaiOS you have. Under them are the free and total space on the node's disk, in blocks of 1024 bytes, the node's ID, and its entry directory. Chapter 2 explains the last two.

The numbers in the figure are explained here.

<div class="deflist narrow" markdown="1">

| | |
|---|---|
| **1** | The **legend** names the window. The first shell is `pad0000`. The letters in boxes tell you about the window's state; Chapter 4 explains them. i{legend} |
| **2** | The **transcript pad** keeps everything the shell has said, and everything you typed. You can go back in it as far as you like. i{transcript pad} |
| **3** | The **input pad** is where you type to the shell. The `$` is its prompt. i{input pad} |
| **4** | The **cursor**, a blue block that flashes, shows where your typing goes. There is only one on the whole screen. |
| **5** | The **DM input window** has the prompt `Command:`. You type commands to the Display Manager here. To its left is the symbol of IdaiOS, a mountain. Click it for a menu of links, which Chapter 2 describes. x{} i{DM input window} i{symbol of IdaiOS} |
| **6** | The **alarm window** shows two bells when a program has written something in a window that you can't fully see. i{alarm window} |
| **7** | The **DM output window** shows what the Display Manager has to say. Just after you log in, it welcomes you. When it is quiet, small pictures show the Wi-Fi, Bluetooth, the battery and the time, and a mailbox if you have mail. x{} i{DM output window} |

</div>

## Finding the Keys

The Apollo keyboard had a set of keys with names such as k{READ}, k{EDIT} and k{CMD}. A PC keyboard doesn't, so IdaiOS gives their work to the function keys along the top. x{} t{keys1} lists them. We use the names in this manual, because the names say what the keys do. i{function keys} i{keys!function keys}

!table(keys1 | The DM Keys)

| Key | Alone | With SHIFT |
|---|---|---|
| F1 | k{CMD} Go to the DM input window | k{SHELL} Open a new shell |
| F2 | k{COPY} Copy the marked text | k{CUT} Remove the marked text |
| F3 | k{PASTE} Put it here | k{UNDO} Take back the last change |
| F4 | k{GROW} Change a window's size | k{MOVE} Move a window |
| F5 | k{MARK} Mark a place | k{INS} Insert, or type over |
| F6 | k{LINE DEL} Delete the line | Show the key card, to stay x{} |
| F7 | k{CHAR DEL} Delete the character | k{REDO} Make it again, after k{UNDO} x{} |
| F8 | k{AGAIN} Use this line again | Bring back an earlier line |
| F9 | k{READ} Read a file | Read the file named here |
| F10 | k{EDIT} Edit a file | k{SAVE} Save the file |
| F11 | k{EXIT} Save and close | k{ABORT} Close without saving |
| F12 | k{HOLD} Hold the output still | k{HELP} Show what the keys do |

You don't have to learn the table now. SHIFT/F12 brings the list up on the screen whenever you want it, and k{EXIT} puts it away.

For a quick look, hold down the CTRL key or the SHIFT key by itself. x{} After a moment a card along the bottom of the screen shows what F1 to F12 do in the window you are in: alone on the lowest line, with SHIFT and with CTRL above it. The line for the key you hold stands out. Let go, and the card is gone. If IdaiOS runs inside Windows, use the left SHIFT key: holding the right one for eight seconds offers to turn on Windows' Filter Keys. If the card gets in your way, or you would like it to stay, Chapter 8 tells how to change it. i{key card} i{function keys!showing}

On the uConsole, hold down Fn and press the number keys: Fn/1 is F1, Fn/0 is F10, Fn/- is F11 and Fn/= is F12. For the SHIFT column press Shift first, then Fn, then the number. If you press Fn first, the keyboard leaves Shift out, and you get k{EXIT} where you wanted k{ABORT}. i{uConsole!function keys}

If you have a numeric keypad, stand it on the *left* of the keyboard. It takes the place of the Apollo's left-hand keys, so your left hand steers the cursor while your right hand has the mouse. x{} Appendix B shows the layout. i{keypad}

## Moving the Cursor

What you type goes where the cursor is, so moving the cursor is the first thing to learn. i{cursor!moving}

* The **arrow keys** move it one character or line at a time. From a shell's input pad, the up arrow takes you into the transcript above it.
* k{NEXT WNDW} (CTRL/TAB) moves it to the next window. x{} i{NEXT WNDW key}
* k{CMD} (F1) moves it to the DM input window, on the bottom line.
* ESC brings it back to the input line of your window, from anywhere. x{}
* With a **mouse**, point and click the left button.

Try it. Press the up arrow a few times, and the cursor climbs into the transcript. Press ESC, and it is back at the `$` prompt.

## Entering Shell Commands

Look at the bottom line of the shell's window. If the cursor isn't after the `$`, press ESC. Now type: i{commands!shell}

```
$ «date»
```

Press k{RETURN}. Your line moves up into the transcript, and under it the shell writes the answer:

```
2026/12/27 07:58:32 UTC Sunday
```

Now ask for a list of the files in your directory. The command is LIST_DIRECTORY, or LD for short. i{LD command}

```
$ «ld»
Directory "/user/grant":

hello       names       projects    report.txt  todo.txt

5 entries.
```

Almost every command has a long name that says what it does, and a short one that is quick to type. The long names work too, and so do capitals: `ld`, `LD` and `list_directory` are the same command.

Many commands take **options**, words that begin with a hyphen and change what the command does. This one asks for all the attributes: i{options}

```
$ «ld -a»
```

If you type a command that doesn't exist, or name a file that isn't there, the shell tells you, with a question mark and the name of the program that complained. Nothing is harmed.

```
$ «catf nosuch»
?(catf) "nosuch" - no such file or directory
```

## Correcting Errors

While you are typing a line, you can go anywhere in it and change it. i{errors!correcting}

* k{BACKSPACE} removes the character before the cursor.
* k{CHAR DEL} (F7) removes the character under the cursor.
* k{LINE DEL} (F6) empties the line.
* The left and right arrows move within the line. What you type is inserted where the cursor is.
* k{INS} (SHIFT/F5) changes from inserting to typing over what is there. The `I` in the legend goes out. Press it again to change back.

These keys work the same way in a file, in the DM input window, and everywhere else on the screen. There is only one editor to learn.

## Letting TAB Finish a Name

You don't need to type a name to its end. Type the beginning and press TAB, and the DM types the rest. x{} i{names!finishing} i{TAB key}

```
$ «catf rep»
```

If `report.txt` is the only name here that begins with `rep`, the line becomes `catf report.txt`. If there are several, TAB goes as far as they agree and shows them at the lower right. Type another letter or two, and press TAB again. When there are more names than there is room for, each TAB shows the next ones.

It works for commands as the first word of a line, for topics after HELP, and for names on other nodes that begin with `//`. If a name has a space in it, TAB adds the quotation marks. It also works in the DM input window. In a file, after a space and on an empty line, TAB moves to the next tab stop.

## Using Earlier Lines Again

You don't need to type a line twice. i{recalling commands}

* CTRL/up arrow brings back the line you typed before, and then the one before that. x{} The transcript moves with it, so that you see the line where you first typed it, with the answer it got. CTRL/down arrow comes forward again. You can change the line before you press k{RETURN}. SHIFT/F8 does the same as CTRL/up arrow. x{}
* k{AGAIN} (F8) copies the rest of the line the cursor is on to the input pad. Move up into the transcript, stop at any text you want, a command or part of an answer, and press it. i{AGAIN key}

## Entering Display Manager Commands

Some commands are for the Display Manager and not for the shell. To type one, press k{CMD} (F1). The cursor jumps to the `Command:` prompt at the bottom of the screen. i{commands!Display Manager}

Try the command with the shortest name of all. It tells you where the cursor was:

```
Command: «=»
```

The answer appears at the right, in the DM output window:

```
Line 1, column 1, x 19, y 751.
```

After the command, the cursor goes back to where it came from.

Most of the keys in t{keys1} are DM commands too. k{SHELL}, for example, gives the command `cp /com/sh`. You could type it instead. Chapter 4 tells you more, and Chapter 8 shows how to give the keys commands of your own.

If the DM doesn't understand you, it says so in the same place:

```
?(dm) "NOSUCH" - not a DM command
```

## Looking Back in the Transcript

A window shows you part of a **pad**. The pad is all of the text; the window is only as big as you made it. As new lines arrive, older ones go out of sight at the top, but they are still in the pad. i{pad} i{scrolling}

* PGUP and PGDN move the pad by half a window. x{}
* CTRL/T goes to the top of the pad, and CTRL/B to the bottom.
* CTRL/V shows the latest output and puts the cursor on the input line.
* The wheel of a mouse scrolls the window under the pointer. x{}

If a program writes faster than you can read, press k{HOLD} (F12). An `H` appears in the legend and the output waits. Press k{HOLD} again to let it go on. CTRL/A makes a window hold by itself at every full screen. i{HOLD key}

## Getting Help

There is a page of help for every command. Type HELP and the name: i{help} i{HELP command}

```
$ «help ld»
```

The page opens in a window of its own, as in f{help}. Read it, scroll it and search it as you would any other text, and press k{EXIT} (F11) to close it.

!fig(help | A Help Page | f_help.png | 4.4in)

These are good places to start:

!table(help1 | Useful Help Pages)

| Type | To see |
|---|---|
| `help commands` | All of the shell's commands, one line for each |
| `help dm_commands` | All of the Display Manager's commands |
| `help dm_keys` | What the keys do (or press SHIFT/F12) |
| `help network` | How the nodes work together |
| `tutorial` x{} | Six short lessons, in a window beside a shell |
| `help extensions` x{} | What IdaiOS adds to Aegis |
| `help topics` x{} | Every page there is |
| `help -search rename files` x{} | The pages that say something about renaming files |

HELP also knows Linux programs. If there is no IdaiOS page, it shows the Linux manual page: try `help tar`. `man tar` opens in the same window. x{}

## Stopping a Program

If a program runs on and you want it to stop, press CTRL/Q in its window. i{stopping a program} i{CTRL/Q}

Many programs read what you type until you tell them there is no more. CTRL/Z says so. It is the **end-of-file** character. i{CTRL/Z} i{end of file}

The shell is a program of that kind. If you press CTRL/Z at the `$` prompt, the shell ends and its window closes. x{} You can always get another one with k{SHELL} (SHIFT/F1).

## Ending the Session

When you have finished, log off. This protects your files if other people can reach the node. Press k{CMD} and type: i{logging off} i{LO command}

```
Command: «lo»
```

The windows go away, and the `Please log in:` prompt returns. If you still have a program running or a file that isn't saved, the DM refuses, and tells you why:

```
?(dm) a program is still running in a shell.  LO -F logs off anyway
```

Two other commands go further: i{EX command} i{SHUT command} i{turning off a node}

<div class="deflist narrow" markdown="1">

| | |
|---|---|
| `ex` | Leaves IdaiOS and returns to the Linux prompt. Type `dm` there to come back. x{} |
| `shut` | Turns the node off, after asking you. |

</div>

Always turn a node off this way before you unplug it. Like any computer, it may lose files if the power goes while it is writing.

LO, EX and SHUT are commands of the Display Manager. In a shell, put XDMC in front: `xdmc lo`.

## Congratulations

You can now log in and out, give commands to the shell and the Display Manager, correct your typing and find help. The next chapter explains where things are kept. If you would like to edit a file first, go on to Chapter 3.

!ext

* TAB finishing a name. On the Apollo it was always the next tab stop.
* The function keys F1 to F12 as the DM keys, the numeric keypad on the left, ESC, PGUP, PGDN and CTRL/TAB. The commands behind them are Aegis's.
* The key card on the screen while you hold down CTRL or SHIFT, and SHIFT/F6 to have it stay. Apollo's key cards were made of paper.
* Typing DM to start the Display Manager, EX returning to Linux, and its -F. In Aegis, EX went to the Boot Shell, where GO started the Display Manager again.
* SHUT asking first and turning the node off. In Aegis it left the node on, at the prompt of a small program in its boot PROM.
* The symbol of IdaiOS at the left of the bottom line, and its menu.
* The pictures of Wi-Fi, Bluetooth, battery and time, and of a mailbox.
* CTRL/up arrow, CTRL/down arrow and SHIFT/F8 to bring back earlier lines. The Aegis shell kept no list of them; k{AGAIN} was the way to use a line again. John Yates, who worked at Apollo, remembers keys that people made for themselves to bring back a command with its output.
* A shell's window closing when the shell ends. In Aegis it stayed until you closed it.
* The tutorial.
* HELP TOPICS, HELP EXTENSIONS, HELP -SEARCH, and Linux manual pages in HELP.

The flashing blue cursor, the place of the first window and the line about the disk are not in the 1987 manuals. They come from a film of an Apollo 425t running SR10.4.
