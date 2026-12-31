#!/usr/bin/env bash
# IdaiOS installer.  Run it from the cloned repository:
#
#     git clone https://github.com/grantcv1/idaios.git ~/idaios
#     cd ~/idaios && ./install/install.sh            # a node with a screen
#     cd ~/idaios && ./install/install.sh --headless # a node with no screen
#
# A screen install makes the first console log its owner in automatically and
# start IdaiOS (the `dm` command).  SHUT inside IdaiOS returns to that Linux
# shell; type `dm` to go back.  A headless install sets up the Aegis shell
# (`aegis`), the node's identity and the Domain network only.
#
# Options:
#   --headless       no screen: Aegis shell only, no pygame, no autologin
#   --node-id HEX    this node's hex ID, e.g. 7ffa (default: from a host name
#                    like node-7ffa, otherwise you are asked)
#   --user NAME      the node's owner (default: whoever ran sudo)
#   --no-autologin   install everything but leave the console login alone
#   --set-hostname   also rename the machine node-<id>
#   --no-network     leave out the Domain network (no ssh server, no // names)
#   --no-print     leave out printing (no CUPS, so PRF prints nothing from here)
#   --no-ask         leave out what ASK and the MCP server need (two Python packages)
#   --no-man-pages   leave a minimized Ubuntu without its manual pages
#   --apps           set up the borrowed screen for desktop programs (firefox and
#                    others typed in a shell), and Firefox if there is no browser;
#                    later installs keep it, --no-apps takes it out again
#   --chromium       install Chromium, which BROWSE needs to run a page's JavaScript
#                    (about 1.1 GB of disk).  Without this or --no-chromium you are
#                    asked, once, if the node has a screen and no such browser
#   --keep-desktop   on a machine that boots to a desktop, keep doing so (IdaiOS
#                    then runs only in a window; by default the machine is
#                    switched to boot to the console, and --uninstall undoes it)
#   --uninstall      undo the autologin, profile hook and commands
#
# In WSL (Ubuntu inside Windows) it leaves the login alone and puts IdaiOS in the
# Windows Start menu instead.  It changes no setting of Windows itself.
set -euo pipefail

DN_HOME="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ORIG_ARGS=("$@")
APPS="" CHROMIUM="" ASK=1 PRINT=1 KEEP_DESKTOP=0 NETWORK=1 MAN_PAGES=1 HEADLESS=0 AUTOLOGIN=1 SET_HOSTNAME=0 UNINSTALL=0 NODE_ID="" OWNER=""

while [ $# -gt 0 ]; do
    case "$1" in
        --headless) HEADLESS=1; AUTOLOGIN=0 ;;
        --node-id) NODE_ID="${2:?--node-id needs a value}"; shift ;;
        --user) OWNER="${2:?--user needs a value}"; shift ;;
        --no-autologin) AUTOLOGIN=0 ;;
        --set-hostname) SET_HOSTNAME=1 ;;
        --apps) APPS=1 ;;
        --no-apps) APPS=0 ;;
        --chromium) CHROMIUM=1 ;;
        --no-chromium) CHROMIUM=0 ;;
        --no-network) NETWORK=0 ;;
        --no-print) PRINT=0 ;;
        --no-ask) ASK=0 ;;
        --no-man-pages) MAN_PAGES=0 ;;
        --keep-desktop) KEEP_DESKTOP=1 ;;
        --uninstall) UNINSTALL=1 ;;
        -h|--help) sed -n '2,/^set -e/p' "$0" | sed 's/^# \{0,1\}//; /^set -e/d'; exit 0 ;;
        *) echo "install.sh: unknown option $1 (try --help)" >&2; exit 2 ;;
    esac
    shift
done

# At home on another node, ~/idaios is that node's, and root can't even read it.
case "$(cd "$DN_HOME" && pwd -P)" in
    /net/node-*)
        there="$(cd "$DN_HOME" && pwd -P)"; there="${there#/net/node-}"
        own="$(readlink /usr/local/bin/dm || readlink /usr/local/bin/aegis || true)"
        echo "install.sh: this copy of IdaiOS is on //node_${there%%/*}, and an installer sets up only the" >&2
        echo "  node it is on.  Nothing has been changed.  This node's own is" >&2
        if [ -n "$own" ]; then
            echo "    ${own%/.venv/*}/install/install.sh" >&2
        else
            echo "    in the folder that you cloned IdaiOS to here" >&2
        fi
        exit 1 ;;
