# How the System Organizes Information {.chapter}

The system keeps information in **files**. A file can hold a letter, a program, a picture or anything else. Files are kept in **directories**, and a directory can hold other directories as well as files. All of them together make up one tree, called the **naming tree**. i{files} i{directories} i{naming tree}

What makes this tree unusual is its size. It doesn't stop at the edge of your node. It covers every node on the network. f{tree} shows part of one.

!fig(tree | The Naming Tree | tree.svg | 6.0in)

## Where Am I?

At any moment a shell is working in one directory, its **working directory**. The command WD tells you which: i{working directory} i{WD command}

```
$ «wd»
/user/grant
```

This is a **pathname**. It gives the way to the directory from the top of your node, with a slash between one name and the next. i{pathnames}

### The Network Root Directory (//)

Above your node is the top of the whole tree, the **network root directory**. Its name is two slashes, `//`. It holds the names of all the nodes. To see them, list it: i{// (network root directory)} i{network root directory}

```
$ «ld //»
Directory "//":

node_7ffa                   (this node)
node_4e0
node_32d8
docker_ae35  web (busybox)  on node_32d8

4 entries.
```

The last entry is a Docker container, a small Linux system that runs inside a node. IdaiOS treats it as a node too. x{} Chapter 6 tells you more.

### Node Entry Directories

Every node has a number in base 16, its **node ID**. The ID of the node in our examples is 7FFA, so its name is `//node_7ffa`. That is also the name of its **entry directory**, the top directory on that node's own disk. i{node ID} i{entry directory}

A single slash means the entry directory of the node you are on. On node 7FFA these two commands do the same thing:

```
$ «ld /etc»
$ «ld //node_7ffa/etc»
```

The second one, though, does the same thing from *every* node. If you write a name down for somebody at another node, write it with the two slashes. For your own work one slash is enough, and that is how the system shows you names, too. You see two slashes only for a file that is on some other node.

### Your Home Directory

When you log in, your working directory is your **home directory**. It is `/user/` and your name. i{home directory} i{/user directory}

Your home directory is the same place on every node. Whichever node you sit down at, `/user/grant` has the same files in it. You needn't know which node they are really on. Chapter 6 explains how that works, and how to move your home to another node.

## Using Pathnames

The way a pathname begins tells the system where to start looking, as t{symbols} shows. i{pathnames!symbols that begin them}

!table(symbols | How Pathnames Begin)

| If it begins with | The search begins at | For example |
|---|---|---|
| `//` | the network root directory | `//node_32d8/etc/hosts` |
| `/` | this node's entry directory | `/etc/hosts` |
| `~` | your naming directory, usually your home | `~/projects` |
| `\` | the directory above the working directory | `\letters` |
| `/SYS` x{} | the folder IdaiOS is installed in | `/SYS/HELP` |
| anything else | your working directory | `projects/a.txt` |

f{path} follows one name through the tree.

!fig(path | How the System Reads a Pathname | path.svg | 5.6in)

To go to another directory, give WD its pathname: i{WD command}

```
$ «wd projects»
$ «wd»
/user/grant/projects
```

The backslash is the way back up. One takes you to the directory above, two to the one above that. i{\ (parent directory)}

```
$ «wd \»
$ «wd»
/user/grant
```

Each shell has its own working directory. You can have one shell working in `projects` and another on a different node, side by side.

### The Naming Directory

The tilde stands for your **naming directory**. It starts out as your home directory, so `~/todo.txt` is a file in your home, wherever you are working. The command ND shows it, and ND with a pathname changes it for that shell. i{naming directory} i{~ (naming directory)} i{ND command}

If a user name follows the tilde, it means that person's home: `~grant/projects`. x{} In Aegis, `~com` was a directory called `com` in your naming directory. Write `~/com` for that.

### Capitals and Small Letters

Command names and help topics ignore the difference between capitals and small letters. **File names don't.** `Report` and `report` are two files, because that is how Linux keeps them. If you prefer the way early versions of Aegis worked, the command `casemode -ignore` x{} makes the shell ignore case when it matches wildcards and looks for your commands. i{case of file names} i{CASEMODE command}

## Naming Many Files at Once

A **wildcard** stands for any name that fits. Use one wherever a command takes a pathname. i{wildcards}

!table(wild | Wildcards)

| Symbol | What it stands for |
|---|---|
| `?` | Any one character |
| `?*` | Any number of characters, even none |
| `%` | Any characters up to a period |
| `[abc]` `[a-z]` | One of these characters |
| `[~abc]` | One character that is none of these |
| `...` | This directory and all the ones below it |

If you know Linux or Windows, be careful with the asterisk. In Aegis it means "any number of the character before it", so to say "anything" you write `?*`. i{?* (any characters)}

```
$ «ld ?*.txt»
report.txt  todo.txt

2 entries listed.
$ «ld .../?*.txt»
projects/a.txt  projects/b.txt  projects/c.txt  report.txt      todo.txt

5 entries listed.
```

You can also list names in parentheses. `(a b c).txt` means `a.txt`, `b.txt` and `c.txt`.

### Names Made From Other Names

When you copy or rename many files, you want each new name to come from the old one. In the second name, an equal sign stands for the first. i{derived names} i{= (derived name)}

```
$ «cpf ?*.txt =.old»
```

This copies `a.txt` to `a.txt.old`, and each of the others the same way.

For anything more, put braces around the parts of the first name that you want to keep. In the second name, `@1` is what the first pair matched, `@2` the second, and so on.

```
$ «chn {?*}.new @1.txt»
```

This renames every file that ends in `.new` so that it ends in `.txt`. Chapter 5 shows that the same notation works on the text inside files.

## Using Links

A **link** is a name that stands for another name. If you often use a directory that is a long way off, make a link to it in a place that is near: i{links} i{CRL command}

```
$ «crl proj /user/grant/projects»
```

From now on `proj` means that directory. The files stay where they are, and only the name is new. LD -LT shows where a link leads. To remove a link, use DLL. It removes the link and leaves alone what it led to. i{DLL command}

```
$ «dll proj»
```

A link can also stand for a web address. CV and k{READ} then show the page, and a directory of such links keeps the pages that you want to find again: x{} i{web pages, links to}

```
$ «crl apollo https://en.wikipedia.org/wiki/Apollo_Computer»
Command: «cv apollo»
```

### Keeping the Links You Use Most {.ext}

Press CTRL/D, and a window shows the directory `~/user_data/links`. Open a name in it with two quick clicks, or with the arrow keys and RETURN. CTRL/D again puts the window away. i{LINKS command} i{shortcuts} i{bookmarks} i{CTRL/D}

The same links are in a menu. Click the symbol of IdaiOS, a mountain, at the left end of the bottom line, and the menu in f{links} rises from it. Click a name to open it. A name with an arrow is a directory, and has a menu of its own beside it. ESC, or another click on the symbol, puts the menu away. `Documentation` has the tutorial, this manual, the keys, what is new, and the help pages. i{LINKS command!menu} i{menu of links} i{symbol of IdaiOS}

!fig(links | The Menu of Links | f_links.png | 3.4in)

To add the page, the file or the directory that you are looking at, press k{CMD} and type LINK. The DM line suggests a name, a page's title for instance. Change it if you like, and press RETURN. i{LINK command}

For a web address that you aren't looking at, use CRL: `crl ~/user_data/links/boeing https://www.boeing.com`.

Most links show something, and an *action link* does something. x{} A link to a script in `~/com` runs it, and a link to windows that WSAVE kept in a file opens them (see Chapter 8). They have a triangle in front. The tutorial is one. Only links do this: the script or the file itself is shown, like any other. To run the script `~/com/morning` from the menu: i{action links} i{links!that do something}

```
$ «crl ~/user_data/links/Morning ~/com/morning»
```

A link to a directory that shows itself as a page, such as your notes, has the picture of its type in front. For what you have deleted that is a wastebasket, as Chapter 3 tells. i{wastebasket}

The links are made with CRL and deleted with DLL like all others, and you can sort them into directories. `help links` has the rest.

## Finding What IdaiOS Keeps

t{places} lists some places worth knowing. The directory `user_data` is made the first time something needs it. i{user_data directory} i{/SYS directory}

!table(places | Some Useful Places)

| Pathname | What is there |
|---|---|
| `/user/`*name* | A person's home, the same from every node |
| `/SYS/HELP` | The help pages |
| `/SYS/LINKS` | What the menu of links has from the start |
| `/SYS/DM/STD_KEYS` | The standard definitions of the keys |
| `~/user_data` | How your environment is set up: links, keys, startup files, settings |
| `~/user_data/links` x{} | The links in your menu |
| `~/com` | Your own commands |
| `/tmp` | Files that needn't be kept |

!ext

* Docker containers listed in the network root directory.
* `/SYS` as the name of IdaiOS's own folder.
* `~`*name* as somebody's home directory.
* Links that lead to web addresses, and LINKS and LINK with the directory `~/user_data/links`, its menu, and action links.
* CASEMODE, which chooses whether wildcards ignore case.

The directory `/user`, with a home for each person, is not in the 1987 manuals. It is a custom that an Apollo user remembers. In the manuals a home could be any directory on any node.
