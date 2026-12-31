# Installing and Starting a Node {.appendix}

## What You Need

* A computer that runs **Ubuntu Linux**: a Raspberry Pi, a ClockworkPi uConsole, a small NVIDIA board, or an ordinary PC. No desktop is needed. If there is one, it can stay.
* A user account on it. That person is the node's owner, and the one who can log in at its screen.
* A connection to the internet while you install, and to your other nodes afterward.
* A screen and keyboard, unless the node is only going to be used from other nodes.

t{hardware} shows what the computer should have. Ubuntu is 24.04 or 26.04, 64-bit. i{hardware requirements} i{memory, how much} i{disk space, how much}

!table(hardware | What the Computer Should Have)

| To use | Computer | Memory | Free disk |
|---|---|---|---|
| A node without a screen | Raspberry Pi 3 or newer, or a 64-bit PC | 1 GB | 1 GB |
| IdaiOS with its screen | Raspberry Pi 4, CM4 or newer, or a PC of the last ten years | 2 GB | 2 GB |
| Also a web browser x{} | The same | 4 GB, better 8 GB | 5 GB |
| IdaiOS inside Windows x{} | A PC with Windows 10 or 11 | 8 GB, better 16 GB | 10 GB |
| A language model on the node x{} | NVIDIA Jetson Orin Nano Super | 8 GB | 15 GB, on an SSD |

These are recommendations, with room to spare. *Free disk* is what should be free with Ubuntu already there. The first two rows rest on measurements of version 0.26.0, on a simulated PC with a fresh Ubuntu Server 26.04. IdaiOS added about 0.2 GB of disk without a screen and 0.8 GB with one. The whole system then had 0.33 GB and 0.42 GB of memory in use, and each shell window added about 0.02 GB. The model's memory was measured too: 3.9 GB. Everything else in the last three rows is an estimate.

* **A PC with Ubuntu** is supported. With an NVIDIA graphics card, the screen may stay black. If it does, install with `--keep-desktop` and use `dm` in a window. If it shows squashed strips, see Appendix E. Other kinds of Linux are not supported. i{NVIDIA graphics card}
* **Windows** works through the Windows Subsystem for Linux, described at the end of this appendix.
* **A Mac** is untested. IdaiOS needs Ubuntu there too, in a virtual machine. In our test of a virtual machine, on a PC, IdaiOS's own full screen stayed black, so plan on `--keep-desktop` and a window, or on `--headless`. The file `docs/installing.md` has more. i{Mac} i{virtual machine}

## Choosing a Node ID

Each node needs a number of its own in base 16: the digits 0 to 9 and the letters A to F, up to eight of them. Four are usual, such as 7FFA or 32D8. No two nodes on your network can have the same one. Any number will do. i{node ID!choosing}

## Installing

At a Linux prompt, get IdaiOS and run its installer: i{installing} i{install.sh}

```
$ «sudo apt install git»
$ «git clone https://github.com/grantcv1/idaios.git ~/idaios»
$ «cd ~/idaios»
$ «./install/install.sh --node-id 7ffa»
```

It asks for your password, installs what it needs, and takes a few minutes. At the end it shows the node's network code. Write the code down: you need it when you add the node to the network (Chapter 6).

For a node without a screen, add `--headless`. It gets the shell and the network, but not the Display Manager. i{headless node}

!table(install | Options of the Installer)

| Option | What it does |
|---|---|
| `--node-id` *id* | Sets the node ID. Without it, the installer asks. |
| `--headless` | Leaves out the screen. |
| `--apps` | Also sets up the borrowed screen for a web browser and other desktop programs, and installs Firefox if there is no browser. |
| `--chromium` | Installs Chromium, which BROWSE needs. x{} Without this option, the installer asks. It takes about 1.1 GB of disk. |
| `--keep-desktop` | Lets the computer go on starting to its Linux desktop. |
| `--no-autologin` | Doesn't start IdaiOS when the computer starts. |
| `--no-network` | Leaves the node out of the network. |
| `--no-print` | Leaves out printing. |
| `--no-ask` | Leaves out what ASK needs. |
| `--uninstall` | Takes IdaiOS out of the way again. Your files stay. |

You can run the installer again at any time, to add something or to change an option.

## Starting and Stopping

Restart the computer. It starts Linux, and then IdaiOS comes up with `Please log in:`. i{starting a node}

!table(startstop | Starting and Stopping)

| To | Do this |
|---|---|
| Start IdaiOS from a Linux prompt | Type `dm` |
| Log off, and leave IdaiOS running | `Command: lo` |
| Leave IdaiOS for the Linux prompt | `Command: shut` |
| Turn the node off | `Command: shut -poweroff` |
| Go to the Linux desktop | `Command: aside` |

If IdaiOS is ever stopped without being asked, say by CTRL/C in the terminal you started it from, the pads you hadn't saved are kept in `~/user_data/dm/recover`. i{recovering unsaved pads} CTRL/Z there doesn't pause it, since that would leave a dead picture on the screen.

## Updating

At a `$` prompt or a Linux prompt: i{updating} i{idaios-update} i{VERSION command}

!table(update | Updating IdaiOS)

