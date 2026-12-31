# Using the Shell {.chapter}

You have already given commands to the shell. This chapter shows how to join commands together, send their output where you want it, search and change text, and save commands in files so that you can use them again. i{shell}

## The Format of a Command

A command line has a command, usually some arguments, and sometimes options:

<pre class="format"><b>command</b> [<i>argument ...</i>] [<i>-option ...</i>]</pre>

i{commands!format of}

```
$ «cpf todo.txt todo.save -r»
```

Here CPF is the command, the two file names are its arguments, and -R is an option. Spaces separate the words. i{options}

If a word has a space in it, or a character that means something to the shell, put it in quotation marks. Between single quotes, everything is taken exactly as you typed it. An at sign (`@`) in front of one character does the same for that character. i{quotation marks} i{@ (escape character)}

```
$ «fpat report.txt -p 'the network'»
```

To put two commands on one line, separate them with a semicolon. To carry a long command on to the next line, end the line with an at sign.

Every command explains itself if you add -HELP: i{-HELP option}

```
$ «cpf -help»
```

## Sending Output Somewhere Else

A command normally writes in the transcript, and reads what you type. The symbols in t{redir} change that. i{redirecting input and output} i{input and output}

!table(redir | Redirecting Input and Output)

| Symbol | What it does | For example |
|---|---|---|
| `>` *file* | Writes the output to a file | `ld -c >listing` |
| `>>` *file* | Adds the output to the end of a file | `date >>log` |
| `<` *file* | Takes the input from a file | `flen <listing` |
| `>?` *file* | Writes the error messages to a file | `catf nosuch >?errors` |
| `|` | Gives the output of one command to the next | `ld -c | flen` |

The last of these is a **pipe**. With pipes you can build the command you need from simple ones. This shows each name in the file `names` once, in order: i{pipes}

```
$ «srf names | dldupl»
Adams, Tom
Baker, Ann
Clark, Sue
```

SRF sorts the lines, and DLDUPL deletes a line that is the same as the one before it. i{SRF command} i{DLDUPL command}

Files on other nodes work here as well. This sorts a file on one node and writes the result on another:

```
$ «srf //node_32d8/tmp/names >//node_4e0/tmp/sorted»
```

## Tools for Text

t{tools} lists the commands that are most useful in pipes. Each has a help page.

!table(tools | Commands That Work on Text)

| Command | What it does |
|---|---|
| FPAT | Finds the lines that match a pattern i{FPAT command} |
| CHPAT | Changes text that matches a pattern i{CHPAT command} |
| EDSTR | Edits lines: deletes some, puts others in, changes the rest i{EDSTR command} |
| SRF | Sorts lines |
| DLDUPL | Deletes repeated lines |
| FLEN | Counts lines, words and characters |
| TLC | Changes some characters into others, such as small letters into capitals |
| EXFLD | Takes fields out of lines |
| LAMF | Puts files side by side |
| REVL | Reverses each line |
| PAGF, FMC, FMT | Lay out pages, columns and documents |
| PRF | Prints (Chapter 6) |
| TEE | Keeps a copy of what goes through a pipe |
| DCALC | Works out arithmetic |

## Searching With Patterns

FPAT finds text in files. Name the files, then -P, then what to look for. With -L it shows the line numbers, and with -LF the name of each file: i{patterns} i{searching!in files}

```
$ «fpat ?*.txt -p Tom -l -lf»
report.txt:
(  3) Tom moved the last of the drawings to node 32D8.
(  4) Tom and Ann share them from every node now.
(  7) Tom says the map of the network was the best part.
todo.txt:
(  4)   Give Tom the new node ID
(  5)   Ask Tom about the network drawing
```

What you look for can be a **pattern**. In a pattern, some characters have a special meaning:

!table(patterns | Characters in Patterns)