esac

if [ "$(id -u)" -ne 0 ]; then
    exec sudo "$0" "${ORIG_ARGS[@]}" --user "${OWNER:-$USER}"
fi

WSL=0
if grep -qi microsoft /proc/sys/kernel/osrelease; then
    WSL=1 AUTOLOGIN=0
    if [ $UNINSTALL = 0 ] && [ ! -d /run/systemd/system ]; then
        cat >&2 <<'HOW'
install.sh: this Ubuntu runs without systemd, which the ssh server and others need.
  Put these two lines in /etc/wsl.conf:
    [boot]
    systemd=true
  Then type  wsl --shutdown  in PowerShell (it stops everything that runs in WSL),
  open Ubuntu again, and run install.sh again.  Nothing has been changed yet.
HOW
        exit 1
    fi
fi

OWNER="${OWNER:-${SUDO_USER:-}}"
if [ -z "$OWNER" ] || [ "$OWNER" = root ]; then
    echo "install.sh: say whose node this is with --user NAME (not root)" >&2
    exit 2
fi
OWNER_HOME="$(getent passwd "$OWNER" | cut -d: -f6)"
VENV="$DN_HOME/.venv"
DROPIN=/etc/systemd/system/getty@tty1.service.d/idaios-autologin.conf
QUIET=/etc/sysctl.d/90-idaios-quiet-console.conf
LIGHT=/etc/udev/rules.d/90-idaios-backlight.rules
AVAHI=/etc/avahi/services/idaios.service
SUDOERS=/etc/sudoers.d/idaios-switch
APP_SUDOERS=/etc/sudoers.d/idaios-app
APP_UNIT=/etc/systemd/system/idaios-app.service
APP_ROOT=/usr/local/sbin/idaios-app-root
MAIL_UNIT=/etc/systemd/system/idaios-mail.service
DOORS_UNIT=/etc/systemd/system/idaios-doors.service
BACKUP_UNIT=/etc/systemd/system/idaios-backup
PROFILE="$OWNER_HOME/.profile"
[ -f "$OWNER_HOME/.bash_profile" ] && PROFILE="$OWNER_HOME/.bash_profile"

say() { printf '\n== %s\n' "$*"; }

remove_profile_hook() {
    [ -f "$PROFILE" ] || return 0
    sed -i '/# >>> IdaiOS >>>/I,/# <<< IdaiOS <<</Id' "$PROFILE"
}

remove_switch() {
    rm -f "$SUDOERS" /usr/local/bin/idaios-switch /usr/local/sbin/idaios-switch-root \
        /usr/local/share/applications/idaios.desktop /usr/local/share/idaios/idaios.svg \
        /usr/local/share/idaios/idaios.png
}

remove_mail() {
    [ ! -f "$MAIL_UNIT" ] || systemctl disable -q --now idaios-mail.service 2>/dev/null || true
    rm -f "$MAIL_UNIT"
}

remove_doors() {
    [ ! -f "$DOORS_UNIT" ] || systemctl disable -q --now idaios-doors.service 2>/dev/null || true
    rm -f "$DOORS_UNIT"
}

remove_backup() {
    [ ! -f "$BACKUP_UNIT.timer" ] || systemctl disable -q --now idaios-backup.timer 2>/dev/null || true
    rm -f "$BACKUP_UNIT.timer" "$BACKUP_UNIT.service"
}

remove_apps() {
    [ -f "$APP_UNIT" ] && systemctl stop idaios-app.service 2>/dev/null || true
    rm -f "$APP_SUDOERS" "$APP_UNIT" "$APP_ROOT"
}

