# Using Files {.chapter}

This chapter shows how to read, create and change files, and how to copy, rename and delete them. You need only a few keys to start, and they work the same on every kind of text on the screen.

## Reading a File

Press k{READ} (F9). The DM asks for a name at the bottom of the screen: i{reading files} i{READ key}

```
Read file: «report.txt»
```

The file opens in a window of its own, as in f{read}. The legend shows the file's name, the number of the line at the top of the window, and an `R`. That stands for **read-only**: you can look, search and copy, but you can't change anything by accident.

!fig(read | Reading a File | f_read.png | 5.0in)

Move through it with the arrow keys, PGUP and PGDN. CTRL/B goes to the end, and CTRL/T back to the top.

There are two quicker ways to open a file.

* If its name is on the screen, in a listing for instance, point to it with the mouse and press the **right button**. Or put the cursor on the name and press SHIFT/F9. i{mouse!reading a file with}
* Press k{CMD} (F1), and type CV and the name. i{CV command}

    ```
    Command: «cv report.txt»
    ```

To close the window, press k{EXIT} (F11). i{EXIT key}

### Looking at Pictures and PDF Files

Open a picture or a PDF file in the same way, with k{READ}, the right mouse button or CV. It is shown as a picture, as in f{pdf}. x{} i{pictures!looking at} i{PDF files!reading}

!fig(pdf | A PDF File in a Window | f_pdf.png | 5.0in)

PGDN and PGUP go through the pages, and the legend shows which one you are on. To go straight to a page, press k{CMD} (F1) and type its number. A search such as `/network/` works too.

To copy from a PDF, drag across the text with the left mouse button, and press k{COPY} (F2). It is marked by whole words. Turn the wheel while you hold the button, and the mark goes on to the next page. If nothing is marked, k{COPY} takes the text of the whole page. x{} i{PDF files!copying from} i{copying text!from a PDF file}

The DM commands ZOOM and TURN change how you see it. In the window, single keys do the same: i{ZOOM command} i{TURN command}

<div class="deflist" markdown="1">

| | |
|---|---|
| + and - | Larger and smaller |
| F | The whole page |
| W | As wide as the window |
| T | A quarter turn clockwise |

</div>

An SVG drawing opens in the same way, and stays sharp however far you zoom in. It is also a text file: k{EDIT} opens it as one, beside the drawing. After you save it, k{READ} shows the new drawing. x{} i{SVG drawings}

With the mouse, you can drag a picture about in its window. In a PDF, drag beside the text, or hold SHIFT. `help pictures` has the rest.

### Reading Markdown, AsciiDoc and HTML Files

Many files that come with programs, `README.md` for instance, are written in Markdown or AsciiDoc: text with small marks for headings, lists and tables. Open one with k{READ} or CV, and you see it as it is meant to be read, as in f{formatted}. x{} i{Markdown files} i{AsciiDoc files} i{README files}

!fig(formatted | A Markdown File, Formatted and as Text | f_formatted.png | 5.0in)

You can scroll, search and copy in it as in any other pad. A link has a line under it. Click on it, or put the cursor on it and press RETURN, to go where it leads: to another place, to another file, or to a web page. x{} i{links, following}

To see the text with its marks, use k{EDIT}, the right mouse button or SHIFT/F9. The two forms can be open side by side, and k{SAVE} brings the formatted one up to date. A page of the web that is a file here, `page.html` for instance, opens the same way. x{} i{HTML files}

Most drawings in such files are made for a white page. Here they take on the color of the pad, so that they don't stand out as white boxes. x{} i{pictures!in a document} Photos stay as they are. To see a drawing in its true colors, put the cursor on it and press RETURN: it opens in a window of its own. Or type `paper` on the DM line, and all documents and web pages are on white paper. `paper` again brings the color of the pad back. x{} i{PAPER command} i{white paper} `help markdown` has the rest.

### Reading Web Pages

k{READ} and CV take a web address as well as a file name. The page opens in a pad, as in f{web}, and you scroll, search and copy in it as in any other. x{} i{web pages} i{addresses on the web}