| Symbol | What it matches |
|---|---|
| `%` | At the front of the pattern, the beginning of a line |
| `$` | At the end of the pattern, the end of a line |
| `?` | Any one character |
| `*` | Any number of the character before it. `?*` matches anything. |
| `[abc]` `[a-z]` | One of these characters |
| `[~abc]` | One character that is none of these |
| `{ }` | Remembers the part between the braces |
| `@` | Takes away the meaning of the character after it |

`'%Tom'` finds the lines that begin with Tom, and `'[0-9][0-9]*'` a number of any length.

CHPAT changes the text that matches. In the new text, `@1` is what the first pair of braces remembered, and `@2` the second. This turns the names in a list around:

```
$ «chpat names -p '{?*}, {?*}' '@2 @1'»
Ann Baker
Tom Adams
Ann Baker
Sue Clark
```

CHPAT writes the result in the transcript and leaves the file alone. To change the file itself, add `-out =`. x{}

The Display Manager uses the same patterns when you search or substitute in a pad.

## Turning a Listing Into Commands

Because everything on the screen is text, the output of one command can become the input of the next. This is one of the best tricks the system knows. Suppose that you want to rename all the files in a list. i{CTRL/G} i{HOLD key}

1. List the names, one to a line:

    ```
    $ «ld -c ?*.txt»
    a.txt
    b.txt
    c.txt
    ```

2. Press CTRL/G. x{} The names are copied to the input pad, which is put on hold, so nothing runs yet. If you had half typed a line, it waits below them.

3. Turn the names into commands. The ampersand stands for all that matched:

    ```
    Command: «1 dr; $»
    Command: «s/{?*}.txt/chn & @1.new/»
    3 substitutions.
    ```

    The input pad now holds three commands, as in f{hold}. Read them. If one is wrong, change it, or delete it.

4. Press k{HOLD} (F12). The shell reads the lines and runs them.

!fig(hold | Commands Waiting in the Input Pad | f_hold.png | 5.0in)

For simple renaming, a wildcard and a derived name do the same in one line, as Chapter 2 showed. But this way works with any command, and you see what will happen before it does.

Any lines you type while a program is busy wait in the input pad like this. You can go back and change them until the shell reads them. i{typing ahead}

## Running Programs in the Background

Put an ampersand at the end of a line, and the shell doesn't wait for the command to finish: i{background, running in the} i{& (background)}

```
$ «cpt projects //node_4e0/tmp/projects &»
```

You can also open another shell and go on working there. Each has its own window, and the bells call you when something happens in one that is hidden.

PST lists the processes that are running, and SIGP stops one, by its name or its number. x{} i{PST command} i{SIGP command}

```
$ «sigp 4123 -s»
```

## Finding Out Who Has Locked a File

LLKOB lists the files that are locked, with the number and name of the process that locked each. x{} i{LLKOB command} i{locks}

Aegis locked every file that a program had open. Linux locks one only if the program asks for it, so the list is short, and a file that isn't in it may still be in use.

LKOB locks a file for as long as your shell runs, and ULKOB unlocks it. Only programs that ask take notice, so this is a sign for your scripts and not a protection. i{LKOB command} i{ULKOB command}

If another process has the lock, `ulkob -f` can free the file only by ending that process. x{} It tells you which one, and asks first.

## Using Linux Programs {.ext}

If the shell doesn't know a command, it looks for a Linux program of that name and runs it. x{} The program gets its options just as you type them, so it works the way its own manual says: i{Linux programs}

```
$ «git status»
$ «python3 --version»
$ «ping -c 3 node-32d8»
```

Names of files on other nodes work in the arguments too.

To use a Linux shell in the same window, type `/bin/sh`. Type `exit` to come back. x{} i{/bin/sh}

Programs that draw all over a terminal, such as `vi` or `top`, need a kind of window that IdaiOS doesn't have yet. Use k{EDIT} in place of `vi`, and DSPST in place of `top`.

## Variables and Expressions

The shell can remember a value under a name. Set it with `:=`, and put a caret in front of the name to use it: i{variables} i{expressions} i{^ (value of a variable)}