if [ $UNINSTALL = 1 ]; then
    say "Removing IdaiOS autologin, profile hook and commands"
    rm -f "$DROPIN" /usr/local/bin/dm /usr/local/bin/aegis /usr/local/bin/idaios-update /usr/local/bin/idaios-mcp
    rm -f "$AVAHI" "$LIGHT"
    "$DN_HOME/install/wire.sh" off
    remove_switch
    remove_apps
    remove_mail
    remove_doors
    remove_backup
    if [ -f "$QUIET" ]; then
        rm -f "$QUIET"
        sysctl -q --system >/dev/null 2>&1 || true   # back to the system's own console log level
    fi
    remove_profile_hook
    if [ -f /etc/idaios/previous-default-target ]; then
        prev="$(cat /etc/idaios/previous-default-target)"
        echo "Booting to $prev again, as before IdaiOS was installed."
        systemctl set-default "$prev" || true
        rm -f /etc/idaios/previous-default-target
    fi
    systemctl daemon-reload || true
    echo "Done.  $DN_HOME and /etc/idaios are left in place; delete them by hand if you want."
    exit 0
fi

# ---------------------------------------------------------------- node ID
if [ -z "$NODE_ID" ]; then
    if [ -f /etc/idaios/node.conf ]; then
        NODE_ID="$(sed -n 's/^id *= *//p' /etc/idaios/node.conf | head -1)"
    fi
fi
if [ -z "$NODE_ID" ]; then
    case "$(hostname)" in node-*) NODE_ID="${HOSTNAME#node-}" ;; esac
fi
if [ -z "$NODE_ID" ]; then
    read -r -p "Node ID for this machine (hex, e.g. 4e0 or 7ffa): " NODE_ID
fi
NODE_ID="$(echo "$NODE_ID" | tr 'A-F' 'a-f' | sed 's/^node[-_]//; s/^0*\(.\)/\1/')"
if ! echo "$NODE_ID" | grep -Eq '^[0-9a-f]{1,8}$'; then
    echo "install.sh: \"$NODE_ID\" is not a hex node ID" >&2
    exit 2
fi

# ---------------------------------------------------------------- a browser for BROWSE
# An answer is kept, so that a later install doesn't ask again.  Chrome or Edge of
# Windows does the work on a PC, and a node without a screen has no window for a page.
CHROMIUM_ANSWER=/etc/idaios/chromium
has_browser() {
    local name
    for name in google-chrome google-chrome-stable chromium chromium-browser microsoft-edge; do
        ! PATH="$PATH:/snap/bin" command -v "$name" >/dev/null || return 0
    done
    return 1
}
if [ $HEADLESS = 1 ] || [ $WSL = 1 ]; then
    [ "$CHROMIUM" != 1 ] || echo "install.sh: --chromium is for a node with a screen of its own; left out" >&2
    CHROMIUM=0
elif has_browser; then
    CHROMIUM=0
else
    if [ -z "$CHROMIUM" ] && [ ! -f "$CHROMIUM_ANSWER" ] && [ -t 0 ]; then
        echo "BROWSE, on the DM line, shows web pages that need JavaScript.  It needs Chromium, a web"
        echo "browser that takes about 1.1 GB of disk.  Everything else works without it."
        read -r -p "Install Chromium? [y/N] " REPLY || REPLY=""
        case "$REPLY" in [Yy]*) CHROMIUM=1 ;; *) CHROMIUM=0 ;; esac
    fi
    if [ "$CHROMIUM" = 0 ]; then mkdir -p /etc/idaios; echo no > "$CHROMIUM_ANSWER"; fi
    CHROMIUM="${CHROMIUM:-0}"
fi

# ---------------------------------------------------------------- packages
say "Installing packages"
export DEBIAN_FRONTEND=noninteractive
PKGS="python3 python3-venv"
[ $HEADLESS = 0 ] && PKGS="$PKGS python3-pygame poppler-utils librsvg2-bin cmark-gfm asciidoctor"     # for CV: PDFs, SVG files, Markdown, AsciiDoc
# What --apps set up before stays, unless --no-apps says otherwise.
if [ -z "$APPS" ]; then if [ -f "$APP_UNIT" ]; then APPS=1; else APPS=0; fi; fi
[ $HEADLESS = 1 ] || [ $WSL = 1 ] && APPS=0        # in WSL desktop programs have windows of their own
[ $APPS = 1 ] && PKGS="$PKGS kbd dbus-user-session"
[ $NETWORK = 1 ] && PKGS="$PKGS openssh-server openssh-client sshfs avahi-daemon avahi-utils iputils-ping"
apt-get update -qq
# shellcheck disable=SC2086
apt-get install -y -qq $PKGS