```
Command: «cv https://en.wikipedia.org/wiki/Apollo_Computer»
```

!fig(web | A Page From the Web, and One in a Directory | f_web.png | 5.0in)

Click on a link, or put the cursor on it and press RETURN. The page it leads to opens in the same window, or in a new one if the link asks for that. BACKSPACE goes back to the page before, at the place where you were, and SHIFT/BACKSPACE goes forward again, until you open another link. k{EXIT} closes the window. To keep both pages in view, point at the link and press the right mouse button: the page then opens in a window of its own. The right mouse button also opens an address that stands in a file or in a message. x{} i{links, following}

The page has its own colors, columns and boxes, as far as a pad can show them. The letters are the pad's, in one size, and where the window is too narrow, columns go below each other. Make the window wider, and they are side by side again. i{style sheets} i{CSS}

What the page is about comes first, and its menus are at the end. CV doesn't run the programs that a page may have in it. If a page comes up empty, use BROWSE instead: x{} i{BROWSE command} i{JavaScript}

```
Command: «browse hackaday.com»
```

Chrome, Chromium or Edge then runs the page out of sight, and what comes of it opens in the same kind of window. If the node has none of them, run the installer again with the option `--chromium`. See Appendix A. A site that you work in, such as a map or your mail, still needs a real browser. `help web` and `help browse` have the rest.

### Reading Pages That Are Files

A directory that has a file `index.html`, `index.md` or `index.adoc` in it opens as that page with CV and k{READ}. If there are several, you see the first in this order. OPD shows its files, and so does the right mouse button on its name. x{} i{index.html file} i{index.md file} i{directories!shown as a page}

```
Command: «cv ~/site»
$ «opd ~/site»
```

### Directories That Show What Is in Them {.ext}

A directory can also be of a **type**, and then CV and k{READ} show a page that is made from its files. IdaiOS comes with three such types. One is for notes, one for Git repositories, as the next section tells, and one for what you have deleted, as "Getting Back What You Deleted" in this chapter tells. Make the directory, and give it the type with OBTY: x{} i{directory types} i{types!of directories} i{notes!a directory of} i{OBTY command}

```
$ «crd ~/notes»
$ «obty ~/notes notes»
Command: «cv ~/notes»
```

The page lists the notes, the newest first, each by its first line, and a click opens one. The page follows by itself when you save a note, or when a command has ended. The notes are files like any others. OPD shows them, and names the type of each directory under Type, with a small picture in front. A type can also have words for some of the files, and then they are under Mark. OBTY has written the word `notes` in a file `index.type` there, and you can write it yourself to make a directory of notes out of one that you have. i{index.type file} Chapter 8 tells how to make a type of your own.

### Files That Show What Is in Them {.ext}

A file can be of a type too. Its name tells which. One that ends in `.csv`, as spreadsheets and banks write them, is a **table**, and CV and k{READ} show its rows and columns: x{} i{types!of files} i{tables, files with} i{CSV files}

```
Command: «cv accounts.csv»
```

To see or change its text, use k{EDIT}. The file stays as it is.

If the name doesn't tell, or tells it wrong, OBTY sets the type. With only a name it says which type a file is of. i{OBTY command}

```
$ «obty accounts.txt table»
$ «obty accounts.txt»
"accounts.txt" object type is table.
```

The type `uasc` shows the text, `markdown` shows a file formatted, whatever its name is, and `nil` takes away what you have set. IdaiOS keeps it as a line in the file `index.type` of the directory. CPF, MVF and CHN take the type along, and RBAK brings it back with the file. Linux's own `cp` and `mv` don't. LD with -ST lists the types, and OPD shows them under Type. i{index.type file} `help obty` has the rest.

### Git Repositories {.ext}

A directory that Git keeps the versions of is known by the `.git` in it, and you have nothing to set up. CV shows what has changed since the last commit, every branch with yours first, and the graph of commits, with the names of the branches where they stand and yours in bold. A click on a changed file shows its differences, the lines that are gone in red and the new ones in green. A click on the number of a commit shows its message and what it changed: x{} i{Git repositories} i{directories!Git repositories}

