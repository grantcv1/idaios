#!/usr/bin/env bash
# The cable between nodes: give this node an address there that needs no router.
# install.sh runs it, as root.
#
#   wire.sh on ADDRESS    e.g. 169.254.127.250, which follows from the node ID
#   wire.sh off           take that out again
#
# The address comes on top of whatever a router gives, on any Ethernet port or
# adapter, also one that is plugged in later.  Wi-Fi isn't touched.  Two programs
# look after networks on Ubuntu: NetworkManager on a desktop, and systemd-networkd
# on a server.  Each gets the setting in its own form.
set -euo pipefail

NM=/etc/NetworkManager
PROFILE=$NM/system-connections/idaios-wire.nmconnection
MANAGE=$NM/conf.d/90-idaios-wire.conf
NETWORKD=/etc/systemd/network
OURS=90-idaios-wire.network
HEAD="# Written by IdaiOS (install/wire.sh).  install.sh --uninstall removes this file."

running() { systemctl is-active -q "$1" 2>/dev/null; }

off() {
    if [ -f "$PROFILE" ] || [ -f "$MANAGE" ]; then
        rm -f "$PROFILE" "$MANAGE"
        nmcli general reload >/dev/null 2>&1 || true
        nmcli connection reload >/dev/null 2>&1 || true
    fi
    if compgen -G "$NETWORKD/*.network.d/idaios-wire.conf" >/dev/null || [ -f "$NETWORKD/$OURS" ]; then
        rm -f "$NETWORKD"/*.network.d/idaios-wire.conf "$NETWORKD/$OURS"
        rmdir --ignore-fail-on-non-empty "$NETWORKD"/*.network.d 2>/dev/null || true
        networkctl reload >/dev/null 2>&1 || true
    fi
}

by_hand() {     # Ethernet settings that somebody made, with fixed addresses
    local uuid
    nmcli -g UUID,TYPE connection show | sed -n 's/:802-3-ethernet$//p' | while read -r uuid; do
        case "$(nmcli -g ipv4.method connection show uuid "$uuid")" in
            manual|shared) nmcli -g connection.id connection show uuid "$uuid" ;;
        esac
    done
}

with_networkmanager() {
    local mine dev type state name
    mine="$(by_hand)"
    if [ -n "$mine" ]; then
        echo "Your own settings for the cable stay as they are: $(echo "$mine" | paste -sd, -)."
        echo "The other nodes are found through those."
        return
    fi
    (umask 077; cat > "$PROFILE" <<CONF
$HEAD
[connection]
id=idaios-wire
uuid=1da105e0-0c1d-4e07-bffa-169254000000
type=ethernet
autoconnect-priority=10
multi-connect=3

[match]
interface-name=e*;

[ipv4]
method=auto
address1=$1/16
may-fail=true
# A router may be plugged into the switch at any time, so never stop asking.
dhcp-timeout=2147483647

[ipv6]
# This one is there at once, so that starting up doesn't wait for a router.
method=link-local
may-fail=true
CONF
    )
    nmcli connection reload
    # A cable that is in already changes over now, not at the next start.
    nmcli -t -f DEVICE,TYPE,STATE,CONNECTION device | while IFS=: read -r dev type state name; do
        case "$type:$dev:$state" in
            ethernet:e*:connect*) [ "$name" = idaios-wire ] ||
                nmcli --wait 5 connection up idaios-wire ifname "$dev" >/dev/null 2>&1 || true ;;
        esac
    done
}

with_networkd() {
    local dev file
    mkdir -p "$NETWORKD"
    # A port that has settings (Ubuntu Server's eth0) gets one line more.
    for dev in /sys/class/net/e*; do
        [ -e "$dev/device" ] || continue
        file="$(networkctl status --no-pager "${dev##*/}" 2>/dev/null |
            sed -n 's/^ *Network File: *//p' | head -1)"
        case "$file" in /*) ;; *) continue ;; esac
        [ "${file##*/}" != "$OURS" ] || continue
        mkdir -p "$NETWORKD/${file##*/}.d"
        printf '%s\n[Network]\nAddress=%s/16\n' "$HEAD" "$1" > "$NETWORKD/${file##*/}.d/idaios-wire.conf"
    done
    cat > "$NETWORKD/$OURS" <<CONF
$HEAD
# For ports that nothing else has settings for, such as an adapter on USB.
[Match]
Type=ether
Name=en* eth*

[Link]
RequiredForOnline=no

[Network]
DHCP=yes
Address=$1/16
CONF
    networkctl reload || true
}

on() {
    # Ubuntu Server has NetworkManager leave cables alone, for networkd to look after.
    if running NetworkManager &&
       ! NetworkManager --print-config 2>/dev/null | grep -q '^unmanaged-devices=\*'; then
        with_networkmanager "$1"
    elif running systemd-networkd; then
        with_networkd "$1"
    elif running NetworkManager; then           # nobody looks after cables here
        mkdir -p "$NM/conf.d"
        printf '%s\n[keyfile]\nunmanaged-devices=none\n' "$HEAD" > "$MANAGE"
        nmcli general reload
        with_networkmanager "$1"
    else
        echo "wire.sh: neither NetworkManager nor systemd-networkd runs here, so a cable" >&2
        echo "without a router won't work until you give it the address $1/16 yourself." >&2
    fi
}

case "${1:-}" in
    on) on "${2:?wire.sh on needs an address}" ;;
    off) off ;;
    *) sed -n '2,/^set -e/p' "$0" | sed 's/^# \{0,1\}//; /^set -e/d'; exit 2 ;;
esac
