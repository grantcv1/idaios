# Using the Network {.chapter}

One node is a computer. Several of them on a network are something better: one system, with one tree of names, that you can use from any screen. This chapter shows how to add nodes, use their files, work on them, and look after them. i{network}

## How the Network Works

Think of the nodes as rooms in one building and not as separate houses. You don't "transfer" a file from one to another, or "connect to a server". You name the file, and the system gets it.

f{network} shows three nodes. 7FFA has a screen and a keyboard, and you are sitting at it. 32D8 and 4E0 needn't have a screen at all. All three run IdaiOS, and all are on the same local network, by cable or Wi-Fi.

!fig(network | Three Nodes on a Network | network.svg | 6.0in)

* Every node has a **node ID** and a name made from it, such as `//node_32d8`. i{node ID}
* Every node has a **catalog** of the nodes it knows. When you add a node to the catalog of one, all the others are told. x{} i{catalog of nodes}
* The nodes in a catalog trust each other. Once you have logged in to one of them, you needn't give a password to use the rest.
* No node is in charge. If one is switched off, the others go on working, and only the files on that node are missing.

You don't need to know more than this to use the network. If you are curious, the last section of the chapter tells you what is underneath.

## Adding a Node

Install IdaiOS on the new computer, as Appendix A explains. The installer asks for a node ID and, at the end, shows the node's **network code**. Then you introduce the node to one that is on the network already. You do this only once. i{adding a node} i{CTNODE command} i{network code}

1. Find out the new node's network code. The installer showed it. To see it again, type this on the new node: i{LCNODE command}

    ```
    $ «lcnode -me»
    This node is //node_32d8.
    Its network code is a12a 64b0 a35a 8a66 dd01.
    Its address here is 10.77.0.12.
    ```

2. On a node you already use, catalog the new one:

    ```
    $ «ctnode node_32d8»
    Found //node_32d8 at 10.77.0.12.
    Its network code is a12a 64b0 a35a 8a66 dd01.
    The installer showed the code there; LCNODE -ME, typed there, shows it again.
    Is it the same? (y/n) «y»
    ```

    Compare the two codes. x{} If they are the same, you have reached the right machine, and it is safe to give it your password.

3. Type your password on the new node, once:

    ```
    Log in to //node_32d8 once, as grant.
    (grant@node-32d8) Password:
    //node_32d8 is in the catalogue, and the two nodes trust each other.
    ```

It works from either end. You can also sit at the new node and catalog any one of the old ones. Either way, CTNODE introduces the new node to all the rest.

If your user name on the new node is different, add `-login` and the name. x{} If the node can't be found, give its address: `ctnode node_32d8 -at 192.168.1.20`. x{} Some Wi-Fi networks don't let nodes find each other, and then you need this.

> **NOTE:** The node on which you type the *first* CTNODE becomes the one where your home directory is. If you would rather have it on another, see "Moving Your Home", later in this chapter.

## Seeing Who Is There

LCNODE, short for LIST_CONNECTED_NODES, asks every node to answer: i{LCNODE command}

```
$ «lcnode»
 Node ID  Started           Time there        Entry directory   Machine

    7FFA  2026/12/27 07:55  2026/12/27 07:58  //node_7ffa         (this node)
    32D8  2026/12/27 07:55  2026/12/27 07:58  //node_32d8
     4E0  2026/12/27 07:55  2026/12/27 07:58  //node_4e0

3 nodes responded.
```

After the nodes come the containers that are running on them, the nodes in the catalog that didn't answer, and any IdaiOS nodes on the local network that you haven't added yet. x{}

### Drawing a Map {.ext}

NETMAP draws the same thing as a picture. x{} i{NETMAP command} i{map of the network}

```
$ «netmap»
```

!fig(netmap | A Map of the Network, With One Node Switched Off | f_netmap.png | 4.7in)

If your nodes are joined by cable, as the next section describes, the cable is a line of its own at the top of the map. A node that is on Wi-Fi too hangs from both lines. In front of each network's numbers the map says what it is, such as *Wi-Fi*. On a PC there is also *Inside Windows only*, the network that Windows makes for the Ubuntu inside it.

