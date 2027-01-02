# Command Summary {.appendix}

This appendix lists the commands that you need most, by what they are for. `help commands` and `help dm_commands` list them all, and `help` with a name gives every option.

## Shell Commands

!table(sumfiles | Files and Directories)

| Command | Full name | What it does |
|---|---|---|
| ACL | ACCESS_CONTROL_LIST | Shows who may use a file |
| CATF | CATENATE_FILE | Shows files, or joins them |
| CHN | CHANGE_NAME | Changes a name |
| CLD x{} | CLOSE_DIRECTORY | Closes a directory in the tree of OPD |
| CMF | COMPARE_FILE | Shows how files differ |
| CMT | COMPARE_TREE | Compares directories |
| COMPRESS x{} | | Packs files and directories in a zip or tar file |
| CPF | COPY_FILE | Copies files |
| CPT | COPY_TREE | Copies a directory and what is in it |
| CRD | CREATE_DIRECTORY | Creates a directory |
| CRF | CREATE_FILE | Creates an empty file |
| CRL | CREATE_LINK | Creates a link |
| CRTY x{} | CREATE_TYPE | Makes a type of directory or file |
| DLF | DELETE_FILE | Deletes files |
| DLL | DELETE_LINK | Deletes links |
| DLT | DELETE_TREE | Deletes a directory and what is in it |
| DLTY x{} | DELETE_TYPE | Deletes a type of directory or file |
| EDACL | EDIT_ACCESS_CONTROL_LIST | Changes who may use a file |
| INTY x{} | INSTALL_TYPE | Installs a type of directory or file that somebody has made |
| LD | LIST_DIRECTORY | Lists a directory |
| LTY x{} | LIST_TYPES | Lists the types of directories and files |
| MVF | MOVE_FILE | Moves files |
| ND | NAMING_DIRECTORY | Shows or changes what `~` means |
| OBTY x{} | OBJECT_TYPE | Shows or sets the type of a file or directory |
| OPD x{} | OPEN_DIRECTORY | Shows a directory at the top of the window, as a tree |
| SEL x{} | SELECT_NAME | Selects names in the tree |
| UNCOMPRESS x{} | | Unpacks a zip or tar file |
| UNSEL x{} | UNSELECT_NAME | Lets go of selected names |
| WD | WORKING_DIRECTORY | Shows or changes the working directory |

!table(sumtext | Text)

| Command | Full name | What it does |
|---|---|---|
| CHPAT | CHANGE_PATTERN | Changes text that matches a pattern |
| DLDUPL | DELETE_DUPLICATE_LINES | Deletes repeated lines |
| ED | LINE_EDITOR | Edits a file by lines, for scripts |
| EDFONT | EDIT_FONT | Draws the characters of a font, such as the icons |
| EDSTR | EDIT_STREAM | Edits text on its way through |
| EXFLD | EXTRACT_FIELDS | Takes fields out of lines |
| FLEN | FILE_LENGTH | Counts lines, words and characters |
| FMT | FORMAT_TEXT | Formats a document |
| FPAT | FIND_PATTERN | Finds lines that match a pattern |
| SRF | SORT_FILE | Sorts lines |
| TEE | | Keeps a copy of what goes through a pipe |
| TLC | TRANSLITERATE_CHARACTERS | Changes characters into others |

!table(sumnet | The Network)

| Command | Full name | What it does |
|---|---|---|
| BACKUP x{} | | Backs up your home every night |
| CHHDIR | CHANGE_HOME_DIRECTORY | Moves your home, for every node |
| CPSCR | COPY_SCREEN | Copies the screen to a file, as a picture, and to the paste buffer |
| CRP | CREATE_PROCESS | Opens a shell, or runs a command, on another node |
| CTNODE | CATALOG_NODE | Adds a node |
| LCNODE | LIST_CONNECTED_NODES | Lists the nodes that answer |
| LUSR | LIST_USER | Lists who is logged in |
| MAIL | | Writes mail, and reads what has come; -MENU opens the mail window |
| NETMAP x{} | NETWORK_MAP | Draws a map of the network |
| PRF | PRINT_FILE | Prints files, on a printer that any node can see |
| RBAK | READ_BACKUP | Brings back what was deleted or replaced, or what is in a backup |
| SEND_ALARM | | Puts a line of text on somebody's screen |
| SYHDIR x{} | SYNCHRONIZE_HOME_DIRECTORY | Makes your homes on two nodes the same |
| UCTNODE | UNCATALOG_NODE | Takes a node out |
| WBAK | WRITE_BACKUP | Backs up files and directories |

!table(sumsys | The Node and the Session)