```
$ «eon»
$ «x := 3»
$ «args "^x nodes"»
3 nodes
$ «args ((x * 14))»
42
```

ARGS writes its arguments. Double parentheses hold an **expression**, which the shell works out. EON tells the shell to put in the values of variables everywhere in a command. Without it, `^x` is just two characters, except in expressions. i{EON command} i{ARGS command}

A caret in front of a command in quotes puts in what the command writes:

```
$ «today := ^"date -d"»
$ «args ^today»
2026/12/27 Sunday
```

## Writing Scripts

A **script** is a file of shell commands. When you type its name, the shell runs the commands in it. Keep your scripts in the directory `com` in your home, and the shell finds them wherever you are working. i{scripts} i{com directory}

Make the directory, and then the file: i{example scripts}

```
$ «crd ~/com»
Command: «ce ~/com/greet»
```

Type these lines, and press k{EXIT}:

```
# greet: say hello to each name given
eon
for who in "^*" by word
  args "Hello, ^who"
endfor
```

A line that begins with `#` is a comment. `^*` stands for all the arguments you give the script; `^1` is the first, `^2` the second. The lines between FOR and ENDFOR are repeated, once for each word. i{FOR command}

```
$ «greet Ann Tom»
Hello, Ann
Hello, Tom
```

The next one is more useful. It copies every text file in the working directory to another node, and makes the directory there if it has to:

```
# backup: copy every .txt file here to another node
eon
dir := "//node_4e0/tmp/backup"
if existf ^dir then
  args "Copying to ^dir"
else
  crd ^dir
endif
cpf ?*.txt ^dir/= -r -l
```

IF runs a command, here EXISTF, and goes on to the lines after THEN if it succeeded, and to the lines after ELSE if it didn't. i{IF command}

```
$ «backup»
Copying to //node_4e0/tmp/backup
"report.txt" copied to "//node_4e0/tmp/backup/report.txt".
"todo.txt" copied to "//node_4e0/tmp/backup/todo.txt".
```

### Editing Files in a Script

EDSTR edits text as it goes by. This deletes the lines with DRAFT in them, and changes every `Tom` to `Ann`: i{EDSTR command} i{editing!in scripts}

```
$ «edstr -e /DRAFT/d -e s/Tom/Ann/g letter > letter.new»
```

ED is a line editor. It changes the file itself, and a script can type to it. The lines up to the `!` are commands for ED: find a line and change it, write the file, and quit. i{ED command} i{line editor}

```
ed -n setup <<!
/%messages/s/on/off/
w
q
!
```

`help edstr` and `help ed` list their commands.

### Saying That It Is Done

SEND_ALARM puts a line of text on a screen. Put it at the end of something that takes long: i{SEND_ALARM command} i{alarms!sending}

```
$ «greet Ann Tom; send_alarm 'All greeted.' -me»
```

A small window comes up at the top left of every screen where you are logged in, and your cursor stays where it is. `wc alarm` on the DM line closes it. With `-node 9e00` in place of `-me` the text goes to whoever is at that node. An alarm that nobody sees isn't kept; for that there is MAIL.

`help scripts` describes the rest: WHILE, READ, expressions, and how a script can say whether it succeeded.

!ext

* Linux programs, `/bin/sh`, and the Linux PATH at the end of the places the shell searches. An Apollo with the DOMAIN/IX software had Unix programs too.
* CHPAT -OUT = to change a file in place, and CHPAT -I to ignore case.
* In LLKOB, the process that holds each lock. ULKOB -F ending that process; in Aegis it took the lock away and let the process run on.
* The DM showing alarms by itself, with the sender and the time. In Aegis you first started a program called the alarm server. SEND_ALARM -ME reaching all of your screens, and not one.
* In ED, the reason after the `?`, and the status it gives a script.
* In SIGP, naming a process by its number, and the options -PAUSE and -C.
* CTRL/G, and the command RECALL -O behind it. No such key is in the 1987 manuals, but John Yates, who worked at Apollo, remembers that most people had made themselves one.