The horizontal line is your local network. The filled box is the node you are on. A node that stops answering turns dashed, and stays in its place. Containers hang from the node they run on. The map asks again every 30 seconds. Press k{EXIT} (F11) to end it.

To keep a map on the screen, give it a window of its own:

```
Command: «cp netmap»
```

## Joining Nodes by Cable {.ext}

Wi-Fi is enough for the network, but a cable is faster and doesn't fade. All it takes is a **switch**, a small box with a row of sockets, and a cable from each node to it. x{} i{cable} i{switch, for cables} i{WIRE command}

Plug them in, in any order. There is nothing to set up, and you don't need a router. To add a node, plug it in as well. When all the sockets are taken, connect a second switch to the first.

WIRE shows who is there:

```
$ «wire»
This node is //node_7ffa, 169.254.127.250 on the cable (eth0, 1000 Mb/s).

  Node              Reached by          Time  On the cable it is
  //node_32d8       cable             0.4 ms  169.254.50.216
  //node_4e0        Wi-Fi or router           169.254.4.224
```

Nodes that are both on the cable use it. For the others, and for the internet, there is still Wi-Fi. When you pull the cable out to take a node with you, the next command goes by Wi-Fi. A copy that is under way at that moment stops with an error, so let it finish first.

When a node leaves the cable, because it was unplugged or switched off, the DM of each of the others says so at the lower right, and also when it is back: i{messages!about the cable}

```
//node_32d8 has left the cable.
```

The message takes about a quarter of a minute to come, and goes by itself. If the cable that came out is your own node's, it says `This node is off the cable.` If you would rather not be told, type `wire -msg off`.

> **NOTE:** If a node was installed with a version before 0.35, run the installer on it once more, as Appendix A explains. That gives it an address on the cable.

## Using Files on Other Nodes

Put the node's name in front. That is all there is to it. i{files!on other nodes}

```
$ «ld //node_4e0/tmp»
$ «catf //node_32d8/etc/hosts»
$ «cpf todo.txt //node_4e0/tmp/todo.txt»
$ «wd //node_32d8/etc»
```

It works everywhere that a name does. Press k{EDIT} (F10) and give the DM such a name, and you are editing a file on another node, in a window on your own screen. Wildcards work, scripts work, and Linux programs that you run from the shell can use the names too.

You have the rights on the other node that your user name has there. A file that you couldn't read if you were sitting at that node, you can't read from here.

### Your Home Directory

Your home, `/user/grant`, is the one directory for which you don't even need the node's name. It is the same place from every node, as f{home} shows. If you save a file in it on one node, it is there when you go to another. i{home directory} i{/user directory}

!fig(home | One Home, Seen From Every Node | home.svg | 6.0in)

Because the files really are on one node, that node has to be on. If it isn't, a new shell on another node says so, and starts in a home directory on its own disk.

## Working on Another Node

To use another node's processor and programs, and not only its files, create a process there. The command is CREATE_PROCESS, or CRP. Apollo users called it "creeping". i{CRP command} i{creating a process on another node}

```
$ «crp -on 32d8»
Connected to //node_32d8.
$ «wd»
/user/grant
```

The shell you are talking to is now on node 32D8. The window is the same, its transcript goes on, and the legend shows the node and your directory there. Names that begin with one slash are now that node's, so `/etc` is the one on 32D8. `/user/grant` is your home, as it is everywhere. When you use EDIT, READ or HELP there, the window opens on your own screen, as in f{crp}. x{}

!fig(crp | A Shell on Another Node, and a File Opened From It | f_crp.png | 5.0in)

Press CTRL/Z to come back.

```
$ <CTRL/Z>
Back on //node_7ffa.
```

To have the other node in a window of its own, give the command to the Display Manager: x{}

```
Command: «cp crp -on 32d8»
```

### Taking Your Place With You

A new process starts in your home directory. With the option -ME, it starts in the directory you are in now, by its full name, so your files are still at hand: i{-ME option}

```
$ «crp -me -on 32d8»
```

### Running One Command

If you want only one command run there, put it in quotes. The answer comes back here, and you can send it through a pipe:

```
$ «crp "date" -on 32d8»
2026/12/27 08:00:09 UTC Sunday
$ «crp "pst -all" -on 32d8 | fpat python»
```