# Printing: CUPS finds network printers by itself, through avahi, and only this
# machine can use its queues.  cups-browsed, which would add a second queue for
# each printer, is only recommended, so it is left out (and left alone if there).
if [ $PRINT = 1 ]; then
    say "Installing printing (PRF)"
    if apt-get install -y -qq --no-install-recommends cups cups-client cups-bsd cups-filters avahi-daemon libnss-mdns; then
        systemctl enable --now cups >/dev/null 2>&1 || true
    else
        echo "install.sh: printing did not install, so PRF won't print from here; run install.sh again to retry" >&2
    fi
fi

# Ubuntu Server images are often "minimized": man and the manual pages are
# stripped.  HELP falls back to man pages, so put them back.
if [ $MAN_PAGES = 1 ]; then
    if [ -f /etc/dpkg/dpkg.cfg.d/excludes ] && grep -q '/usr/share/man' /etc/dpkg/dpkg.cfg.d/excludes; then
        say "Restoring manual pages (this image was minimized; it takes a while)"
        apt-get install -y -qq unminimize >/dev/null 2>&1 || true
        if command -v unminimize >/dev/null; then
            yes | unminimize >/dev/null || echo "install.sh: unminimize did not finish; manual pages may be missing" >&2
        fi
    fi
    apt-get install -y -qq man-db manpages
fi

# Before the borrowed screen, which can use it too and then needs no Firefox.
CHROMIUM_NOTE=""
if [ "$CHROMIUM" = 1 ]; then
    say "Installing Chromium for BROWSE (this takes a while)"
    # Ubuntu has it only as a snap, which needs the user's own D-Bus to start.
    if apt-get install -y -qq snapd dbus-user-session && snap wait system seed.loaded && snap install chromium; then
        rm -f "$CHROMIUM_ANSWER"
        CHROMIUM_NOTE="BROWSE, on the DM line, shows web pages that need JavaScript: HELP BROWSE."
    else
        CHROMIUM_NOTE="Chromium did not install, so BROWSE won't work yet.  To retry: install.sh --chromium"
    fi
fi

if [ $APPS = 1 ]; then
    # Sway without the wallpaper, menus and terminal it recommends.
    say "Installing the borrowed screen for desktop programs"
    apt-get install -y -qq --no-install-recommends sway swayidle wl-clipboard
    if ! sudo -u "$OWNER" env "PATH=$PATH:/snap/bin" sh -c \
        'command -v firefox || command -v chromium || command -v chromium-browser || command -v epiphany' >/dev/null; then
        echo "There is no web browser yet; installing Firefox (this takes a while)."
        apt-get install -y -qq firefox || echo "install.sh: Firefox did not install; try: sudo apt install firefox" >&2
    fi
fi

say "Setting up Python in $VENV"
# Its programs hold the folder's full name, so after the folder was renamed or
# moved it has to be made again.
if [ -f "$VENV/bin/pip" ] && ! grep -qF "$VENV/bin/" "$VENV/bin/pip"; then
    echo "The IdaiOS folder has moved, so this is made afresh."
    rm -rf "$VENV"
fi
sudo -u "$OWNER" python3 -m venv --system-site-packages "$VENV"
# An install that was cut short can leave an empty record of an old version.
# pip can't read it or take it out, and warns about it every time.
for record in "$VENV"/lib/python3*/site-packages/idaios-*.dist-info; do
    [ ! -d "$record" ] || grep -qs '^Name: ' "$record/METADATA" || rm -rf "$record"
done
sudo -u "$OWNER" "$VENV/bin/pip" install -q --no-deps -e "$DN_HOME"
# NVIDIA graphics need an SDL that says how the picture lies in memory, or the
# screen is garbled.  Ubuntu 24.04's (2.30.0) doesn't; pygame-ce brings its own.
SCREEN_NOTE=""
if [ $HEADLESS = 0 ] && { [ -d /sys/module/nvidia_drm ] || [ -e /etc/nv_tegra_release ]; } &&
   ! sudo -u "$OWNER" env PYGAME_HIDE_SUPPORT_PROMPT=1 "$VENV/bin/python" -W ignore -c \
       'import pygame, sys; sys.exit(tuple(pygame.get_sdl_version()) < (2, 32, 0))'; then
    say "Fetching a newer SDL for NVIDIA graphics"
    sudo -u "$OWNER" "$VENV/bin/pip" install -q "pygame-ce>=2.5.6" ||
        SCREEN_NOTE="The screen won't work yet: pygame-ce, which NVIDIA graphics need, could not be fetched.  Run install.sh again to retry."
