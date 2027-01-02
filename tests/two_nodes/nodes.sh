#!/usr/bin/env bash
# Nodes on one machine, for trying the Domain network: each has its own
# network, host name, home, /etc/idaios, /user, /net, ssh server and mDNS.
# Needs root, on a machine you can throw away (it makes users and mounts).
#
#   nodes.sh up 7ffa 9e00      start them
#   nodes.sh run 7ffa COMMAND  run a command there as the user grant
#   nodes.sh cut|mend 9e00     unplug a node's network cable, and put it back
#   nodes.sh cable 7ffa 9e00   join them by a switch without a router as well (HELP NETWORK)
#   nodes.sh out|in 9e00       pull that cable out of a node, and put it back
#   nodes.sh down              stop them all
set -euo pipefail
ROOT=/tmp/idaios-nodes
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PY="${PY:-$REPO/.venv/bin/python}"

inside() { # node command... : in that node's namespaces, as root
    local pid; pid="$(cat "$ROOT/$1/pid")"; shift
    nsenter -t "$pid" -m -n -u -p -r -w "$@"
}

case "${1:-}" in
up)
    shift
    id grant >/dev/null 2>&1 || useradd -m -s /bin/bash grant
    echo grant:apollo | chpasswd
    chmod 666 /dev/fuse
    cat > /usr/local/bin/aegis <<W
#!/bin/sh
PYTHONPATH=$REPO exec $PY -m idaios.aegis.main "\$@"
W
    chmod 755 /usr/local/bin/aegis
    mkdir -p "$ROOT" /net /user
    # (Docker turns filtering of bridged traffic on)
    sysctl -qw net.bridge.bridge-nf-call-iptables=0 2>/dev/null || true
    ip link show dnring >/dev/null 2>&1 || { ip link add dnring type bridge; ip link set dnring up; }
    n=10
    for id in "$@"; do
        d="$ROOT/$id"; n=$((n + 1))
        mkdir -p "$d"/{home,etc,ssh,run,net,user,avahi}
        ssh-keygen -q -t ed25519 -N '' -f "$d/ssh/ssh_host_ed25519_key" <<<y >/dev/null
        echo "id = $id" > "$d/etc/node.conf"
        echo "hello from $id" > "$d/home/hello"
        ln -sfn /home/grant "$d/user/grant"
        chown -R grant: "$d/home" "$d/net" "$d/user"
        cat > "$d/ssh/sshd_config" <<C
HostKey /etc/ssh/ssh_host_ed25519_key
UsePAM yes
PasswordAuthentication yes
Subsystem sftp internal-sftp
C
        sed "s/@ID@/$id/" "$REPO/install/idaios.service.in" > "$d/avahi/idaios.service"
        cat > "$d/start" <<S
set -e
mount --make-rprivate /
for m in home:/home/grant etc:/etc/idaios ssh:/etc/ssh run:/run net:/net user:/user avahi:/etc/avahi/services; do
    mkdir -p "\${m#*:}"; mount --bind "$d/\${m%%:*}" "\${m#*:}"
done
mount -t proc proc /proc
mount -t sysfs sysfs /sys
hostname box-$id
printf "127.0.0.1 localhost\n127.0.1.1 box-$id\n" > "$d/hosts"; mount --bind "$d/hosts" /etc/hosts
mkdir -p /run/sshd /run/dbus
[ $id != "${DOCKER_NODE:-}" ] || { touch /run/docker.sock; mount --bind "$d/docker.sock" /run/docker.sock; }
ip link set lo up
while ! ip link show eth0 >/dev/null 2>&1; do sleep 0.1; done
ip addr add 10.77.0.$n/24 dev eth0; ip link set eth0 up; ip route add default dev eth0
/usr/sbin/sshd
rm -f /run/dbus/pid; dbus-daemon --system --fork
avahi-daemon -D --no-chroot --no-drop-root --no-rlimits
exec sleep infinity
S
        # DOCKER_NODE=9e00 gives that node this machine's Docker
        if [ "$id" = "${DOCKER_NODE:-}" ]; then
            touch "$d/docker.sock"; mount --bind /run/docker.sock "$d/docker.sock"; usermod -aG docker grant
        fi
        unshare -m -n -u -p -f bash "$d/start" > "$d/log" 2>&1 &
        sleep 0.5
        pgrep -P $! > "$d/pid"
        ip link add "dn$id" type veth peer name eth0 netns "$(cat "$d/pid")"
        ip link set "dn$id" master dnring up
    done
    sleep 2 ;;
run)
    id="$2"; shift 2
    inside "$id" setpriv --reuid grant --regid grant --init-groups env -u IDAIOS_DM HOME=/home/grant USER=grant \
        LOGNAME=grant bash -c 'cd; exec "$@"' - "$@" ;;
cut) ip link set "dn$2" down ;;
mend) ip link set "dn$2" up ;;
cable)
    shift
    ip link show dnswitch >/dev/null 2>&1 || { ip link add dnswitch type bridge forward_delay 0; ip link set dnswitch up; }
    for id in "$@"; do
        ip link add "dw$id" type veth peer name eth1 netns "$(cat "$ROOT/$id/pid")"
        ip link set "dw$id" master dnswitch up
        inside "$id" ip addr add "$(PYTHONPATH=$REPO "$PY" -c "from idaios.net import wire; print(wire.address('$id'))")/16" dev eth1
        inside "$id" ip link set eth1 up
    done ;;
out) ip link set "dw$2" down ;;
in) ip link set "dw$2" up ;;
down)
    for p in "$ROOT"/*/pid; do [ -f "$p" ] && kill -9 "$(cat "$p")" 2>/dev/null || true; done
    sleep 0.5
    ip link del dnring 2>/dev/null || true
    ip link del dnswitch 2>/dev/null || true
    umount "$ROOT"/*/docker.sock 2>/dev/null || true
    rm -rf --one-file-system "$ROOT" ;;
*) sed -n '2,/^set -e/p' "$0" | sed 's/^# \{0,1\}//; /^set -e/d'; exit 2 ;;
esac
