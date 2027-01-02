# A Tutorial for People Who Missed the 1980s

IdaiOS works the way an Apollo workstation did in 1985. If you grew up with Windows, a Mac or a
phone, it will look strange. It isn't hard. It only starts from other ideas, and here you meet
them one at a time, by doing something with each.

There are six short lessons. Stop after any of them. If one makes you curious, a longer path
leads on from it, and you can walk past it too.

## Before you start

**Type this at the `$` in IdaiOS, if you haven't yet:**

```
$ tutorial
```

These lessons open at the right. At the left is a shell to practice in. What you make there
goes in a directory of its own, `~/user_data/tutorial`. The window you started from is now the small
picture in the corner. Leave it there for now.

**To read on here while you work there:**

| | |
|---|---|
| With a mouse | Turn the wheel over this window. |
| With the keys | CTRL/TAB goes from window to window. Here, PGDN and PGUP turn the pages. |

On a small screen, a new window may cover these lessons. CTRL/TAB brings them up again.

CTRL/TAB means: hold down Ctrl and press Tab. Press RETURN, or Enter, at the end of every line
you type. On a uConsole, F1 to F10 are Fn and the number keys, F11 is Fn and -, and F12 is Fn
and =.

**What is Apollo's, and what is ours.** IdaiOS follows Apollo's system, which was called Aegis.
Whenever you use something that we added, a note like this one tells you:

> **Extension.** The tutorial itself is ours, and so are formatted pages like this one with links to
> click. So are the mouse wheel, PGDN, PGUP and CTRL/TAB.

## The lessons

Click one, or put the cursor on it and press RETURN. Another day, type `tutorial` again and
pick the next.

