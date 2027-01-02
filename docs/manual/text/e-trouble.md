# When Something Goes Wrong {.appendix}

i{problems} i{troubleshooting}

## At the Screen

!table(tr1 | Problems at the Screen)

| What you see | What to do |
|---|---|
| A Linux prompt, and no IdaiOS | Type `dm`. |
| A black monitor | Type `dm --mode current`. |
| Squashed strips that you can't read, on a Jetson or another computer with NVIDIA graphics | See *A Screen You Can't Read*, below. i{garbled screen} i{NVIDIA graphics!garbled screen} |
| A line wanders over the screen, or the screen is dark | Press any key, then type your password if the DM line asks for it. `saver -s` and `scrto` show when that happens. |
| The screen turns black, but the uConsole's light stays on | Run `./install/install.sh` once more. It allows IdaiOS to turn the light off. |
| The picture is upside down | Start with `dm --rotate 270`. |
| The picture is on the wrong screen | Start with `dm --display panel` or `dm --display external`. |
| The text is too small | `Command: scale +` |
| What you type doesn't appear in the window | See where the cursor is. ESC brings it back to the input line. |
| You type and the shell doesn't answer | Look at the legend. If there is an `H`, press k{HOLD}. If a program is running, wait for it, or press CTRL/Q. |
| Your letters replace the ones that were there | Press k{INS} (SHIFT/F5). |
| A new window has a strange shape | A mark was left over. Close the window, press CTRL/X, and open it again. |
| k{ABORT} saved the file (uConsole) | Press Shift *before* Fn. CTRL/N is k{ABORT} without either. |
| LO, EX or SHUT refuses | Save your files and stop your programs, or add `-f`. |

## A Screen You Can't Read

NVIDIA graphics keep a picture in small tiles, and the display has to be told so. The library that draws the screen, SDL, does that from version 2.32. Ubuntu 24.04 has an older one. With it, the tiles are shown as if they were rows, and all you see is squashed strips. The installer fetches a newer SDL on a computer with NVIDIA graphics.

First get out of the screen. EX does nothing until you have logged in, so the easiest way is from another node:

```
$ «crp -on 32d8»
$ «pkill -f bin/dm»
```

The computer's own screen goes back to the Linux prompt. Pads that weren't saved are in `~/user_data/dm/recover`.

If you have only the computer's own keyboard, type without seeing it:

1. Press CTRL/U and then k{RETURN}, and wait five seconds. That clears what was typed before.
2. Type your name and press k{RETURN}. Type your password and press k{RETURN}. Wait five seconds.
3. Type `ex` and press k{RETURN}.

At the Linux prompt, run the installer again, and start IdaiOS:

```
$ «cd ~/idaios»
$ «./install/install.sh»
$ «dm»
```

## With Files

!table(tr2 | Problems With Files)

| What you see | What to do |
|---|---|
| `name not found` | Check capitals and small letters. Type `wd` to see where you are. |
| A memory card or USB disk has damaged files | Dismount it with DMTVOL, and check it with SALVOL. It asks before it repairs anything. i{SALVOL command} i{disk!checking} |
| `*` doesn't match anything | Use `?*` in place of `*`. |
| You saved something you didn't want | The file as it was is there too, with `.bak` after its name. The version before your last SAVE is `name/-1`; see Chapter 3. |
| You deleted something, or an old version is better | Type `rbak` and its name; see Chapter 3. What a Linux program deleted comes back only from a backup; see Chapter 6. |
| IdaiOS stopped, and a pad wasn't saved | Look in `~/user_data/dm/recover`. |
| `^name` shows as `^name` | Type `eon` first. |

## On the Network

!table(tr3 | Problems on the Network)

| What you see | What to do |
|---|---|
| CTNODE can't find the node | See that both nodes are on the same network. Then give the address: `ctnode node_32d8 -at` *address*. LCNODE -ME, typed on the new node, shows it. |
| The network codes are not the same | Answer `n`. You have reached some other machine. Check the address. |
| CTNODE can't log in | The other node may not take passwords. Type CTNODE on *that* node, with the name of this one. |
| A node doesn't answer | Is it on? Is it on the network? `lcnode` on the node itself shows whether it can see the others. |
| The DM says that it is waiting for a node | Go on working. The command finishes when the node answers, or the DM says that it doesn't. |
| A picture or a file isn't in your home | The node your home is on was off when you made it. Look in `/local_user/` and your name, on the node where you made it. |
| A node was off while others changed | The DM of another node tells it, soon after it is back. To do it at once, type `ctnode -update` on it. |
| A shell starts in a home without your files | The node where your account lives is off. Turn it on, and open a new shell when the DM says that the node is back. If it will be off for long, `chhdir /local_user/` with your name moves your home to the node you are at. Later, SYHDIR makes the two homes the same. |
| MAIL says that the mail waits | The node your home is on is off or out of reach. Turn it on. `mail -waiting` tries again at once. |
| The mail window says that a node does not answer | The node your home is on is off or out of reach. Turn it on, and the list comes by itself. CTRL/Z closes the window. |
| MAIL says that a node needs version 0.19 | Update that node, as Appendix A explains. |
| MAIL opens a Linux program or isn't found | The node has an older version of IdaiOS. Update it. |
| BACKUP says that it waits | The node or disk that keeps the backups is off or out of reach. The backup is made when it is back. |
| BACKUP says that the next one is "never" | Run the installer once more, as Appendix A explains. It adds the timer. |
| PRF sees no printer | Is it on and awake? Is it on the same network as the node, and not on a guest network? `prf -list_printers` shows what every node sees. |
| PRF queued the file, but nothing comes out | `prf -read` shows what the printer says. The file waits until the printer is ready. |
| PRF says that a node can't print yet | Run the installer on that node again, as Appendix A explains. |
| LCNODE says that a node on the switch is reached by Wi-Fi | Is the light at its socket on? Try another cable. If the light is on, run the installer on that node again. |
| The nodes don't answer each other and one has a firewall | On that node, in Linux: `sudo ufw allow ssh` and `sudo ufw allow 5353/udp`. |

## With Wi-Fi and Bluetooth

!table(tr4 | Problems With Wi-Fi and Bluetooth)

| What you see | What to do |
|---|---|
| Wi-Fi worked on the desktop, but not in IdaiOS | The desktop kept the password to itself. Type `wifi` and join the network again. |
| A keyboard doesn't come back after a restart | Press a key on it. If that isn't enough, type `bluetooth -l`. |
| `bluetooth -l` says "Not trusted" | Type `bluetooth` and the name of the device. |
| `bluetooth -l` says "Pairing not saved" | Type `bluetooth -forget` and its name, and pair it again. |

## If That Doesn't Help

Search the help pages for what you see: `help -search` and a few words. x{} If you have found a fault in IdaiOS, please tell us, as the Preface explains.