Three commands ask another node a question without going there: PST -N shows its processes, SIGP -N stops one of them, and LUSR lists who is logged in on every node. i{PST command} i{LUSR command}

```
$ «pst -n 4e0»
$ «lusr»
```

## Using Containers {.ext}

Docker runs programs in **containers**, small Linux systems of their own inside a node. If a node has Docker, the containers running on it appear in the network root directory beside the nodes, from every node. x{} i{containers} i{Docker}

```
$ «ld //»
```

Go into one as you would go to a node. You don't have to know where it runs:

```
$ «crp -me //docker_ae35»
Connected to //docker_ae35.
/ # «hostname»
ae3552b74634
```

The name `//docker_web` works too, if `web` is the name you gave the container in Docker.

A container has its own Linux shell and not the Aegis shell, so what you type there is Linux. Press CTRL/Z to come back. Its files don't have `//` names.

To start and stop containers, use Docker's own commands. To do it on another node, creep there first, or use one line: `crp "docker ps" -on 32d8`.

## Sending Mail

You can leave a message for yourself on one node and read it on another, and a program that runs for hours can write to you when it has finished. The command is MAIL. i{MAIL command} i{mail}

Mail goes to a user name and nothing more, such as `grant`. For now that means your own name: your nodes carry mail to you, but not to other people or to the internet.

### Reading Your Mail

MAIL by itself lists what you haven't read. MAIL and a number opens that message: i{mail!reading}

```
$ «mail»
  No  From          When          Subject
   2  grant         Sun  8:35 PM  Model download finished
   1  grant         Sat  6:12 PM  Ribbon cable
2 new.  MAIL 2 reads one.
$ «mail 2»
```

!fig(mail | The List of New Mail, and a Message | f_mail.png | 5.0in)

The message is in a read window, as in f{mail}. Press k{EXIT} to close it. If it names a file, point to the name and press the right button of the mouse, and the file opens from whichever node it is on. That is why you can't attach a file to a message. You name it instead. x{}

Mail is from a user, as it is to one. The Node line in a message says on which node it was written. x{}

When mail arrives, the DM says who it is from. Ten seconds later, a small mailbox with its flag up stands beside the other indicators, and it stays until you have read everything. If you read the message at once, you never see the mailbox. x{} i{mailbox indicator}

### Writing a Message

Give the name of the person it is for: i{mail!writing}

```
$ «mail grant»
```

An edit window opens, with lines for the subject and the addressee at the top. Write under them with all the usual keys. What happens then depends on how you close it: x{}

<div class="deflist" markdown="1">

| | |
|---|---|
| k{EXIT} F11 | Asks `Send this? (y/n)`. Type `y`, and it goes. |
| k{ABORT} SHIFT/F11 | Closes the window without sending. |
| k{SAVE} SHIFT/F10 | Keeps the message as a draft. `mail -draft` opens it again. |

</div>

To answer a message, type `mail -reply` and its number. The answer is started for you, with the original below it.

### The Mail Window {.ext}

If you have more than a message or two, MAIL can do all of this in a window of its own: x{} i{mail!window} i{mail window}

```
$ «mail -menu»
```

!fig(mailwin | The Mail Window | f_mailwin.png | 5.0in)

f{mailwin} shows it. From the top, it has eight boxes, the list of your mail, the message you are reading, a transcript of what you did, and the `Mail>` prompt. In the list, `*` marks new mail.

Use the up and down arrows to choose a message, and press k{RETURN} to read it. Everything else is a command. You can type it at the prompt, click its box, or press its key. A box only types the command for you, so the transcript shows the same thing every time. If you leave the number out, the command is about the message you have chosen.

!table(mailkeys | Commands of the Mail Window)

| Key | Command | What it does |
|---|---|---|
| CTRL/F1 | `next` | Reads the next new message |
| CTRL/F2 | `reply 12` | Starts an answer in an edit window |
| CTRL/F3 | `write grant` | Starts a new message |
| CTRL/F4 | `forward 12 grant` | Starts a message with this one in it |
| CTRL/F5 | `delete 11` | Marks the message with a `D`; `undelete 11` takes that back |
| CTRL/F6 | `find keypad` | Lists only the messages with that word |
| CTRL/F7 | `list -new` | Lists only new mail; `list -all` lists all of it |
| CTRL/F8 | `quit` | Deletes what is marked `D`, and closes the window |
| | `do cleanup.do` | Does the commands in a file, one to a line |