```
Command: «cv ~/counter»
$ «opd ~/counter»
```

In the tree of OPD, the files have `changed`, `new` or `conflict` beside them, under Mark. If you would rather see only files, `dlty git` turns this off, and `inty git` turns it on again. `help git` has the rest. i{marks!in a tree}

Under Next, the page has Git's own commands for what you can do now: to commit, to ask the server what is new, to pull and to push. A click writes the command at the prompt of a shell in the repository, and nothing happens before you press k{RETURN}. For a commit, the cursor is between the quotes, where you write what you did: x{} i{Git repositories!commit, pull and push} i{commit, to Git}

```
OPD> «git commit -a -m "Count down too"»
OPD> «git push origin carry»
```

The first time, Git wants to know who you are, and Next has the commands for your name and address instead. Others see the address in the commits that you push.

A click on the name of a branch writes the command that switches to it. Below the list are the ones for a new branch, and for another name for the branch you are on: x{} i{Git repositories!branches} i{branches, in Git}

```
OPD> «git switch main»
OPD> «git switch -c "overflow"»
OPD> «git branch -m "overflow-flag"»
```

When the command has ended, the page and the marks follow by themselves.

When `main` has commits that your branch doesn't have, and you have committed your changes, Next has the rebase that puts your commits on top of them: x{} i{Git repositories!rebase} i{rebase, in Git} i{conflicts, in Git}

```
OPD> «git rebase origin/main»
```

If both have changed the same lines, Git stops, and the page names the files to sort out. Open each with a click and press k{EDIT}. Leave in it what is right, without the lines that begin with `<<<<<<<`, `=======` and `>>>>>>>`, and press k{SAVE}. When you have done the last one, the command that goes on with the rebase is under Next. The one that gives it up, `git rebase --abort`, is there all the time.

Afterwards, the page has the push that puts your commits in the place of your old ones on the server, and that refuses if somebody else has pushed in the meantime. It never has it for `main`.

A branch that is on top of `main` can be merged without a conflict. Switch to `main`, and Next has the merge, and then the push: x{} i{Git repositories!merge} i{merge, in Git}

```
OPD> «git merge --ff-only carry»
OPD> «git push origin main»
```

### Addresses of Files {.ext}

A browser has an address for a file too, which begins with `file:`. You can type it wherever a file name goes. With three slashes the file is on the node you are on. After two comes the name of a node: x{} i{file: addresses} i{addresses of files}

```
Command: «cv file:///home/grant/site/index.html»
Command: «cv file://node_7ffa/user/grant/site/index.html»
```

A page from the web can't lead you to a file here. Only your own files and what you type can.

## Editing a File

Press k{EDIT} (F10) and type the name of the file you want to change, or a new name to create a file. i{editing files} i{EDIT key} i{creating a file}

```
Edit file: «todo.txt»
```

An edit window opens. The `I` in its legend means that what you type is inserted where the cursor is. Type, and the text is in the file's pad. There is nothing to turn on first.

You can also press k{CMD} and type CE and the name. In a shell, `xdmc ce` and the name do the same. i{CE command}

### Saving Your Work

What you type is in the pad, not yet in the file. You decide when it goes there. i{saving a file}

<div class="deflist" markdown="1">

| | |
|---|---|
| k{SAVE} SHIFT/F10 | Writes the file, and leaves the window open so that you can go on. i{SAVE key} |
| k{EXIT} F11 | Writes the file and closes the window. |
| k{ABORT} SHIFT/F11 | Closes the window and leaves the file as it was. If you changed something, the DM asks first. i{ABORT key} |

</div>

The first time you save, the file as it was before is kept beside it, with `.bak` after its name. If you regret everything you did today, yesterday's file is still there. i{.bak files}

Each time you save, IdaiOS also keeps a version, and you can name the older ones: x{} i{versions of a file} i{older versions}

