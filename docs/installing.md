# Installing IdaiOS: the details

The [README](../README.md) has the short version. All of this is about IdaiOS
itself, so none of it was in Aegis.

## What it needs

A 64-bit computer with Ubuntu 24.04 or 26.04, and a screen of 1280x720 or larger unless you
install with `--headless`. An ordinary Wi-Fi or cable network is enough.

| To use | Computer | Memory | Free disk | Basis |
|---|---|---|---|---|
| A node without a screen | Raspberry Pi 3 or newer, or a 64-bit PC | 1 GB | 1 GB | Measured, plus room |
| IdaiOS with its screen | Raspberry Pi 4, CM4 or newer, or a PC of the last ten years | 2 GB | 2 GB | Measured, plus room |
| Also a web browser and desktop programs (extension) | The same | 4 GB, better 8 GB | 5 GB | Estimate |
| IdaiOS inside Windows (extension) | A PC with Windows 10 or 11 | 8 GB, better 16 GB | 10 GB | Estimate |
| A language model on the node (extension) | NVIDIA Jetson Orin Nano Super | 8 GB | 15 GB, on an SSD | Memory measured, disk estimated |

"Free disk" is what should be free with Ubuntu already there. For a Raspberry Pi, a 16 GB card holds
Ubuntu, IdaiOS and your files. A node that keeps the nightly backups of another (extension) needs
room for several copies of that home directory as well.

It has run on a uConsole with a CM4, a Jetson Orin Nano Super and a Windows 11 laptop. The other
computers in the table have not been tried.

### What was measured

Version 0.26.0 on fresh installations of Ubuntu Server, on a simulated 64-bit PC, in December 2026.
A Raspberry Pi has a different processor, so expect somewhat different figures there.

| | Without a screen | With a screen |
|---|---|---|
| Disk that IdaiOS adds, Ubuntu 26.04 | 0.2 GB | 0.8 GB |
| Disk that IdaiOS adds, Ubuntu 24.04 | 0.2 GB | 0.6 GB |
| More disk while installing, until `sudo apt clean` | 0.1 to 0.2 GB | 0.2 to 0.3 GB |
| Memory in use by the whole system, Ubuntu 26.04 | 0.33 GB | 0.42 GB |

* Ubuntu Server 26.04 alone also used 0.33 GB of memory: without a screen, IdaiOS runs almost nothing
  until you use it.
* The memory with a screen is at the login prompt, at 1280x720. Each shell window adds about 16 MB.
* Ubuntu Server's own image for the Raspberry Pi takes about 3.1 GB on the card before IdaiOS.
* `--apps` adds very little by itself. The browser is the large part, on disk and in memory, and
  it could not be measured. Its row is an estimate.
* The language model used 3.9 GB of memory in our test. It is a download of about 2 GB, and the rest
  of the 15 GB is an estimate for Ollama and room.
* Windows gives WSL up to half of the PC's memory, which is why that row asks for more.

### A PC with Linux

A PC with Ubuntu is supported, though so far only a Jetson, a uConsole and Ubuntu inside Windows have
been tried. IdaiOS can take the whole computer, or stay beside Ubuntu's desktop (see below). The likeliest
trouble is an NVIDIA graphics card: IdaiOS draws without a desktop, and that depends on the driver.
A garbled screen has a cure (see NVIDIA Jetson, below).
If the screen stays black there, install with `--keep-desktop` and run `dm` in a window.
Other kinds of Linux are not supported, because the installer uses Ubuntu's packages.

### A Mac

IdaiOS does not run on macOS, and no Mac has been tried. What may work:

* **Ubuntu in a virtual machine**, such as [UTM](https://getutm.app), which is free. On a Mac with
  an Apple processor, use the ARM version of Ubuntu. Allow 8 GB of memory in the Mac, better 16 GB, and 20 GB of
  disk (estimates). A full Ubuntu desktop asks for 6 GB of memory by itself.
  * **IdaiOS's own full screen will probably stay black.** It did in our test with QEMU, the
    program that UTM is built on: IdaiOS started, but the virtual graphics card refused its picture.
  * So use Ubuntu with a desktop, install with `--keep-desktop`, and run `dm` in a window. Or
    install with `--headless` and use the node from others or with `aegis`.
  * Other nodes may not reach it until you change the virtual machine's network from *shared* to
    *bridged*.
* **Ubuntu on an older Mac with an Intel processor**, in place of macOS. It is then a PC with Ubuntu,
  but its Wi-Fi often needs an extra driver.

## Options of the installer

| Option | What it does |
|---|---|
| `--node-id 7ffa` | The node's ID. Without it, the installer takes it from a host name like `node-7ffa`, or asks. |
| `--headless` | No screen: the shell and the network only. |
| `--apps` | Also sets up the borrowed screen for a web browser and other desktop programs. |
| `--chromium` | Installs Chromium, which `BROWSE` (extension) needs to show web pages that need JavaScript. It takes about 1.1 GB of disk. |
| `--no-chromium` | Leaves Chromium out, without asking. It doesn't take out one that is there. |
| `--keep-desktop` | Goes on starting the machine to its desktop; `dm` then runs in a window. |
| `--no-autologin` | Leaves the console's login alone. |
| `--no-network` | Leaves the node out of the network: no ssh server, no `//` names. |
| `--no-print` | Leaves out printing: no CUPS. |
| `--no-ask` | Leaves out the two Python packages that ASK needs. |
| `--uninstall` | Undoes the automatic login, the start of `dm` and the commands. |

`./install/install.sh --help` lists the rest. You can run it again at any time.

## Chromium, for BROWSE (extension)

`CV` shows most web pages by itself. `BROWSE` is for those that need JavaScript, and has Chromium or
Google Chrome run them out of sight. Both commands are extensions of Aegis.

On a node with a screen and no such browser, the installer asks whether to add Chromium. The answer is no
unless you say yes, and it is asked only once. To add it later:

```sh
cd ~/idaios
./install/install.sh --chromium
```

* **Disk:** about 1.1 GB, and as much to download, measured on a PC in December 2026 and much the same
  for ARM by the sizes in the Snap Store. Chromium itself is 0.2 GB. The rest is the libraries that it brings along, which
  other snaps can share. An update keeps the version before it as well, so leave room for 2 GB.
* **It comes from Ubuntu's Snap Store**, as a snap, which keeps itself up to date.
  `sudo snap remove --purge chromium` takes it out again.
* **Pages in files:** Ubuntu lets this Chromium read only what is in your home on the same node, and no
  hidden files. For a page elsewhere, or if your home is on another node, use `CV`.
* **Google Chrome** does as well, and reads any file, if you would rather have that. Install it yourself, and the installer
  doesn't ask.
* **Memory and speed:** Chromium runs only while `BROWSE` fetches a page. Expect it to be slow on a uConsole
  or a Raspberry Pi 4 or older. It hasn't been tried on any of them, nor on a Jetson.
* **With `--apps`** it is also the browser for the borrowed screen, so Firefox isn't installed. Type `chromium`
  there in place of `firefox`.
* **Not needed** on a node without a screen, or on a Windows PC, where the Chrome or Edge of Windows does it.

## What it changes on the machine

* Installs Ubuntu packages, and a Python environment in `.venv` in the IdaiOS folder.
* On a node with a screen, logs its owner in on the first console without a
  password and starts `dm`, which asks for one. It draws through SDL's kmsdrm
  driver, with no X or Wayland. **After `SHUT` the Linux prompt is open to whoever
  is at the keyboard**; use `--no-autologin` if that matters where the machine stands.
* If the machine started to a desktop, it starts to the console from now on.
* Turns on an ssh server and mDNS, unless you say `--no-network`.
* Gives the node an address on any Ethernet cable that is plugged in, now or later, which works without a
  router (extension; `HELP WIRE`). Cable settings with a fixed address that you made yourself are left alone.
* Writes the node's ID to `/etc/idaios/node.conf`, and makes `/user`, `/local_user`
  and `/net`.
* Adds a timer that looks every quarter of an hour whether a nightly backup is due. There is none
  until you set it up with `BACKUP -ON`. The timer also clears away what you deleted more than 30 days ago,
  which IdaiOS keeps until then (extension; `HELP RBAK`).
* Adds a service that starts with the machine, sends mail that was still waiting for another
  node, and ends (`HELP MAIL`).
* Adds Ubuntu's printing system, CUPS, for `prf`. Only the machine itself can use its queues; other
  nodes reach them over ssh (`HELP PRF`).
* On a node with a screen, adds a udev rule that lets the `video` group turn the light behind
  a built-in panel off, for the screen timeout (`HELP SCRTO`).
* If there is a desktop, adds a sudo rule that lets the owner switch between it and
  IdaiOS without a password. `--apps` adds one that shows and hides the borrowed screen.

## A machine with a desktop

The desktop is still there: the DM command `ASIDE` closes IdaiOS and brings it
up. The IdaiOS icon among the desktop's applications logs you out and comes
back. Neither needs a restart (`HELP ASIDE`).

## A language model on a node

`install/local-model.sh` sets a node up to run a model of its own for `ask -model local`,
which any node can then use. It installs [Ollama](https://ollama.com) with Ollama's own
installer, writes `/etc/systemd/system/ollama.service.d/idaios.conf`, which stops Ollama from
keeping gigabytes of old prompts in memory, and fetches the model, IBM's Granite 4.1
(`granite4.1:3b`, about 2 GB). It is meant for a node with a
GPU, such as an NVIDIA Jetson. `--uninstall` takes the setting out again. `HELP LOCAL` has the rest.

## Updating

`VERSION` shows which version you have. `idaios-update` pulls its latest fixes,
`idaios-update latest` moves to the newest finished version, `idaios-update 0.30` to that one,
and `idaios-update -list` lists them. Then `SHUT`, and type `dm`.

To rename or move the IdaiOS folder, `SHUT` first, move it, and run `install/install.sh` from its new
place once. That points the commands, the services and the Python environment there. Your
settings, keys and node ID are kept elsewhere and stay as they are.

For developers: a version is found by the `__version__` it carries, on `main`, on a tag such as
`v0.30` or on a branch, so give new work a new number there, in `pyproject.toml` and in `VERSIONS`.
`latest` looks only at `main` and the tags. To try work that is still on a branch of its own, ask for
its number.

## NVIDIA Jetson

NVIDIA graphics keep a picture in tiles instead of rows, and the program has to say so when it
shows one. The SDL library in Ubuntu 24.04 (2.30.0), which JetPack 7 is built on, doesn't, and the screen
is then garbled: squashed strips, with nothing readable. So with NVIDIA graphics the installer adds the
`pygame-ce` package, which brings SDL 2.32 or later, to the Python environment in `.venv`, unless
Ubuntu's is new enough. Without it, `dm` on the console says so and doesn't start.

The installer looks at this each time it runs, so run it once more after you add an NVIDIA card. To get
the package by hand, run `.venv/bin/pip install pygame-ce` in the IdaiOS folder.

On a Jetson Orin Nano Super with JetPack 7.2.1 the newer SDL cured the picture. Other NVIDIA graphics
haven't been tried.

### Getting out of a screen you can't read

After a restart the screen shows the log-in prompt, and `SHUT` works only after you log in. From another
node you can see what you type:

```
crp -on 32d8
pkill -f bin/dm
```

That ends `dm`, and the machine's own screen goes back to the Linux prompt. If somebody was logged in,
their programs end, and pads they hadn't saved are kept in `~/user_data/dm/recover`. From a machine
without IdaiOS, use `ssh` instead of `crp`.

With only the machine's own keyboard, type blind:

1. Press Ctrl+U, then Return, and wait 5 seconds. That clears whatever was typed before.
2. Type your user name and press Return, then your password and Return. Wait 5 seconds.
3. Type `shut` and press Return.

Then run `install/install.sh`, and type `dm`.

## ClockworkPi uConsole

The function keys F1 to F12 are Fn+1 ... Fn+0, Fn+- and Fn+= on the stock keyboard
firmware.

Its panel is portrait (720x1280) underneath and the console turns it with
`fbcon=rotate:1`. `dm` follows that setting, or turns any portrait full screen to
landscape. If the picture comes out upside down, set `IDAIOS_ROTATE=270` (or
`dm --rotate 270`).

On a small full screen like this it draws the 6x10 font with doubled pixels (about
100 columns by 27 lines); `SCALE 1` on the DM line gives the full 1280x720 if you
want it. With an HDMI monitor plugged in, `dm` uses the monitor instead, upright and
at full size (`--display panel` or `IDAIOS_DISPLAY=panel` keeps it on the uConsole).

## Windows

IdaiOS runs in WSL, the Ubuntu that Windows can run beside its own programs. Windows stays as
it is. All of this is an extension of Aegis. You need Windows 10 version 2004 or later, or
Windows 11.

### 1. An Ubuntu of its own

Give IdaiOS an Ubuntu of its own, called IdaiOS, and it stays out of the way of any other that
you have. In PowerShell:

```powershell
wsl --install Ubuntu-26.04 --name IdaiOS
```

Ubuntu asks for a user name and a password for itself. Use the **same user name as on your other
nodes**, so that `/user/<name>` and `crp` fit together. Later, `wsl -d IdaiOS` opens it. `wsl -l -v`
lists what you have. If Windows doesn't know `--name`, `wsl --update` brings a newer WSL.

*Undo:* `wsl --unregister IdaiOS` removes that Ubuntu **with every file in it**, and no other.

### 2. IdaiOS

In Ubuntu, the same as on any node:

```sh
sudo apt install git
git clone https://github.com/grantcv1/idaios.git ~/idaios
cd ~/idaios
./install/install.sh --node-id 4e0
```

**IdaiOS Display Manager** is then in the Windows Start menu, and you can pin it to the taskbar.
The entry that is only called IdaiOS is WSL's own and opens a Linux terminal. `dm` does the same
from there. IdaiOS takes the whole screen; `dm --window` opens it in a window instead. The
installer changes no Windows setting: WSL itself puts Ubuntu's programs in the Start menu.

* The text is drawn at double size on a laptop's fine screen. `SCALE` and `FONT` on the DM line
  change that, and it is remembered for each screen size.
* If a title bar or the taskbar still shows, `IDAIOS_FULLSCREEN=ask dm` in an Ubuntu window tries
  the other way of taking the screen.
* If nothing appears, `~/user_data/dm/messages` in Ubuntu says why.
* The Windows key, Alt+Tab and Alt+F4 belong to Windows.
* Windows's C: drive is `/windows` (extension), so your documents are in
  `/windows/Users/<name>/Documents`. The installer also makes a link of that
  name, for Linux programs; `mtvol d: /data` names another drive. Linux's own name, `/mnt/c`, works as well.

*Undo:* `./install/install.sh --uninstall`.

### 3. The network

From the PC you can reach the other nodes at once. WSL has a private network of its own, so give an
address: `ctnode node_7ffa -at 192.168.1.20`. A cable in the PC, or in an adapter on its USB, works
without any setting in Windows. `wire` shows if it is used (extension).

The others reach the PC as well, also without any setting in Windows (extension). Windows lets nobody
in to Ubuntu, so the PC calls each node it knows, over ssh, and they come back through that call. It
takes up to a minute after IdaiOS has opened. Both ends need IdaiOS 0.37 or later, and on the PC the
installer has to have run once since: it sets up the service `idaios-doors`, which makes the calls.
*To turn it off:* `sudo systemctl disable --now idaios-doors`, and it stays off after an update.

Join the PC to the network by typing `ctnode` on the PC, not on the other node, which can't find it yet.

If the first `ctnode` of a new network is typed on the PC, your home (`/user/<name>`) is on the PC, where
the others reach it only while the PC is on. Move it to a node that is always on:
`chhdir //node_7ffa/local_user/<name>`.

The PC is there for the others **while IdaiOS is open**: Windows stops Ubuntu soon after its last
window closes, and a sleeping PC doesn't answer. If Windows has an ssh server of its own, or another Ubuntu in WSL
does, it holds the same port 22, and one of the two has to move.

The manual, [Getting Started](getting-started.pdf), has a list of what else is different inside Windows:
"Quirks of WSL", in Appendix A.