You need to type only as much of a command as tells it from the others. x{} i{mail!short commands} The transcript writes it out, with the letters that are needed in capitals, so that you learn them as you go. If you type this:

```
Mail> «rep 12»
```

the transcript shows `REPly 12`. The commands are `REAd`, `Next`, `REPly`, `Write`, `FOrward`, `DElete`, `Undelete`, `FInd`, `List`, `DO`, `Help` and `Quit`. Their switches can be short too: `l -n` is `List -New`.

To see what a short command is before you press k{RETURN}, press CTRL and SHIFT together. x{} i{CTRL/SHIFT} It is written out on the input line, and nothing is done yet. If it can be more than one command, the DM says which ones.

k{TAB} moves the cursor to the message, then to the transcript, and back to the prompt, so that you can search and copy as in any window. k{EXIT} is the same as `quit`. k{ABORT} closes the window and deletes nothing.

When you make the window an icon, it is a mailbox. Its flag is up while you have mail that you haven't read.

### Mail From a Program {.ext}

If you pipe text to MAIL, it goes at once and no window opens. x{} Put this at the end of a long job, on any node, and you hear of it wherever you are:

```
$ «catf build.log | mail grant -s "Build done"»
```

### Looking After Your Mail {.ext}

Each message is a text file, named by its number, in `user_data/mail` in your home directory. Every node shows the same mail, and everything you know about files works on it. x{} This finds the messages that mention lunch:

```
$ «fpat ~/user_data/mail/?* -p lunch»
```

`mail -all` lists what you have read too, and `mail -dl 2` deletes message 2, after asking.

If the node with your home on it is switched off, you can't read your mail until it is back. You can still write. The message waits on the node you are using, which tries again every few minutes. `mail -waiting` tries at once, and shows what still can't go. i{mail!waiting to be sent}

## Printing

PRF, for PRINT_FILE, prints a file. i{PRF command} i{printing}

```
$ «prf report.txt»
"/user/tom/report.txt" queued for printing.  Job 12 on HP_LaserJet.
```

The prompt comes back at once, and the file prints while you go on. Each page has a heading with the file's name, when it was last changed, and the page number. PRF also prints PDF files and pictures. x{}

You needn't tell PRF about a printer that is on the same Wi-Fi or cable network as your node. It finds what is there. x{} If you carry a node to another place, it uses the printer of that place. If your node sees no printer, PRF asks the other nodes and prints through one that does. x{} That way a printer on the USB port of one node serves them all. i{printers}

If there are several printers, say which. Part of the name is enough. x{} This prints two copies on the Canon:

```
$ «prf photo.jpg -pr canon -cop 2»
```

These options help with text:

!table(prfopts | Options of PRF)

| Option | What it does |
|---|---|
| -WRAP | Continues long lines on the next one. Without it they are cut off, and PRF tells you. |
| -COL 2 | Prints two columns on a page. |
| -ORIENT LANDSCAPE | Turns the page on its side. |
| -PITCH 15 | Makes the letters smaller: 15 to the inch and not 12. |
| -SIDES 2 x{} | Uses both sides of the paper. |
| -NPAG | Adds no heading, for text that FMT or PAGF has already put in pages. |

At the end of a pipe, PRF prints what comes out of it:

```
$ «fmt memo | prf -npag»
```

Options that you always want go in the file `startup.prf` in `user_data`, one to a line and without the hyphen, such as `wrap on`.

### Looking at What Is Waiting

`prf -read` lists what is printing or waiting, on every node. x{} If a printer is out of paper or switched off, it also shows what the printer says. The file waits until the printer is ready. i{printing!jobs that wait}

```
$ «prf -read»
  Job  User        Queued       File        Printer
   12  tom         12/27 16:20  report.txt  HP_LaserJet  (printing)
```

`prf -cancel 12` calls job 12 back. x{}

## Copying the Screen to a File

CPSCR, for COPY_SCREEN, makes a picture of the screen. i{CPSCR command} i{screen!picture of} i{pictures of the screen} CPO on the DM line runs a shell command without a window, so that the command isn't in the picture. i{CPO command} Press k{CMD} and type:

```
Command: «cpo cpscr»
```

The picture is a PNG file x{} in the directory `~/user_data/screens`, with the node and the time in its name. x{} At its lower left it says IdaiOS, so that nobody takes it for a picture of an Apollo. x{} SHIFT/Print Screen and CTRL/Print Screen do the same. x{} You can also give a name: `cpo cpscr ~/desk`. At the `$` prompt you type CPSCR without CPO, and then the command is in the picture.

Your home is the same from every node, so a picture of one node's screen is there on all the others at once. Print it with PRF, or send it to somebody.

The picture goes to the paste buffer as well. x{} i{pictures of the screen!pasting} On a PC with Windows, wait a second or two, go to the other program, and press CTRL/V to put it in an e-mail, in Slack or on a web page. A program that has borrowed the screen can paste it too. In a pad, which holds only text, k{PASTE} still gives you the last text that you copied.

To copy one window and not the whole screen, put the cursor in it and give the DM's own command XI, for COPY_IMAGE: i{XI command} i{windows!picture of}

```
Command: «xi»
```

If you mark something first, XI copies only that, as the smallest rectangle around it. The cursor isn't in the picture, and neither are other windows in front. It goes to the paste buffer for other programs x{}, and `xi -f ~/desk` puts it in a PNG file x{} instead.

To put a picture of another node's screen on a web page, go to a node with a browser. On a PC with Windows, WIN -COPY x{} takes the newest picture from `screens`, puts it in the folder IdaiOS among your Pictures in Windows, and shows it there: i{Windows PC as a node!pictures for}

```
$ «win -copy»
C:\Users\tom\Pictures\IdaiOS\screen_7ffa_20261229_081500.png
```

Pick that file on the page, or drag it there.

## Backing Up Your Home

Disks fail, nodes get lost, and people delete the wrong file. A copy of your home on another node helps with all three. i{backups}

### Every Night, by Itself {.ext}

Type this once, on the node that your home is on: x{} i{BACKUP command} i{backups!nightly}

```
$ «backup -on»
Nightly backup of /user/grant
  To:      //node_32d8/local_user/grant/backup/node_7ffa
  When:    02:00 each night, a full one on Sunday
  Kept:    4 full backups, with the incremental ones after each
  Last:    none yet
  Next:    due now; it starts when the tape can be reached
```

If you have several other nodes, say which one: `backup -on -to node_32d8`. A folder on a disk that you plug in will do too. The best place is a node that stays at home when you take yours with you.

Once a week everything is saved. That is a **full** backup. On the other nights only what has changed is saved, in an **incremental** backup. If your node is off or away at two in the morning, the backup is made soon after both nodes can reach each other again.

`backup` by itself shows how things stand, and `backup -now` makes a backup at once. If there has been none for a week, you get mail.

!table(bakopts | Options of BACKUP -ON)

| Option | What it does |
|---|---|
| -TO *node* | Chooses the node, or a folder, that keeps the backups |
| -AT 22:30 | Sets the time |
| -DAY WED | Sets the day of the full backup |
| -KEEP 8 | Keeps eight full backups, and what goes with them, and not four |

> **CAUTION:** Your keys and passwords are in your home, so they are in the backups too, which are not encrypted. Keep them on a node that you trust as much as your own.

### Getting Something Back

RBAK, for READ_BACKUP, restores a file or a directory. Give its name, even if it is no longer there: i{RBAK command} i{backups!restoring from} i{files!restoring}

```
$ «rbak ~/notes/plan»
```

It comes from what you deleted in the last 30 days, as Chapter 3 tells, or else from the newest backup that has it. x{} If the file is still there, RBAK leaves it alone and says so. Add `-r` to replace it, or `-as` and another name to have both.

To see the earlier versions of a file, and restore one: x{}

```
$ «rbak -index ~/notes/plan»
  No  Backup made       File changed              Size
  14  2026/12/27 02:00  2026/12/26 18:12          4102
  11  2026/12/24 02:01  2026/12/23 21:40          3870
$ «rbak ~/notes/plan -f 11 -as ~/notes/plan.old»
```