```
$ «catf todo.txt/-1»
$ «cmf todo.txt/yesterday todo.txt»
$ «ld todo.txt/»
$ «cpf todo.txt/-1 todo.txt -r»
```

The first shows the version before this one. The second shows what has changed since yesterday. The third lists the versions, and the last puts an older one back. A date such as `/2026-12-30` and `/original` work as well, and so does CV on the DM line. In a Git repository, the commits are the versions. i{Git!versions of a file}

An older version can only be read, and CV shows it by the type that the file has. Every version stays for 30 days, and after that the last one of each day. Programs that aren't part of IdaiOS don't tell it when they save. `help versions` has the rest.

The DM also looks before it writes. If somebody has changed the same file since you opened it, from this node or another, it tells you and asks what to do.

### Deleting Text

Use k{BACKSPACE}, k{CHAR DEL} (F7) and k{LINE DEL} (F6), as you did on the command line. CTRL/W deletes to the end of a word. x{}

### Taking Back a Change

Press k{UNDO} (SHIFT/F3). Each time you press it, one more change is taken back, all the way to how the pad was when you opened it. i{UNDO key}

If you went back too far, press k{REDO} (SHIFT/F7). x{} Each time you press it, one change that k{UNDO} took back is made again. Once you change something else, there is nothing left to redo. i{REDO key}

## Moving and Copying Text

To work with a piece of text, you first **mark** it. The marked text is called a **range**. i{marking text} i{range} i{MARK key}

1. Put the cursor on the first character and press k{MARK} (F5).
2. Move the cursor to just *after* the last character. The range is shown in reverse as you go, as in f{mark}. The character under the cursor, in a hollow box, is not part of it.
3. Press k{CUT} (SHIFT/F2) to take the text away, or k{COPY} (F2) to leave it and take a copy. i{CUT key} i{COPY key}
4. Move to the place where the text should go, and press k{PASTE} (F3). You can paste it as often as you like. i{PASTE key}

!fig(mark | A Marked Range | f_mark.png | 5.0in)

If you change your mind after k{MARK}, press CTRL/X to forget the mark.

With a mouse, you can drag across the text to mark it. x{}

All of this works between windows. You can copy a line out of a shell's transcript and paste it into a file, or copy a command out of a help page and paste it at the `$` prompt. You can't cut from a transcript, because the record of what happened can't be changed.

If you press k{COPY} or k{CUT} when nothing is marked, you get the rest of the line, from the cursor to its end.

> **NOTE:** A mark stays where you put it until you use it. If one is left over when you open a new window, the DM takes it as a corner for that window. If a window opens in a surprising shape, that is why. CTRL/X clears the mark.

### Copying to and from Other Programs {.ext}

COPY and PASTE also work with programs outside IdaiOS: a browser that has borrowed the screen, and on a PC with Windows, every program there. x{} i{copying text!to and from other programs} i{clipboard}

1. In the other program, copy some text in the way you usually do, which is mostly CTRL/C.
2. Come back to IdaiOS, with CTRL/E from a borrowed screen or ALT/TAB from a Windows program.
3. Put the cursor where the text should go and press k{PASTE} (F3).

It works the other way too. Press k{COPY} here, and paste there with CTRL/V. k{PASTE} always gives you what was copied last, wherever that was. Only text is copied, with one exception: other programs can also paste the pictures that XI and CPSCR make (Chapter 6).

If you paste several lines at the `$` prompt that came from another program, they wait on hold. Look them over, and press k{HOLD} (F12) to run them. A web page can put more in what you copy than it shows you.

> **NOTE:** What you delete with k{LINE DEL} or CTRL/W goes in the paste buffer too, but only in IdaiOS. If k{PASTE} brings back a line that you deleted in place of the text you copied elsewhere, copy that text again.

### Copying a Rectangle

To copy a column out of a table, put the cursor at one corner and mark it with this command in place of k{MARK}: i{rectangle, copying}

```
Command: «dr; echo -r»
```

If you have a numeric keypad, CTRL/0 on it does the same.