fi
ln -sf "$VENV/bin/dm" /usr/local/bin/dm
ln -sf "$VENV/bin/aegis" /usr/local/bin/aegis
# ASK and the MCP server need their makers' Python packages.  The rest of
# IdaiOS works without them, so a node that can't fetch them is still installed.
ASK_NOTE=""
if [ $ASK = 1 ]; then
    say "Fetching what ASK and the MCP server need"
    if sudo -u "$OWNER" "$VENV/bin/pip" install -q -e "$DN_HOME[ask]"; then
        ln -sf "$VENV/bin/idaios-mcp" /usr/local/bin/idaios-mcp
        ASK_NOTE="ASK asks Claude a question.  It needs an API key first: HELP ASK has the steps."
    else
        ASK_NOTE="ASK and the MCP server are not set up: their packages could not be fetched.  Run install.sh again to retry."
    fi
else
    rm -f /usr/local/bin/idaios-mcp
fi
install -o root -g root -m 755 "$DN_HOME/install/update.sh" /usr/local/bin/idaios-update

# ---------------------------------------------------------------- identity
say "This node is //node_$NODE_ID"
mkdir -p /etc/idaios
cat > /etc/idaios/node.conf <<CONF
# IdaiOS node identity (written by install.sh)
id = $NODE_ID
CONF
if [ ! -f /etc/idaios/nodes ]; then
    cat > /etc/idaios/nodes <<'CONF'
# IdaiOS node catalogue: one node per line
#   <hex id>  <host name>  [model]
# e.g.
#   4e0   node-4e0   Pi 5
#   7ffa  node-7ffa  uConsole
CONF
fi
if [ $SET_HOSTNAME = 1 ]; then
    hostnamectl set-hostname "node-$NODE_ID"
    sed -i "s/^127\.0\.1\.1.*/127.0.1.1\tnode-$NODE_ID/" /etc/hosts
fi

# ---------------------------------------------------------------- network
# Nodes find each other by mDNS and talk over ssh; the owner's own keys and
# list of nodes are made by CTNODE, not here.
NETWORK_NOTE=""
if [ $NETWORK = 1 ]; then
    say "Joining the Domain network"
    install -d -o "$OWNER" -m 755 /net /user          # other nodes' files; home directories by name
    [ -e "/user/$OWNER" ] || [ -L "/user/$OWNER" ] || ln -s "$OWNER_HOME" "/user/$OWNER"
    chown -h "$OWNER": "/user/$OWNER"
    [ -e /local_user ] || [ -L /local_user ] || ln -s /home /local_user      # so that Linux programs know it too
    mkdir -p "$(dirname "$AVAHI")"
    sed "s/@ID@/$NODE_ID/" "$DN_HOME/install/idaios.service.in" > "$AVAHI"
    chmod 644 "$AVAHI"
    systemctl enable --now avahi-daemon >/dev/null 2>&1 || true
    if ! systemctl is-active -q ssh.socket && ! systemctl is-active -q ssh.service; then
        systemctl enable --now ssh >/dev/null 2>&1 || systemctl enable --now ssh.socket >/dev/null 2>&1 || true
    fi
    sed "s|@OWNER@|$OWNER|; s|@AEGIS@|$VENV/bin/aegis|" "$DN_HOME/install/idaios-mail.service.in" > "$MAIL_UNIT"
    chmod 644 "$MAIL_UNIT"
    systemctl daemon-reload || true
    systemctl enable -q idaios-mail.service || true          # mail that waits is sent after a restart too
    WIRE="$(cd "$DN_HOME" && "$VENV/bin/python" -c 'import sys; from idaios.net import wire; print(wire.address(sys.argv[1]))' "$NODE_ID")"
    if [ $WSL = 0 ]; then
        "$DN_HOME/install/wire.sh" on "$WIRE" || echo "install.sh: the cable is not set up; run install.sh again to retry" >&2
    fi
    # Windows lets nobody in to Ubuntu, so a PC calls the other nodes instead.
    # Whoever turned that off (systemctl disable) has it stay off.
    if [ $WSL = 1 ]; then
        DOORS=on
        [ ! -f "$DOORS_UNIT" ] || systemctl is-enabled -q idaios-doors.service || DOORS=off
        sed "s|@OWNER@|$OWNER|; s|@AEGIS@|$VENV/bin/aegis|" "$DN_HOME/install/idaios-doors.service.in" > "$DOORS_UNIT"
        chmod 644 "$DOORS_UNIT"
        systemctl daemon-reload || true
        if [ $DOORS = on ]; then
            systemctl enable -q idaios-doors.service || true
            systemctl restart idaios-doors.service || true
        fi
    fi
    CODE="$(sudo -u "$OWNER" -H "$VENV/bin/aegis" -c "lcnode -me")" || CODE="LCNODE -ME will show this node's network code."
    NETWORK_NOTE="$CODE