| Type | To |
|---|---|
| `version` | See which version you have |
| `idaios-update` | Get the latest corrections to it |
| `idaios-update latest` | Move to the newest version |
| `idaios-update -list` | See which versions there are |
| `idaios-update 0.30` | Move to that one |

Then type SHUT, and start again with `dm`. The version on the screen doesn't change until you do. If the update says that the installer has changed, run it once more on that node, with the command the update shows. It goes on saying so until you have. Update all your nodes on the same day, so that they agree with each other.

## Using a uConsole

* The function keys are Fn and the number keys, as Chapter 1 explains. i{uConsole}
* The text is drawn at double size, about 100 characters by 27 lines. `scale 1` shows much more, very small. f{uconsole} shows what to expect.
* If the picture is upside down, start with `dm --rotate 270`.
* If you plug in a monitor before IdaiOS starts, it uses the monitor. If you plug one in later, type SHUT and then `dm`. i{monitor, external}

!fig(uconsole | The Display on a uConsole | f_uconsole.png | 5.0in)

## Using a Larger Monitor

IdaiOS sets a monitor to its own best size, up to 1920 by 1200. If the monitor stays black, start with `dm --mode current`. To choose a size yourself, use `dm --mode 1280x1024`. That is the size of the large Apollo color displays.

## Using a Windows PC

IdaiOS runs on a PC with the Windows Subsystem for Linux (WSL) and Ubuntu in it. Install it there as on any node. Windows stays as it is. The Windows Start menu then has an entry called IdaiOS Display Manager, which takes the whole screen. x{} An entry with only the name of your Ubuntu opens a Linux terminal, where `dm` does the same. i{Windows PC as a node} i{WSL} i{Start menu}

To start a Windows program, type its name as the Start menu has it. A few have shorter names: `chrome`, `edge`, `code` and `gitkraken`. i{WIN command} i{Windows programs}

```
$ «slack»
$ «chrome wikipedia.org»
$ «win -l»
```

The program opens over IdaiOS, which goes on running. Hold ALT and press TAB to come back. ASIDE puts IdaiOS aside until you click its icon on the taskbar. WIN -L lists the Windows programs. Text you copy in one of them can be pasted in a pad, and the other way round (Chapter 3).

WSL starts with a private network of its own, so give an address when you catalog another node from the PC:

```
$ «ctnode node_7ffa -at 192.168.1.20»
```

The other nodes reach the PC too, without any setting in Windows. Windows lets nobody in to Ubuntu, so the PC calls each node it knows, and they come back through that call. That takes up to a minute after IdaiOS has opened, and lasts while IdaiOS is open and the PC is awake.

## Quirks of WSL {.ext}

A node inside Windows is a guest there, and a few things are different from a node of its own. x{} i{WSL!quirks} i{Windows PC as a node!quirks}

* **The node sleeps.** Windows stops an Ubuntu soon after its last window closes. When you leave IdaiOS, the node is gone: other nodes can't reach it, and mail that waits there isn't sent until you start it again.
* **There can be several Ubuntus.** Docker Desktop has a Linux of its own in WSL, and you may have an older Ubuntu. Plain `wsl` in PowerShell opens the default one, which may be the wrong one. `wsl -l -v` lists them, and `wsl -d` with a name opens the one you mean. It is best to give IdaiOS an Ubuntu of its own, as `docs/installing.md` shows.
* **There are two entries in the Start menu.** *IdaiOS Display Manager* is the one to use. The one with the name of your Ubuntu, which may be just *IdaiOS*, is only a Linux terminal.
* **Nodes don't find each other.** On WSL's private network, LCNODE doesn't discover new nodes and CTNODE needs `-at`. A node that you have cataloged works as usual from the PC, and it reaches the PC through the call that the PC makes to it.
* **Your home may end up on the PC.** If the first CTNODE of a new network is typed on the PC, your home directory is there, where the other nodes reach it only while the PC is on. Move it to a node that is always on, right after that first CTNODE: i{CHHDIR command}

```
$ «chhdir //node_7ffa/local_user/grant»
```

* **Printing may go another way.** On the private network, the PC may not see a printer on your Wi-Fi. PRF then looks for one on the nodes you have cataloged and prints through that node, as it does anywhere. This hasn't been tried from a PC yet.
* **Some things belong to Windows.** The Windows key, ALT/TAB and ALT/F4 never reach IdaiOS as keys; ALT/F4 closes it. Windows also looks after the Wi-Fi, Bluetooth and the dark screen, so WIFI, BLUETOOTH and SCRTO do nothing useful here, and the screen saver comes only when you type `saver`.
* **Linux programs with windows don't borrow the screen.** They open in a window of their own, as Windows programs do.
* **`wsl --shutdown` stops everything.** It ends IdaiOS, every other Ubuntu and Docker Desktop's Linux at once. Save your pads first.

The C: drive of Windows is `/windows`, so your documents there are in `/windows/Users/`*name*`/Documents`. x{} i{Windows files} For another drive, use MTVOL: i{MTVOL command}

```
$ «mtvol d: /data»
```

!extnone

Everything in this appendix is about IdaiOS itself. The installer, DM and its options, `idaios-update`, VERSION, SHUT -POWEROFF, ASIDE, WIN and running inside Windows are all extensions of Aegis.