Move to the opposite corner, and give the copy command with the option for a rectangle:

```
Command: «xc -r»
```

Paste it with `xp -r`.

## Searching for Text

To find something in a pad, press k{CMD} and type it between slashes: i{searching!in a pad}

```
Command: «/Tom/»
```

The cursor moves forward to the next place where it occurs. Backslashes search the other way, toward the top:

```
Command: «\Tom\»
```

CTRL/R repeats the last search, and CTRL/U repeats it backward. Searches ignore the difference between capitals and small letters, unless you say `sc -on`. i{CTRL/R}

To go to a line whose number you know, type the number. A dollar sign is the last line.

```
Command: «120»
```

## Changing Every Occurrence

To change one word to another throughout a file, mark all of it and give one command. i{substituting text} i{S command (DM)}

1. Mark from the first line to the end of the last one:

    ```
    Command: «1 dr; echo; $; tr»
    ```

    This is four commands, with semicolons between them: go to line 1 and mark it, show the range, go to the last line, and go to the end of that line. You can also do it with the keys.

2. Give the substitution:

    ```
    Command: «s/Tom/Thomas/»
    2 substitutions.
    ```

If nothing is marked, the change is made only from the cursor to the end of its line. S makes a difference between capitals and small letters. If the result isn't what you wanted, press k{UNDO}.

The text you search for can be a **pattern**, which describes text rather than spelling it out. Chapter 5 explains patterns.

## Looking After Files

The commands in t{filecmds} are for the shell. The short names come from the long ones: CPF is COPY_FILE.

!table(filecmds | Commands for Files and Directories)

| Command | What it does | For example |
|---|---|---|
| LD | Lists a directory | `ld projects -a` |
| CATF | Shows a file in the transcript | `catf todo.txt` |
| CPF | Copies a file | `cpf todo.txt todo.save` |
| CHN | Changes a file's name | `chn draft final` |
| MVF | Moves a file to another directory | `mvf final projects/=` |
| DLF | Deletes files | `dlf todo.save` |
| CRD | Creates a directory | `crd letters` |
| CPT | Copies a directory and all that is in it | `cpt projects projects.save` |
| DLT | Deletes a directory and all that is in it | `dlt projects.save` |
| CRL | Creates a link | `crl proj ~/projects` |
| DLL | Deletes a link | `dll proj` |
| CMF | Shows how two files differ | `cmf todo.txt todo.txt.bak` |
| ACL | Shows who may use a file | `acl todo.txt` |

i{CPF command} i{CHN command} i{MVF command} i{DLF command} i{CRD command} i{CPT command} i{DLT command} i{CATF command} i{CMF command} i{copying files} i{deleting files} i{renaming files}

These commands are careful. CPF and MVF won't write over a file that exists unless you add -R. When you delete with a wildcard, DLF asks about each file. Answer `y` for yes, `n` for no, `q` to quit, or `g` to go on with all the rest without asking. If you are sure, -NQ stops the questions, and -L lists what is done:

```
$ «dlf ?*.old -nq -l»
"a.txt.old" deleted.
"b.txt.old" deleted.
"c.txt.old" deleted.
```

### Getting Back What You Deleted {.ext}

RBAK and the same name bring back what you deleted: x{} i{RBAK command} i{deleted files, getting back} i{files!getting back}

```
$ «dlf todo.txt»
$ «rbak todo.txt»
```

It does the same for a file that you replaced, when you said -R to CPF, CPT or MVF. Since there is a file of that name, add `-r`. The one that is there now is kept in its turn, so the same command again puts that back. For a directory that you copied over with CPT, `rbak` with `-r` puts back the files that were replaced, and leaves the others alone.

`rbak -index` lists what can come back, and `rbak -index todo.txt` each version of one file. What you deleted waits in `~/user_data/deleted`, in a directory for each day, and you can look there as in any other. After 30 days it goes by itself, or sooner if the disk is nearly full.

The same list is a page, and its icon is a wastebasket: x{} i{wastebasket}

