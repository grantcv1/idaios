#!/usr/bin/env bash
# Update IdaiOS, or switch to another version of it.
#
#   idaios-update           the latest fixes to the version you have
#   idaios-update latest    the newest version
#   idaios-update 0.30      that version
#   idaios-update -list     the versions there are
#
# Then SHUT and type dm to restart it.  idaios-update is a copy of
# install/update.sh that install.sh puts in /usr/local/bin, so that it is still
# there after going back to a version from before it existed.
#
# A version is found by the number its own files carry, on main, on a tag such as
# v0.30, or on whichever branch that is, so there is no list to keep up to date.
# "latest" is the newest on main or a tag: work that is only on a branch of its
# own has to be asked for by number.
set -euo pipefail
DN_HOME="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [ ! -f "$DN_HOME/VERSIONS" ]; then
    # the copy in /usr/local/bin: the dm command there leads to the checkout
    DN_HOME="$(cd "$(dirname "$(readlink /usr/local/bin/dm)")/../.." && pwd)"
fi

g() { git -C "$DN_HOME" "$@"; }
short() { sed -n 's/^__version__ = "\([0-9]*\.[0-9]*\).*/\1/p'; }
full() { sed -n 's/^__version__ = "\(.*\)".*/\1/p' "$DN_HOME/idaios/__init__.py"; }
here() { short < "$DN_HOME/idaios/__init__.py"; }

released() { echo origin/main; g for-each-ref --format='%(refname)' 'refs/tags/v*'; }
branches() { g for-each-ref --sort=-committerdate --format='%(refname:short)' refs/remotes/origin | grep -vx origin; }

versions() {    # refs in, "0.2 origin/some-branch" per version out, oldest first
    # The first ref seen with a number wins.
    while read -r ref; do
        v="$(g show "$ref:idaios/__init__.py" 2>/dev/null | short)" || continue
        if [ -n "$v" ]; then echo "$v $ref"; fi
    done | awk '!seen[$1]++' | sort -V
}

check_online() {
    local remote host
    remote="$(g remote get-url origin 2>/dev/null || echo https://github.com)"
    case "$remote" in /*|file:*) return ;; esac
    host="$(echo "$remote" | sed -E 's#^[a-z+]+://##; s#^[^@]*@##; s#[:/].*##')"
    if ! getent hosts "$host" >/dev/null 2>&1; then
        echo "idaios-update: this node is offline (it can't find $host), so there is nothing to pull." >&2
        echo "  See the network:   nmcli device status" >&2
        echo "  Join Wi-Fi:        sudo nmcli device wifi connect \"YourNetwork\" --ask" >&2
        echo "Then run idaios-update again." >&2
        exit 1
    fi
}

# All in a function, so that bash has read the whole script before git replaces it.
main() {
    local want="${1:-}" all newest ref branch before have
    case "$want" in
        -h|--help) sed -n '2,/^set -e/p' "$0" | sed 's/^# \{0,1\}//; /^set -e/d'; exit 0 ;;
    esac
    check_online
    g fetch -q --prune origin
    all="$({ released; branches; } | versions)"
    newest="$(released | versions | tail -1)"
    if [ -z "$newest" ]; then newest="$(echo "$all" | tail -1)"; fi
    have="$(here)"

    if [ "$want" = -list ] || [ "$want" = --list ]; then
        echo "$all" | while read -r v ref; do
            mark=" "; if [ "$v" = "$have" ]; then mark="*"; fi
            title="$(g show "${newest#* }:VERSIONS" 2>/dev/null | sed -n "s/^${v//./\\.}  *//p")" || title=""
            echo "$mark $v  $title"
        done
        echo "(* is the one you have)"
        exit 0
    fi

    before="$(g rev-parse HEAD)"
    case "$want" in
        latest) ref="${newest#* }" ;;
        "") ref="$(g rev-parse --abbrev-ref '@{upstream}' 2>/dev/null)" ||
                ref="$(echo "$all" | awk -v v="$have" '$1 "" == v "" {print $2}')"
            if [ -z "$ref" ]; then ref="${newest#* }"; fi ;;
        *) want="$(echo "$want" | sed -E 's/^[vV]//; s/^([0-9]+\.[0-9]+)\..*/\1/')"
           ref="$(echo "$all" | awk -v v="$want" '$1 "" == v "" {print $2}')"
           if [ -z "$ref" ]; then
               echo "idaios-update: there is no version $want.  idaios-update -list shows them." >&2
               exit 2
           fi ;;
    esac
    branch="${ref#origin/}"
    if [ "$branch" = "$ref" ]; then                     # a tag: there is no branch to be on
        g switch -q --detach "$ref"
    elif [ "$(g rev-parse --abbrev-ref HEAD)" != "$branch" ]; then
        if g show-ref -q --verify "refs/heads/$branch"; then
            g switch -q "$branch"
        else
            g switch -q -c "$branch" --track "$ref"
        fi
    fi
    g merge -q --ff-only "$ref"

    if [ -x "$DN_HOME/.venv/bin/pip" ]; then
        "$DN_HOME/.venv/bin/pip" install -q --no-deps -e "$DN_HOME"
    fi
    echo "This is IdaiOS $(full).  In IdaiOS, SHUT and then type dm to restart."
    if g merge-base --is-ancestor "$before" HEAD && ! g diff --quiet "$before" HEAD -- install ':!install/update.sh'; then
        echo "The installer has changed too: run $DN_HOME/install/install.sh once."
    fi
    if [ "$(printf '%s\n' "$(here)" "${newest%% *}" | sort -V | tail -1)" != "$(here)" ]; then
        echo "The newest version is ${newest%% *}: idaios-update latest switches to it."
    fi
    exit 0
}
main "$@"