This node now has an ssh server, so $OWNER can log in to it over the network.
To add another node, type CTNODE node_<its id> in an Aegis shell on either one.
With a cable to a switch it is $WIRE there, also without a router: HELP WIRE."
    if [ $WSL = 1 ] && [ "$(wslinfo --networking-mode 2>/dev/null)" != mirrored ]; then
        NETWORK_NOTE="$CODE
From here you can reach the other nodes: CTNODE node_<its id> -AT <its address>.
Within a minute or so they can reach this PC too, while IdaiOS is open here.
Those nodes need IdaiOS 0.37 or later for that.  Windows is not changed."
    fi
    if command -v ufw >/dev/null && ufw status 2>/dev/null | grep -q '^Status: active'; then
        NETWORK_NOTE="$NETWORK_NOTE
This machine's firewall is on.  Let the other nodes in:
  sudo ufw allow ssh; sudo ufw allow 5353/udp"
    fi
else
    rm -f "$AVAHI"
    "$DN_HOME/install/wire.sh" off
    remove_mail
    remove_doors
fi

# ---------------------------------------------------------------- backup
# A timer that looks whether a backup is due.  It does nothing until the owner
# sets one up with BACKUP -ON.
sed "s|@OWNER@|$OWNER|; s|@AEGIS@|$VENV/bin/aegis|" "$DN_HOME/install/idaios-backup.service.in" > "$BACKUP_UNIT.service"
cat "$DN_HOME/install/idaios-backup.timer" > "$BACKUP_UNIT.timer"
chmod 644 "$BACKUP_UNIT.service" "$BACKUP_UNIT.timer"
systemctl daemon-reload || true
systemctl enable -q --now idaios-backup.timer || true

# ---------------------------------------------------------------- screen
if [ $HEADLESS = 0 ]; then
    say "Letting $OWNER draw on the console (video, input and render groups)"
    for g in video input render; do
        getent group "$g" >/dev/null && usermod -aG "$g" "$OWNER"
    done
fi

if [ $HEADLESS = 0 ] && [ $WSL = 0 ]; then
    # Only root may switch the light behind a built-in panel.  The screen
    # timeout (SCRTO) turns it off, so let the video group do that much.
    say "Letting $OWNER turn the panel's light off (SCRTO)"
    mkdir -p "$(dirname "$LIGHT")"
    cat > "$LIGHT" <<'CONF'
# IdaiOS: SCRTO turns the light behind a built-in panel off and on.
# install.sh --uninstall removes this file.
ACTION=="add", SUBSYSTEM=="backlight", RUN+="/bin/chgrp video /sys$devpath/bl_power", RUN+="/bin/chmod g+w /sys$devpath/bl_power"
CONF
    chmod 644 "$LIGHT"
    udevadm control --reload 2>/dev/null || true
    udevadm trigger --action=add --subsystem-match=backlight 2>/dev/null || true
fi

# A desktop image (gdm and friends) owns the first console and the display, so
# IdaiOS could not start there.  Boot to the console instead, remembering what
# it was so --uninstall can put it back.  The desktop is still one command away.
DESKTOP_NOTE=""
if [ $AUTOLOGIN = 1 ] && [ "$(systemctl get-default 2>/dev/null)" = graphical.target ]; then
    if [ $KEEP_DESKTOP = 1 ]; then
        AUTOLOGIN=0
        DESKTOP_NOTE="This machine still boots to its desktop (--keep-desktop): open a terminal there and type dm."
    else
        say "Booting to the console instead of the desktop"
        [ -f /etc/idaios/previous-default-target ] || echo graphical.target > /etc/idaios/previous-default-target
        systemctl set-default multi-user.target
        DESKTOP_NOTE="The desktop no longer starts at boot.  To have it back for good: install.sh --uninstall."
    fi