1. [You say it, and it answers](#lesson-1-you-say-it-and-it-answers)
2. [The screen remembers](#lesson-2-the-screen-remembers)
3. [There is one editor](#lesson-3-there-is-one-editor)
4. [Windows are papers on a desk](#lesson-4-windows-are-papers-on-a-desk)
5. [Say which files you mean](#lesson-5-say-which-files-you-mean)
6. [Many computers, one system](#lesson-6-many-computers-one-system)

**Longer paths,** if you want them:

- [Small tools, joined together](#path-small-tools-joined-together), after Lesson 5
- [Turn an answer into commands](#path-turn-an-answer-into-commands), after Lesson 5
- [Make the keys yours](#path-make-the-keys-yours), after Lesson 4
- [A directory that shows itself](#path-a-directory-that-shows-itself), after Lesson 3

## Lesson 1: You say it, and it answers

**You are used to** looking for the thing you want and clicking on it.

**Here** you say what you want, in a word or two. The `$` at the lower left means that the
**shell** is listening.

Ask for the date:

```
$ date
```

Your line moves up, and the answer comes under it. That is the whole idea. The rest is
vocabulary. This one lists your directory, which is still empty:

```
$ ld
```

LD is short for LIST_DIRECTORY, and the long name works too. Most commands have both.

Now say something it doesn't know:

```
$ dance
```

It tells you so, and nothing has happened. Mistakes cost nothing here.

To find out about a command, ask for help:

```
$ help date
```

The page has a window of its own. F11 is the key called EXIT, and it closes the page.

> **Extension.** An Apollo's keyboard had keys marked EXIT, READ, EDIT and so on. Yours doesn't,
> so we put them on F1 to F12. Hold down Ctrl alone for a moment to see which is which. That
> card is ours too. Apollo's was made of paper.

### Somebody else is listening

The shell looks after files and programs. The **Display Manager**, or **DM**, looks after the
screen, and it listens on the bottom line. Press F1, the key called CMD, and type an equal
sign there:

```
Command: =
```

At the lower right it tells you where your cursor was, and the cursor goes back there.

So, **for files and programs, ask the shell. For windows and keys, ask the DM.** From here on, a line
with `$` is for the shell. For a line with `Command:`, press F1 first.

> **Why?** The people who had these machines used them all day, for years. A word was
> quicker than a menu, and a word can be written down and used again.

Next: [Lesson 2](#lesson-2-the-screen-remembers), or [back to the list](#the-lessons).

## Lesson 2: The screen remembers

**You are used to** programs that show you how things are now. What you did before is gone.

**Here** it all stays, yours and theirs, as on a roll of paper. The paper is called a **pad**, and
a window shows you a part of it.

Make something long:

```
$ help commands | catf
```

That went by too fast. With the cursor in the shell, press PGUP a few times. The paper moves
back, and it is all there. CTRL/T goes to the top and CTRL/V to the newest line.

Nothing you did needs to be typed again, either:

1. Press the up arrow. The cursor climbs out of the line where you type and into the paper.
2. Go to the line where you typed `date`, and put the cursor on the `d`.
3. Press F8, the key called AGAIN. The word is back at the `$`. Press RETURN.

AGAIN takes whatever text is under the cursor, no matter who wrote it or in which window. Try it from here. Press
CTRL/TAB to come over, put the cursor on the `d` below, and press F8:

```
date -d
```

> **Extension.** CTRL with the up arrow brings back the line you typed last. We added that,
> because everyone expects it today. An Apollo had AGAIN.

> **Why?** On an ordinary terminal, a line that left the top of the screen was lost. The
> Apollo had a whole computer behind its screen, so it could keep the day's work for you to read,
> search and copy.

Next: [Lesson 3](#lesson-3-there-is-one-editor), or [back to the list](#the-lessons).

## Lesson 3: There is one editor

**You are used to** one program for notes, another for letters, and a different box to type in
everywhere else.

**Here** there is one editor, and it is the screen itself. The keys that work in a file work on
the `$` line, and everywhere else.

You are going to write down a few record albums. Press F10, the key called EDIT. The DM asks
for a name. Give it a new one:

```
Edit file: albums
```

A window opens. Type these three lines:

```
Prince: Purple Rain, 1984
Madonna: Like a Virgin, 1984
Michael Jackson: Thriller, 1982
```

Spoil something on purpose. Then press SHIFT/F3, the key called UNDO, until it is right again.

**Copy the rest.** You needn't type these four:

Dire Straits: Brothers in Arms, 1985<br>
Duran Duran: Rio, 1982<br>
The Police: Synchronicity, 1983<br>
Bruce Springsteen: Born in the U.S.A., 1984

1. Come over here and put the cursor on the `D` of Dire Straits. Press F5, MARK.
2. Go down to the last of the four lines, and then to its end with END.
3. Press F2, COPY.
4. Go back to your file, to an empty line at the end. Press F3, PASTE.

> **Extension.** The END key is ours. So is dragging with the mouse, which does the work of
> steps 1 and 2.

Press F11, EXIT. It saves your file and closes the window. To look at it again:

```
$ catf albums
```

To find something in any window, type it between slashes. Press F9, READ, and give the name
`albums`. Then:

```
Command: /police/
```

The cursor goes to it. F11 closes the window.

> **Why?** Programs, reports and lists of parts were all text. With one editor you learned
> one set of keys, and you could take text from any window and put it in any other.

*A longer path: [a directory that shows itself](#path-a-directory-that-shows-itself).*

Next: [Lesson 4](#lesson-4-windows-are-papers-on-a-desk), or [back to the list](#the-lessons).

## Lesson 4: Windows are papers on a desk

**You are used to** windows. Only the habits are different here.

**Here** your typing goes where the cursor is, even in a window that is half covered.

Press SHIFT/F1, the key called SHELL. You have a second shell, as good as the first.

1. F4 is GROW. Move the corner with the arrows, and press RETURN. SHIFT/F4 is MOVE, and works
   the same way.
2. CTRL/P puts the window under the others, like a sheet at the bottom of a pile. For a window
   that is partly covered, it does the opposite. The key was called POP.
3. Press CTRL/TAB until the cursor is in the new shell again. It comes up by itself.

With a mouse, drag an edge to grow a window.

> **Extension.** To move a window you can also drag the bar at its top. That is ours.

**Put it away while it works.** In the new shell, type this. It waits for 15 seconds and then
says something:

```
$ /bin/sleep 15; args 'The tape is ready.'
```

Now press CTRL/I. The window becomes a small picture, an **icon**. An icon here isn't a program
waiting to be started. It is a window that you have put away, and its work goes on.

Watch the bottom line. After a while, **two small bells** appear. A window that you can't
see has something to say. Ask for it with `ap`, for "alarm, pop":

```
Command: ap
```

There it is. Press CTRL/Z at its `$` to say that you are done with that shell, and it goes.

> **Extension.** `/bin/sleep` is a Linux program. IdaiOS runs on Linux, and all of its programs
> work at the `$`. On an Apollo, the window of a shell that had ended stayed until you closed it.

> **Why?** The machine lets you know, and you decide when to look. Nothing jumps in front of
> what you are doing.

*A longer path: [make the keys yours](#path-make-the-keys-yours).*

Next: [Lesson 5](#lesson-5-say-which-files-you-mean), or [back to the list](#the-lessons).

## Lesson 5: Say which files you mean

**You are used to** picking files out of a folder by hand.

**Here** you describe them. The same few words do for three files or three thousand.

Make some copies of your list to play with. CPF is COPY_FILE:

```
$ cpf albums monday.tape
$ cpf albums friday.tape
$ cpf albums party.tape
```

`?*` means "anything". So these are all the names that end in `.tape`:

```
$ ld ?*.tape
```

If you know Linux or Windows, `*` alone is enough there. Here it takes both.

Now copy all three at once. The equal sign means "the name it had":

```
$ cpf ?*.tape =.old
$ ld
```

And delete those copies. DLF is DELETE_FILE:

```
$ dlf ?*.old
```

You described the files and didn't name them, so it asks about each. Type `y` for the first. Then type `g`,
for "go ahead", and it does the rest. Did you need one of them after all? Name it to RBAK, and it is back:

```
$ rbak party.tape.old
```

That works for 30 days *(extension)*. On an Apollo, what you deleted was gone. When you don't
remember the name, this shows a page of all that can come back *(extension)*:

```
Command: cv ~/user_data/deleted
```

F11 closes it.

To save your fingers, type the beginning of a name and press TAB:

```
$ catf mon
```

> **Extension.** TAB for names is ours. On an Apollo you typed the whole name, or took it from
> a listing with AGAIN.

> **Why?** One circuit board could be hundreds of files. A description is quicker than a
> hundred clicks, and it still works tomorrow when there are more.

*Longer paths: [small tools, joined together](#path-small-tools-joined-together), and
[turn an answer into commands](#path-turn-an-answer-into-commands).*

Next: [Lesson 6](#lesson-6-many-computers-one-system), or [back to the list](#the-lessons).

## Lesson 6: Many computers, one system

**You are used to** sending things: to the cloud, to your phone, in a mail to yourself.

**Here** you don't send anything. Each computer is a **node**, and all the nodes share one tree
of files. A file has the same name wherever you sit.

Two slashes are the top of the tree. Ask who is there:

```
$ ld //
```

Each name is a computer. Look into one. Put a name from your own list in place of
`node_7ffa`:

```
$ ld //node_7ffa/etc
```

If that was another computer, you have just used its disk. You didn't connect or copy
anything. You can press F10 and edit a file there, or give such a name to any command you know.

**If you have a second node,** you can work on it too. CRP is CREATE_PROCESS, and people
called it "creeping". Use the name of yours:

```
$ crp -on node_32d8
$ date
```

The window is the same, but now that computer answers. Your own files came with you: `ld ~`
shows the same ones on both. CTRL/Z at the `$` brings you back.

**If one of them travels,** it has its own copy of your files on the way. When you are back, `syhdir` and
the name of the other node make the two the same again *(extension)*. `help syhdir` tells how.

**If you have only one,** this is what the next one is for. `help network` tells how to add it.

> **Extension.** An Apollo network was a ring of cable. Ours is your Wi-Fi or Ethernet, and how
> the nodes find and trust each other over it is our own work.

> **Why?** Before this, people shared one big computer. With a computer each, they lost that,
> and carried tapes and disks around. Apollo wanted both: a computer for each person, and one
> system for all of them.

### You are done

To put the tutorial away, press CTRL/Z in the shell at the left and F11 here. Then click the small picture in the corner, and
you are back where you started.

> **Extension.** Clicking an icon is ours. With the keys it is SHIFT/CTRL/TAB and then
> RETURN, which is ours too.

To leave IdaiOS altogether, type `lo` after `Command:`, for "log off".

From here, `help` and the name of anything tells you more. *Getting Started With IdaiOS* is the
whole story: click the mountain at the lower left, and then `Documentation`. `help extensions` lists all
that we added to Aegis, from web pages to a language model that answers questions.

> **Extension.** The mountain and its menu are ours.

[Back to the list](#the-lessons)

## Path: Small tools, joined together

*You need the file `albums` from Lesson 3.*

Here there are no big programs that do everything. There are small ones that each do one
thing, and you join them.

FPAT, FIND_PATTERN, finds lines. SRF, SORT_FILE, sorts them:

```
$ fpat albums -p 1984
$ srf albums
```

The bar is a **pipe**. What comes out of the first goes into the second:

```
$ fpat albums -p 1984 | srf
```

Nobody wrote a program to sort the albums of one year. You made it, from two that have never
heard of albums.

CHPAT, CHANGE_PATTERN, changes lines. Each pair of braces remembers a part of the line, and
`@1`, `@2` and `@3` bring the parts back in any order:

```
$ chpat albums -p '{?*}: {?*}, {?*}' '@3  @2 (@1)'
```

The year is first now. Bring that line back with AGAIN, put `| srf` behind it, and the list is in order of the
years.

Your file hasn't changed. To keep an answer, send it to a file:

```
$ srf albums >sorted
$ catf sorted
```

`help patterns` says what else you can look for.

[Back to the list](#the-lessons)

## Path: Turn an answer into commands

*You need the three tapes from Lesson 5.*

Everything on the screen is text, and commands are text too. So an answer can become the next
commands. Say that you want the tapes to end in `.mix`.

1. List them, one to a line:

   ```
   $ ld -c ?*.tape
   ```

2. Press CTRL/G. The names come down to where you type. They are on hold, so nothing runs yet.

3. Mark them all, and turn each name into a command. CHN is CHANGE_NAME, and `&` stands for the
   name that was there:

   ```
   Command: 1 dr; $
   Command: s/{?*}.tape/chn & @1.mix/
   ```

4. **Read what you have.** Three commands are waiting. To leave one out, put the cursor on it and press F6.

5. Press F12, the key called HOLD, to let them run. Then look with `ld`.

> **Extension.** CTRL/G is ours. Somebody who worked at Apollo remembers that most people there had made
> themselves such a key.

### Keep the commands

Commands in a file are a **script**. Press F10, and make a file called `year` with these two
lines in it. F11 saves it:

```
# year: the albums of one year, sorted
fpat albums -p ", ^1" | srf
```

`^1` is the first word that you give it:

```
$ year 1984
$ year 1982
```

You have made a command, and it works like those that came with the system. Here is another:

```
$ catf /SYS/COM/tutorial
```

That is the command that you started the tutorial with. It is a script too. Its last line runs a file of DM
commands, `/SYS/DM/TUTORIAL`, and you can read that as well. `help scripts` has the rest.

### Put one in the menu

The mountain at the lower left has a menu of your links. A link to a script in `~/com` runs it from
there. Make those two directories, unless you have them:

```
$ crd ~/com
$ crd ~/user_data/links
```

Press F10 and make the file `~/com/help_me` with this one line:

```
xdmc cv /SYS/HELP/DM_KEYS.HLP
```

Then make a link to it, and click the mountain:

```
$ crl ~/user_data/links/Keys ~/com/help_me
```

The name has a triangle in front, because it does something. A click on it opens the page that lists
what all the keys do. To take it away again, type `dll ~/user_data/links/Keys`.

> **Extension.** The menu is ours, and so are links that do something. Apollo had links, but only to
> files and directories.

[Back to the list](#the-lessons)

## Path: Make the keys yours

Every key is a line of DM commands. Ask what READ does:

```
Command: kd read
```

The answer is at the lower right: the command CV, and a question for the name.

CTRL/F1 does nothing yet. Have it list your directory:

```
Command: kd F1 es 'ld -a'; en ke
```

KD defines the key, ES types a text, EN is RETURN, and KE ends the definition. Go to the shell
and press CTRL/F1. The DM keeps the key for next time. To take it away again:

```
Command: kd F1 ke
```

> **Extension.** An Apollo had keys F1 to F8 that were free for you. Here those are CTRL/F1 to
> CTRL/F8, because F1 to F12 do the work of the named keys.

`help dm_commands` lists everything that a key can do.

[Back to the list](#the-lessons)

## Path: A directory that shows itself

> **Extension.** This whole path is ours. Aegis had types for files, with a program for each, but
> no directories or files that make a page of themselves.

Make a directory, say with OBTY that it is of the type `notes`, and write two notes:

```
$ crd notes
$ obty notes notes
```

Press F10, name the file `notes/first`, type a line or two, and press F11. Do the same with
`notes/second`. Now look at the directory itself:

```
Command: cv notes
```

It shows itself as a page, with the newest note first. Click one, or put the cursor on it and
press RETURN, to read it.

There is no notes program, and nothing is hidden. The notes are plain files, and all that you
know about files works on them:

```
$ ld notes
```

What you have deleted is such a directory too, and `cv ~/user_data/deleted` shows it. So is a Git
repository: CV shows its changes, its branches and the graph of its commits. Click a changed
file or a commit there to see what changed in it. Under Next are Git's commands to commit, pull and
push: a click writes one at a prompt, and Return runs it. So does a click on the name of a branch, to
switch to it. A link to one has
its picture in the menu of the mountain: a page for notes, a wastebasket for what you deleted.

A single file can do the same. Press F10, name the file `sums.csv`, type these lines and press F11:

```
what,sum
tea,3.20
bread,2.75
```

`cv sums.csv` shows a table, and `ce sums.csv` the three lines. The name told its type.
If a file is called something else, say what it is: `obty sums.txt table`.

`help types` tells how to make a type of your own, for photos or recipes or a design.

[Back to the list](#the-lessons)