```
Command: «cv ~/user_data/deleted»
```

It isn't on the screen until you ask for it. To have it at hand, put a link to it in your menu of links, where it has the wastebasket in front:

```
$ «crl ~/user_data/links/deleted ~/user_data/deleted»
```

To delete something for good, a password for instance, add `-nkeep`. i{NKEEP option}

> **CAUTION:** Only what IdaiOS's own commands delete or replace is kept. What a Linux program deletes, `rm` for instance, is gone unless you have a backup. Chapter 6 tells you about backups.

### Seeing a Directory as a Tree {.ext}

OPD shows the working directory at the top of the shell's window, as in f{directory}. Under it is the same shell, with its transcript and all its commands. Its prompt is `OPD>` instead of `$`, so you can tell that a directory is on top. x{} i{OPD command} i{directory!shown as a tree} i{tree of names}

```
$ «opd»
```

!fig(directory | A Directory at the Top of a Shell | f_directory.png | 4.9in)

k{READ}, CV and the right mouse button do the same with the name of a directory, in a new window. A filled box is an open directory, and a plain one is closed. A directory of some type has a small picture in place of the box. The name of the working directory is in bold.

You can type commands as before, or use the mouse. What you do with the mouse becomes a command too: i{mouse!in a directory}

<div class="deflist" markdown="1">

| | |
|---|---|
| Click a name | Selects it, with SEL. With SHIFT, it is added to the ones selected before. i{SEL command} |
| Click a box | Goes to the directory with WD, which opens it, or closes it with OPD and -OFF. With SHIFT it is OPD: the directory opens, and you stay where you are. |
| Click a selected name | Goes to the directory, or reads the file with XDMC CV. A link to a directory of some type shows its page. |
| Click with the right button | Reads the file, or opens the directory, in a new window. |
| Drag a name to a directory | Types an MVF command. To another node, it is a CPF or CPT. |

</div>

To change a file, click its name and press k{EDIT}.

A name that you drag is not moved at once. Look at the command, and press RETURN to do it, or k{LINE DEL} (F6) to forget it. If several names are selected, drag one of them and the others go with it.

Some commands take the selected names when you leave the names out. Select two files, type `dlf` and press RETURN: the names appear after it. Press RETURN again, and the files are deleted. The DELETE key does the typing for you: x{} it writes DLF, DLT or DLL with the selected names, and you press RETURN. While you type a wildcard, the names that it stands for are shown in reverse, so that you can see what it would take.

Everything you did is in the transcript, one command to a line. Copy the lines into a file without their `OPD>`, and you have a script that does it all again. Chapter 5 tells about scripts. i{scripts!from a transcript}

To see the transcript alone, press CTRL/E; k{RETURN} on an empty line brings the tree back. To take the tree away, type `quit`, and the prompt is `$` again. i{QUIT command} `help opd` has the rest.

### Zip and Tar Files {.ext}

Files that come from elsewhere are often packed in one, with a name such as `parts.zip` or `parts.tar.gz`. Such an archive opens like a directory, and you don't have to unpack it: i{zip files} i{tar files} i{archives}

```
$ «ld parts.zip»
$ «catf parts.zip/readme»
$ «cpf parts.zip/readme .»
$ «cpt parts.zip/lib lib»
```

CPF takes one file out of it, and CPT a directory. CV shows an archive as a tree, and in the tree of OPD it has a box like a directory. What you drag out of it is copied. x{}

An archive can only be read. To change what is in it, copy the files out, change them, and make a new one. COMPRESS makes an archive of a file or a directory, and UNCOMPRESS unpacks one. Both leave what you give them where it is: i{COMPRESS command} i{UNCOMPRESS command}

```
$ «compress notes»
$ «uncompress parts.zip»
```

The first makes `notes.zip`. A second name can ask for another kind, as in `compress notes notes.tar.gz`. `help archives` has the rest.

### Who May Use a File

ACL shows the rights to a file, for its owner, its owner's group and everybody else: i{rights to files} i{ACL command}