| Command | Full name | What it does |
|---|---|---|
| ASK x{} | | Asks a language model, Claude or one on your own node |
| BLUETOOTH x{} | | Connects a Bluetooth device |
| BORROW x{} | BORROW_SCREEN | Runs a desktop program |
| CASEMODE x{} | | Chooses whether wildcards ignore case |
| CSR | COMMAND_SEARCH_RULES | Shows or sets where commands are looked for |
| DATE | | Shows the date and time |
| DCALC | DESK_CALCULATOR | Works out arithmetic |
| DMTVOL | DISMOUNT_VOLUME | Dismounts a disk before you take it out |
| DSPST | DISPLAY_PROCESS_STATUS | Shows how busy the node is |
| HELP | | Shows a help page |
| LKOB | LOCK_OBJECT | Locks a file |
| LLKOB | LIST_LOCKED_OBJECTS | Lists what is locked, and by which process |
| LVOLFS | LIST_VOLUME_FREE_SPACE | Shows how full the disks are |
| MTVOL | MOUNT_VOLUME | Mounts a disk under a name of your own |
| PST | PROCESS_STATUS | Lists processes |
| SALVOL | SALVAGE_VOLUME | Checks a disk that is not in use, and repairs it |
| SCRTO | SCREEN_TIMEOUT | Shows or sets when the screen goes dark |
| SIGP | SIGNAL_PROCESS | Stops a process |
| STCODE | STATUS_CODE | Says what an Apollo status code means |
| TZ | TIMEZONE | Shows or sets the time zone |
| ULKOB | UNLOCK_OBJECT | Unlocks a file |
| VERSION x{} | | Shows the version of IdaiOS |
| WIFI x{} | | Joins a Wi-Fi network |
| WIN x{} | | Starts a Windows program, or copies files to Windows |
| WIRE x{} | | Shows which nodes are reached by cable, and turns the messages about who leaves it on or off |
| XDMC | EXECUTE_DM_COMMAND | Gives a command to the DM |

!table(sumscript | Scripts)

| Command | What it does |
|---|---|
| ARGS | Writes its arguments |
| EON, EOFF | Puts in the values of `^` names everywhere, or only in expressions |
| EXISTF | Tests whether a file exists |
| FOR ... ENDFOR | Repeats for each of a list, or for a count |
| IF ... THEN ... ELSE ... ENDIF | Chooses |
| READ | Reads what somebody types into a variable |
| RETURN | Leaves the script, with a status |
| SOURCE | Runs a script in this shell, so that its variables stay |
| WHILE ... DO ... ENDDO | Repeats while something is true |

i{commands!lists of}

## Display Manager Commands

!table(dmsum | DM Commands)

| Command | What it does |
|---|---|
| `ce` *name* | Edits a file |
| `cpo` *command* | Runs a program or a shell command without a window |
| `cv` *name* | Reads a file, or shows a picture, an SVG drawing or a PDF x{}, or a Markdown, AsciiDoc or HTML file formatted x{}, or the page of a file's type x{}, or a web page x{}, or the index page of a directory x{}, or the page of its type x{} |
| `back` x{} | Shows the page that this window showed before |
| `forward` x{} | Shows the page that `back` has left |
| `browse` *address* or *name* x{} | Shows a web page, or one in a file, after its programs have run |
| `zoom`, `turn` x{} | Change how a picture or a PDF is seen |
| `cp` [*program*] | Opens a window with a program, or a shell |
| `cc` | Opens a second window on the same pad |
| `pw` | Saves the pad |
| `pn` *name* | Gives the pad a name |
| `wc` [`-q`] [`-f`] | Closes the window. `-q`: without saving. `-f`: whatever is running |
| `wp` [*name*] | Pops a window |
| `icon` [*name*] [`-c` *character*] | Turns a window into an icon, or back. `-c`: with this picture |
| `graphics` x{} | Puts away what is shown above the transcript, or brings it back |
| `wge`, `wme` | Grow, and move |
| `wdf` *n* | Sets one of the five standard places |
| `links` x{} | Shows the window with your links, or puts it away |
| `link` [*name*] [*address*] x{} | Makes a link there, to what is in this window or to a web address |
| `wsave` [*pathname*] x{} | Keeps the windows there are for the next log-in, or in a file of their own |
| `ap`, `aa` | Turn off the bells: go to the window, or stay |
| `/text/`, `\text\` | Search forward, backward |
| `s/old/new/` | Substitutes text in the marked range |
| `so/old/new/` | The same, for the first place on each line |
| `dr; echo` | Marks, and shows the range |
| `xc`, `xd`, `xp` | Copy, cut, paste |
| `xi` [`-f` *name*] | Copies the marked part of a window, or the whole window, as a picture, to the paste buffer x{} or a file |
| `undo` | Takes back a change |
| `redo` x{} | Makes the change again that `undo` took back |
| `complete` x{} | Finishes the name in front of the cursor |
| `case` | Changes capitals and small letters in the range |
| `=` | Tells where the cursor is |
| `kd` *key commands* `ke` | Defines a key |
| `cmdf` *name* | Runs a file of DM commands |
| `env` *name* [*value*] | Shows a variable, or sets it for the shells to come |
| `mono` [`-on`] [`-off`] | Black and white, or colors |
| `inv`, `bgc` [`-on`] [`-off`] | After `mono`: windows white on black; the desktop grey |
| `paper` [`-on`] [`-off`] x{} | Documents and web pages on white paper, or on the color of the pad |
| `lo` | Logs off |
| `shut` | Leaves IdaiOS |
| `aside` x{}, `calc` x{}, `clock` x{}, `font` x{}, `saver` x{}, `scale` x{}, `status` x{} | See Chapters 4 and 7 |
