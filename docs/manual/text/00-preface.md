# Preface

*Getting Started With IdaiOS* teaches you how to use an IdaiOS node and a network of them. It shows you how to log in, work with windows and pads, read and edit files, enter commands, and use the files and programs of every node as if they were one system.

You don't need to have used an Apollo workstation. If you did, most of this will come back to your fingers, and Appendix D tells you what is different.

If this is all new to you, begin with the tutorial. x{} Type `tutorial` at the `$` prompt, and six short lessons open beside a shell to practice in. i{tutorial}

The best way to use this manual is at a node. Try each example as you come to it.

We've organized the manual as follows:

<div class="deflist" markdown="1">

| | |
|---|---|
| Chapter 1 | Introduces the system. You log in, meet the display and the keyboard, enter your first commands, and log off. |
| Chapter 2 | Explains how the system names files and directories, on your node and on all the others. |
| Chapter 3 | Shows how to read, edit and look after files. |
| Chapter 4 | Describes the Display Manager, which runs the screen: windows, icons, and the commands behind the keys. |
| Chapter 5 | Describes the Aegis shell: joining commands, searching text, and writing scripts. |
| Chapter 6 | Explains the network: adding nodes, sharing files, working on another node, sending mail, printing, backing up your home, keeping it the same on a laptop that travels, and what happens when one is switched off. |
| Chapter 7 | Describes the parts of IdaiOS that no Apollo had, such as a web browser, containers and a language model. |
| Chapter 8 | Shows how to set up keys, windows and commands the way you want them. |
| Appendix A | Explains how to install, start and update a node. |
| Appendix B | Lists what every key does. |
| Appendix C | Summarizes the commands. |
| Appendix D | Lists every extension of Aegis. |
| Appendix E | Suggests what to do when something goes wrong. |

</div>

## Related Information

The help pages on the node are the reference for IdaiOS. They cover every command and option, and this manual only the ones you need first. Type `HELP` and a name to see one, or `HELP TOPICS` for a list.

IdaiOS follows the behavior described in two manuals that Apollo Computer published in 1987: the *DOMAIN System Command Reference* and the *DOMAIN System User's Guide*. You don't need them, but if you have them, what they say about a command is usually true here too.

## Extensions of Aegis {.nobreak}

Aegis was the operating system of the Apollo workstations. This manual always tells you when something in IdaiOS is *not* from Aegis but was added by us. i{extensions of Aegis!how they are marked}

<div class="ext" markdown="1">

* The mark x{} follows the name of a command, option or key that is an extension.
* A gray bar in the margin, as beside this list, runs along whole passages about extensions.
* Each chapter ends with a summary of its extensions, and Appendix D lists them all.

</div>

A few things come from later Apollo manuals, or from the memory of people who used the machines, and not from the 1987 manuals. We say "not in the 1987 manuals" for those.

## Documentation Conventions {.newpage}

Unless we say otherwise, this manual uses these conventions. i{conventions}

<div class="deflist conv" markdown="1">

| | |
|---|---|
| «user input» | What you type appears in color, in `this typeface`. |
| `system response` | What the system displays appears in `this typeface`. |
| UPPERCASE | In the text, names of commands and options are in uppercase so that they stand out. You can type them in either case; the examples use lowercase. |
| *lowercase italic* | In a command's format, a word that you replace with a name or value of your own. |
| [ &nbsp; &nbsp; ] | In a command's format, square brackets enclose something you may leave out. |
| ... | You may repeat the item before the dots. |
| k{EDIT} | Angle brackets enclose the name of a key. IdaiOS puts Apollo's named keys on the function keys, so k{EDIT} is F10. t{keys1} and Appendix B show where each one is. |
| k{RETURN} | Press this key, often marked Enter, at the end of every line you type. We don't show it in the examples. |
| CTRL/Z | Hold down the Ctrl key while you press the other key. |
| SHIFT/F1 | Hold down the Shift key while you press the other key. |
| `$` | The shell's prompt. An example that begins with it is typed in a shell's window. |
| `Command:` | The Display Manager's prompt. An example that begins with it is typed on the bottom line of the screen, after k{CMD}. |
| x{} | An extension of Aegis. |

</div>

In the examples, your name is `grant` and your node is `//node_7ffa`. The other two nodes on the network are `//node_32d8` and `//node_4e0`. The figures are pictures of IdaiOS itself, taken on nodes with those names.

## Problems and Suggestions

If a command doesn't do what its help page says, or this manual is wrong, open an issue on GitHub: `https://github.com/grantcv1/idaios/issues`. The project's own address is `https://idaios.org`. Say which version you have. The command `VERSION` x{} tells you.