```
$ «acl todo.txt»
Acl for "/user/grant/todo.txt":
  grant.%.%               prw-
  %.grant.%                r--
  %.%.%                    r--
```

The percent sign means "anybody". The letters are `p` for the owner, `r` to read, `w` to write and `x` to run it. EDACL changes them. To keep a file to yourself: i{EDACL command}

```
$ «edacl -c %.%.% -none todo.txt»
$ «edacl -c %.grant.% -none todo.txt»
```

Aegis kept a list of rights as long as you liked for each file. These are Linux permissions, with just the three entries. x{}

## Using Another Disk

A USB stick, a memory card or a second disk is a **volume**. MTVOL mounts it, which means that its files are there under a name that you choose: i{MTVOL command} i{USB sticks} i{memory cards} i{disk!mounting}

```
$ «mtvol f /floppy»
$ «ld /floppy»
```

The letter says what kind of disk it is: F for a USB stick or a card in a reader, S for a disk on a USB cable, and W for one inside the node. A number behind it is for the second and later ones, so `f1` is the second stick. Type `mtvol` alone to see which volumes there are. x{}

Before you take the disk out, dismount it. Otherwise the last things you wrote may not be on it. i{DMTVOL command} i{disk!dismounting}

```
$ «dmtvol f»
```

IdaiOS remembers the name. Next time `mtvol f` is enough, and it tells you where the volume is. To take the name away as well, type `dmtvol f /floppy`.

On a PC, the C: drive of Windows is `/windows` from the start. x{}

!ext

* What the letters of MTVOL and DMTVOL stand for, the list that MTVOL alone shows, and `/windows`. In Aegis, W was a Winchester disk, S a storage module and F a floppy disk.

* Pictures, SVG drawings and PDF files in windows, with ZOOM and TURN, and copying text from them. The DM showed only text.
* Markdown, AsciiDoc and HTML files shown formatted, following their links with a click or RETURN, and drawings in them that take on the color of the pad, and PAPER for white paper.
* Web pages in windows with their style sheets, a directory's index page shown for it, addresses with `file:`, links that lead to them, BROWSE, and BACK and FORWARD, the commands behind BACKSPACE and SHIFT/BACKSPACE there. The web came after Aegis.
* Directory types: OBTY for directories, `index.type`, the types `notes`, `git` and `deleted`, their pictures in the menu of links, pages that a script makes from the files in a directory, and words that another puts beside their names in OPD. Aegis's types were for files, and each had a program, not a script or an icon.
* Types of files with a page: the type `table`, types that a file's name tells, and `index.type` for those that OBTY sets. OBTY is Aegis's, and there the type was part of the file and said which program could read it.
* SHIFT/F9 taking the whole name when the cursor is in the middle of it. In Aegis, SHIFT/k{READ} took the name from the cursor on.
* k{REDO}, and the REDO command behind it. Aegis had only k{UNDO}.
* Keeping what DLF, DLT and DLL delete and what CPF, CPT and MVF replace, bringing it back with RBAK, and -NKEEP. In Aegis, what you deleted was gone, and RBAK read only tapes.
* OPD with its prompt `OPD>` and QUIT there, SEL, CTRL/E, the tree of names, and the mouse in it. In Aegis you looked after files with the shell's commands alone. A list like this, and clicks that became commands in a transcript, were in Mentor Graphics' programs on the Apollo.
* Versions of a file that SAVE keeps, or that are the commits of a Git repository, and names for them such as `todo.txt/-1`. Aegis by itself kept none. DSEE, which Apollo sold apart, did, and it had longer names for them too.
* Zip and tar files that open like directories, COMPRESS and UNCOMPRESS. Aegis had no archives of these kinds: its ARCF kept text files together, in a format of its own. The two names are from the Unix environment of Domain/OS, where `compress` packed one file and replaced it.
* Copying and pasting between pads and other programs. On the Apollo, every program was in the DM's own windows.
* CTRL/W to delete a word, and dragging the mouse to mark text.
* Rights that come from Linux permissions.