When a whole directory is damaged, `-ms` puts back everything that was saved, over what is there, and leaves files alone that were not in the backup. `-md` puts back only what is missing. `help rbak` tells you what to do when a whole node is lost.

### A Backup by Hand

WBAK, for WRITE_BACKUP, saves what you name, for instance before you try something risky: i{WBAK command} i{backups!by hand}

```
$ «wbak ~/projects -to /media/grant/stick/projects.bak»
$ «rbak ~/projects -from /media/grant/stick/projects.bak -ms»
```

On an Apollo, WBAK wrote on a tape, one backup after another. Here a folder can be the tape: `-dev` and its name. x{}

## Looking After the Network

You need this section only if you are the person who takes care of the nodes.

### When a Node Is Switched Off

The first name you use on that node fails after some ten seconds, with a message. From then on IdaiOS knows that the node is off, and names on it fail at once. When it is back, the DM says so, and they work again. You don't have to do anything. x{} i{nodes!switched off}

You can go on working during the first ten seconds, too. x{} If you read, edit or save a file on a node that doesn't answer, the DM says:

```
Waiting for //node_9e00 ...  You can go on.
```

The command finishes by itself when the node answers. If it doesn't, the DM says so. A file that you wanted to save stays open, with your changes. At the `$` prompt, a command says what it is waiting for, and CTRL/Q stops it. x{}

If your home is on the node that is off, the DM uses the home on the node you are at instead, and tells you where a file went: x{}

```
Screen copied to /local_user/grant/user_data/screens/screen_7ffa_20261231_101500.png  (//node_9e00 does not answer)
```

New shells start in the home on the node you are at. Only the first one says why. x{} When the DM says that the other node is back, new shells start in your home again.

If the node with your home will be off for longer, you can move your home to the node you are at: i{home directory!moving}

```
$ «chhdir /local_user/grant»
/user/grant is now //node_7ffa/local_user/grant, from every node.
```

This moves no files. The old ones stay on the other node.

A node that is off can't be told about such changes, or about nodes that you added or removed in the meantime. The DM tells it when it is back. x{} To do that at once, type:

```
$ «ctnode -update»
```

### Removing a Node

UCTNODE takes a node out of the catalog, on every node that answers. x{} The node keeps its files. It just isn't trusted any more. i{removing a node} i{UCTNODE command}

```
$ «uctnode node_4e0»
```

> **CAUTION:** If you lose a node, or it is stolen, do this at once. The nodes trust each other without a password, so whoever can use your account on one can use it on all of them.

### Moving Your Home

Each node keeps homes on its own disk in the directory `/local_user`. The name `/user/grant` is a link to one of those, on the node where your account lives. As a user you never need to see this. i{/local_user directory} i{CHHDIR command} i{home directory!moving}

To move your home to another node, copy the files, and then tell the network:

```
$ «cpt ~/projects //node_32d8/local_user/grant/projects»
$ «chhdir //node_32d8/local_user/grant»
```

CHHDIR changes the link on every node. x{} It doesn't move any files, so copy first, and keep the old ones until you have seen that everything is there.

Some things stay on each node, whatever `/user` says: the settings of Linux programs such as Git, and most of IdaiOS's own `user_data`. Your mail, links and directory types are the exceptions. They are read in the new home, and SYHDIR brings them there.

### Coming Back From a Trip {.ext}

After a trip with a laptop there are two homes with your files: the one on the laptop, and the one that stayed behind. SYHDIR makes them the same. x{} Type it on the laptop when the other node is on: i{SYHDIR command} i{home directory!on two nodes}

```
$ «syhdir //node_7ffa»
Comparing your homes on //node_c1d and //node_7ffa ...
This is the first time for these two, so nothing is deleted.

  Copy to //node_c1d   140 files, 88 MB
  Copy to //node_7ffa  12 files, 3.4 MB
  Changed on both      1 file.  Both are kept
      todo.md  (the older one becomes todo.node_7ffa.md)

Go on ? «y»
Done.  The two homes are the same.
```

Nothing happens before you answer. From the second time on, SYHDIR knows what the two had in common, so a file that you deleted on one node is deleted on the other too. A file that changed on both is kept twice, and the older one gets the name of its node.