fi

# Wi-Fi set up from a desktop may keep its password in the desktop user's
# keyring, which nothing opens on the console, so the node would boot offline
# (and with a wrong clock).  Point it out rather than guess the password.
WIFI_NOTE=""
if [ "$(systemctl get-default 2>/dev/null)" = multi-user.target ] && [ -d /etc/NetworkManager/system-connections ]; then
    for f in /etc/NetworkManager/system-connections/*; do
        [ -f "$f" ] || continue
        if grep -q '^type=wifi' "$f" && grep -q '^psk-flags=1' "$f"; then
            ssid="$(sed -n 's/^ssid=//p' "$f" | head -1)"
            WIFI_NOTE="${WIFI_NOTE}Wi-Fi \"$ssid\" keeps its password in the desktop keyring and won't connect from the console.
  Fix: sudo nmcli device wifi connect \"$ssid\" --ask
"
        fi
    done
fi

if [ $HEADLESS = 0 ] && [ $WSL = 0 ]; then
    # Routine kernel complaints (the uConsole's Wi-Fi driver logs one every
    # couple of minutes) otherwise print across the console in the middle of
    # whatever you type.  Keep only critical ones; dmesg still has them all.
    say "Keeping routine kernel messages off the console"
    cat > "$QUIET" <<'CONF'
# IdaiOS: only critical kernel messages on the console (dmesg keeps the rest).
# install.sh --uninstall removes this file.
kernel.printk = 3 4 1 3
CONF
    sysctl -q -p "$QUIET" || true
fi

if [ $AUTOLOGIN = 1 ]; then
    say "Console autologin for $OWNER on tty1, starting IdaiOS"
    mkdir -p "$(dirname "$DROPIN")"
    cat > "$DROPIN" <<CONF
# IdaiOS: log the node's owner in on the first console; ~/.profile starts dm.
[Service]
ExecStart=
ExecStart=-/sbin/agetty --autologin $OWNER --noclear %I \$TERM
CONF
    systemctl daemon-reload
    remove_profile_hook
    cat >> "$PROFILE" <<'HOOK'
# >>> IdaiOS >>>
# Start IdaiOS on the first console.  SHUT in IdaiOS comes back here; type dm to return.
# A desktop login reads this file too, and can be on tty1 as well: leave that alone.
case "${XDG_SESSION_TYPE:-tty}" in tty)
    if [ "$(tty)" = "/dev/tty1" ] && [ -z "${IDAIOS_STARTED:-}" ] && [ -z "${SSH_CONNECTION:-}" ]; then
        export IDAIOS_STARTED=1
        dm
    fi ;;
esac
# <<< IdaiOS <<<
HOOK
    chown "$OWNER": "$PROFILE"
fi

# ASIDE in IdaiOS and the IdaiOS icon on the desktop switch between the two.
# The owner may run the root half without a password, so that half is a
# root-owned copy, not the file in the checkout.
SWITCH_NOTE=""
if [ $AUTOLOGIN = 1 ] && systemctl cat display-manager.service >/dev/null 2>&1; then
    say "Setting up the switch between IdaiOS and the desktop"
    install -o root -g root -m 755 "$DN_HOME/install/idaios-switch" /usr/local/bin/idaios-switch
    install -D -o root -g root -m 755 "$DN_HOME/install/idaios-switch-root" /usr/local/sbin/idaios-switch-root
    install -D -m 644 "$DN_HOME/install/idaios.svg" /usr/local/share/idaios/idaios.svg
    install -D -m 644 "$DN_HOME/install/idaios.desktop" /usr/local/share/applications/idaios.desktop
    rule="$(mktemp)"
    r=/usr/local/sbin/idaios-switch-root
    echo "$OWNER ALL=(root) NOPASSWD: $r desktop, $r idaios, $r idaios -f" > "$rule"
    if visudo -cf "$rule" >/dev/null; then
        install -o root -g root -m 440 "$rule" "$SUDOERS"
        SWITCH_NOTE="ASIDE in IdaiOS goes to the desktop; the IdaiOS icon there comes back."
    else
        echo "install.sh: could not write the sudo rule; switching to the desktop is not set up" >&2
        remove_switch
    fi
    rm -f "$rule"
else
    remove_switch
fi

# WSL puts what is in this folder in the Windows Start menu, by itself.
if [ $WSL = 1 ] && [ $HEADLESS = 0 ]; then
    say "Putting IdaiOS in the Windows Start menu"
    install -D -m 644 "$DN_HOME/install/idaios.png" /usr/local/share/idaios/idaios.png
    install -D -m 644 "$DN_HOME/install/idaios-wsl.desktop" /usr/local/share/applications/idaios.desktop
fi

# As on an Apollo, a disk has a name of its own: /windows, where WSL says /mnt/c.
# Only the first time, so that whoever has taken the name away is rid of it.
if [ $WSL = 1 ] && ! grep -qs '^C:' /etc/idaios/volumes; then
    say "Naming the C: drive /windows (MTVOL)"
    SAID="$("$VENV/bin/python" -I "$DN_HOME/idaios/volumes.py" /etc/idaios/volumes drive C: /windows)" || SAID="error"
    case "$SAID" in *error*) echo "install.sh: that did not work; try: mtvol c: /windows  $SAID" >&2 ;; esac
fi

# A desktop program borrows the display from IdaiOS: its console service, and
# the root half that changes consoles, as a root-owned copy like the one above.
APPS_NOTE=""
if [ $APPS = 1 ]; then
    say "Setting up the borrowed screen"
    install -o root -g root -m 755 "$DN_HOME/install/idaios-app-root" "$APP_ROOT"
    sed "s|@OWNER@|$OWNER|; s|@DN_HOME@|$DN_HOME|; s|@PYTHON@|$VENV/bin/python|" \
        "$DN_HOME/install/idaios-app.service.in" > "$APP_UNIT"
    chmod 644 "$APP_UNIT"
    systemctl daemon-reload || true
    rule="$(mktemp)"
    echo "$OWNER ALL=(root) NOPASSWD: $APP_ROOT show, $APP_ROOT hide" > "$rule"
    if visudo -cf "$rule" >/dev/null; then
        install -o root -g root -m 440 "$rule" "$APP_SUDOERS"
        APPS_NOTE="Type firefox (or another desktop program) in a shell; Ctrl+E comes back to IdaiOS."
    else
        echo "install.sh: could not write the sudo rule; the borrowed screen is not set up" >&2
        remove_apps
    fi
    rm -f "$rule"
else
    remove_apps
fi

# For idaios-update, which says when a newer installer has to run.
if RAN="$(sudo -u "$OWNER" git -C "$DN_HOME" rev-parse HEAD 2>/dev/null)"; then
    echo "$RAN" > /etc/idaios/installed
else
    rm -f /etc/idaios/installed
fi
say "Done"
if [ $HEADLESS = 1 ]; then
    echo "Type 'aegis' for the Aegis shell."
elif [ $WSL = 1 ]; then
    echo "Look for \"IdaiOS Display Manager\" in the Windows Start menu."
    echo "An entry with only this Ubuntu's own name opens a Linux terminal."
    echo "It takes the whole screen, and so does 'dm' here; 'dm --window' opens a window."
else
    echo "Reboot (or log out of tty1) and IdaiOS starts on the console."
    echo "In a desktop session, 'dm' opens it in a window."
    if [ -n "$DESKTOP_NOTE" ]; then echo "$DESKTOP_NOTE"; fi
    if [ -n "$SWITCH_NOTE" ]; then echo "$SWITCH_NOTE"; fi
    if [ -n "$APPS_NOTE" ]; then echo "$APPS_NOTE"; fi
fi
if [ -n "$CHROMIUM_NOTE" ]; then echo "$CHROMIUM_NOTE"; fi
if [ -n "$ASK_NOTE" ]; then echo "$ASK_NOTE"; fi
if [ -n "$SCREEN_NOTE" ]; then echo "$SCREEN_NOTE" >&2; fi
if [ -n "$NETWORK_NOTE" ]; then printf '\n%s\n' "$NETWORK_NOTE"; fi
if [ -n "$WIFI_NOTE" ]; then printf '\n%s' "$WIFI_NOTE"; fi