If a node goes away in the middle, no file is lost. Type SYHDIR again when it is back.

Your setup comes along: your mail, links, key definitions, startup files, directory types and the rest of `user_data`. Each node keeps what is only about itself, such as the settings of its screen and its backup, and names in your home that begin with a period. `help syhdir` lists what else stays.

## What Is Underneath {.ext}

You can use the network without knowing this, but it isn't a secret. All of it is ordinary Linux. x{} i{ssh} i{sshfs} i{mDNS}

* Nodes find each other by **mDNS**, the way computers find printers.
* On a cable, a node's address follows from its node ID, so any node can work out where another is. If it answers there, the cable is used.
* A node inside Windows can't be connected to, so it keeps a line open to each of the others, and they reach it through that.
* Everything between them goes over **ssh**, so it is encrypted. IdaiOS makes keys of its own, in `~/.ssh/idaios`.
* The files of another node appear under `/net` the first time you use them, by way of **sshfs**. When you type `//node_32d8/etc`, IdaiOS looks in `/net/node-32d8/etc`.
* There is no IdaiOS server running, and none to look after.

Because it is plain ssh, other programs can use it. Linux names can't have an underscore, so the name has a hyphen there:

```
$ «ssh node-32d8»
$ «git clone node-32d8:projects/letters»
```

!ext

The idea is Aegis's: one tree of names under `//`, cataloged nodes, and CRP. These parts are ours:

* Docker containers as nodes.
* NETMAP. The 1987 command reference has no command that draws a map.
* WIRE, the choice between cable and Wi-Fi, and the messages about who leaves the cable. An Apollo had one network, a ring of cable from node to node. When it broke, the node behind the break told the others.
* Reaching a node inside Windows through a call that it makes.
* Going on with your work while the DM waits for a node, the messages about it at the `$`, and the home on this node in place of one that can't be reached. Waiting only once for a node that is off, the message when it is back, and telling it what it missed.
* The network code, the password, -AT and -LOGIN in CTNODE, and telling the other nodes. In Aegis you gave a name and a node ID, and the nodes on a ring trusted each other.
* UCTNODE taking a node out everywhere. In Aegis it removed the name from one node's list.
* LCNODE's lists of containers, silent nodes, and nodes not added yet, and what LCNODE -ME shows.
* CP CRP.
* EDIT, READ and HELP opening on your own screen while you work on another node.
* SYHDIR, all of it. On Apollos a home was on one node, and traveled with the machine, as an Apollo user remembers.
* CHHDIR changing a link and telling every node. In Aegis it changed your home in a registry that the nodes shared.
* mDNS, ssh, sshfs and `/net` underneath.
* In MAIL, all of the options, the numbered files, the questions at k{EXIT}, drafts, mail that waits for a node, and the mailbox as a sign of unread mail. The mail window too, all of it. Its short commands, and CTRL with SHIFT to write them out, are as in the programs of Mentor Graphics.
* CPSCR making PNG files, writing IdaiOS in them, naming them itself, -R, its keys, and pasting them in other programs. XI making PNG files too, pasting them, and copying a part of the screen between two points. In Aegis, CPSCR wrote files called GMF and GPR, and XI always a GMF file, which only Apollo's programs could read. WIN -COPY.
* BACKUP, all of it. In Aegis, somebody typed WBAK every night.
* In WBAK and RBAK, a folder as the tape, finding the right backup without its number, -BEF and lists of versions in RBAK, incremental backups that go by what is on the tape, and tar as the format. In Aegis a file `backup_history` in each directory said when it was last saved, and RBAK needed the number of the backup.
* In PRF, finding printers by itself, printing through another node without being told, part of a printer's name, PDF files and pictures, -SIDES, and -READ and -CANCEL outside the `PRF>` prompt. In Aegis a print server ran on a node with a printer, and you named the printer unless it was called P. The name `startup.prf` is from the manuals of 1988.

`/user` and `/local_user` are not in the 1987 manuals. They follow a custom that an Apollo user remembers.

MAIL isn't in them either. Apollo sold mail as a separate product, DPSS/Mail, and its index of manuals from 1988 lists a mail command for it, and menus. We haven't seen its manual. That the address was just a user name, and that you wrote in the text editor, an Apollo user remembers.
