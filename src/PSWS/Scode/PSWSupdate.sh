#!/bin/bash
# PSWSupdate.sh - daily software update for a PSWS Grape1 station.
#
# Run from the crontab of the station user (NOT root), once a day:
#     CRON_TZ=UTC
#     30 23 * * * /home/pi/PSWS/Scode/PSWSupdate.sh
#
# What it does
#   1. git fetch in ~/ondeck and make it an exact copy of the upstream branch.  If the
#      fetch fails, NOTHING else happens.
#   2. Compares EVERY mapped file in ~/ondeck with the installed copy (file contents,
#      not dates).  A file that differs is installed, so a locally edited script is put
#      back to the repository version.  Mapping (top directory of the repository only):
#         *.py *.png *.desktop *.sh  ->  ~/PSWS/Scode
#         *.desktop                  ->  also ~/.config/autostart
#         fldigi (or fldigi/fldigi)  ->  /usr/local/bin/fldigi   (with sudo -n; only on
#                                        an aarch64 system that is not buster)
#   3. Checks every .py and .sh file about to be installed for syntax errors, and that
#      the new fldigi binary can be executed.  One bad file cancels the whole update.
#   4. Backs up what it replaces (~/PSWS/Sbackup/<time>), installs each file by renaming
#      a finished copy over the old one (atomic, safe for running programs and for this
#      script), and puts the old files back if any step fails.
#   5. If PSWSmonitor.py is running: stops fldigi, PSWSdoppler.py and PSWSsetupForm.py
#      by name (they may have been started by hand), then asks the monitor to exit
#      gracefully and restart itself by creating ~/PSWS/Scmd/restart_monitor.
#      If the monitor is not running, the files are updated and nothing is started.
#
# Options (for testing by hand)
#   --check        fetch and report what would be installed; change nothing
#   --no-restart   install files but do not stop or restart anything
#
# Everything is logged to ~/PSWS/Sstat/update.log.
# The PSWS_* variables below can be set to test the script away from a real station.

set -u
export PATH=/usr/local/bin:/usr/bin:/bin
export GIT_TERMINAL_PROMPT=0
export LC_ALL=C

REPO=${PSWS_REPO:-$HOME/ondeck}
PSWS=${PSWS_DIR:-$HOME/PSWS}
AUTOSTART=${PSWS_AUTOSTART:-$HOME/.config/autostart}
FLDIGI_DEST=${PSWS_FLDIGI_DEST:-/usr/local/bin/fldigi}
SUDO=${PSWS_SUDO-sudo -n}                # used only for the fldigi binary; empty = no sudo
ARCH=${PSWS_ARCH:-$(uname -m)}
CODENAME=${PSWS_CODENAME:-$(. /etc/os-release 2>/dev/null; echo "${VERSION_CODENAME:-unknown}")}
LOG=$PSWS/Sstat/update.log
STATE=$PSWS/Sstat/update.deployed        # for information: the commit last installed
LOCK=$PSWS/Sstat/update.lock
BACKUPS=$PSWS/Sbackup
KEEP_BACKUPS=10
FLAG=$PSWS/Scmd/restart_monitor          # the monitor looks for this file every second
WAIT_MONITOR=${PSWS_WAIT_MONITOR:-120}   # seconds to wait for the monitor to pick it up
WAIT_STOP=${PSWS_WAIT_STOP:-10}          # seconds to wait for a program to exit before killing it

# Programs started by hand are found by their command line.  A python script is
# matched only when it is the program being run, not when it is merely an argument
# of an editor or of this script.
PY='^[^ ]*python[0-9.]* +([^ ]+ +)*[^ ]*'
MONITOR_RE="${PY}PSWSmonitor\\.py( |\$)"
OTHER_RE=("${PY}PSWSdoppler\\.py( |\$)" "${PY}PSWSsetupForm\\.py( |\$)")

# Where each top-level file of the repository goes (Scode); files that match no rule
# are ignored.
dest_dir_for() {
    case "$1" in
        */*) return 1 ;;
        *.py|*.png|*.desktop|*.sh) echo "$PSWS/Scode" ;;
        *) return 1 ;;
    esac
}

CHECK=0
RESTART=1
for arg in "$@"; do
    case "$arg" in
        --check) CHECK=1 ;;
        --no-restart) RESTART=0 ;;
        *) echo "usage: $0 [--check] [--no-restart]" >&2; exit 2 ;;
    esac
done

mkdir -p "$PSWS/Sstat" "$PSWS/Scmd" || { echo "cannot create $PSWS/Sstat" >&2; exit 1; }
if [ "$CHECK" = 0 ]; then
    exec >>"$LOG" 2>&1
    exec 9>"$LOCK"
    flock -n 9 || { echo "$(date -u '+%F %T UTC') another update is still running - exiting"; exit 0; }
fi

say()  { echo "$(date -u '+%F %T UTC') $*"; }
fail() { say "FAILED: $*"; exit 1; }
git_() { git -C "$REPO" "$@"; }

say "=== PSWS update started (check=$CHECK restart=$RESTART) ==="

# ---- 1. fetch --------------------------------------------------------------------------
[ -d "$REPO/.git" ] || fail "$REPO is not a git repository - nothing changed"
git_ rev-parse --abbrev-ref '@{u}' >/dev/null 2>&1 || fail "no upstream branch is set in $REPO - nothing changed"
timeout 120 git -C "$REPO" fetch || fail "git fetch failed - nothing changed"
new=$(git_ rev-parse '@{u}') || fail "cannot read the upstream commit - nothing changed"
if [ "$CHECK" = 0 ]; then
    git_ reset --hard "$new" || fail "git reset failed - nothing installed"
    # file times = commit times (as on Grape2); optional
    if command -v git-restore-mtime >/dev/null 2>&1; then
        (cd "$REPO" && git restore-mtime) >/dev/null 2>&1 || true
    fi
fi

# ---- 2. every mapped file against its installed copy ------------------------------------
names=$(git_ ls-tree --name-only "$new") || fail "git ls-tree failed - nothing changed"
PAIRS=()                                  # "path in repository|destination"
while IFS= read -r f; do
    [ -n "$f" ] || continue
    dir=$(dest_dir_for "$f") || continue
    PAIRS+=("$f|$dir/$f")
    case "$f" in *.desktop) PAIRS+=("$f|$AUTOSTART/$f") ;; esac
done <<< "$names"

for rel in fldigi fldigi/fldigi; do       # the fldigi executable, as a file or inside fldigi/
    if [ "$(git_ cat-file -t "$new:$rel" 2>/dev/null)" = blob ]; then
        if [ "$ARCH" = aarch64 ] && [ "$CODENAME" != buster ]; then
            PAIRS+=("$rel|$FLDIGI_DEST")
        else
            say "The repository has an fldigi binary, not used on this station ($ARCH, $CODENAME)"
        fi
        break
    fi
done

same() {                                  # same <path in repository> <installed file>
    if [ "$CHECK" = 1 ]; then
        git_ show "$new:$1" 2>/dev/null | cmp -s - "$2"
    else
        cmp -s "$REPO/$1" "$2"
    fi
}
TODO=()
for pair in "${PAIRS[@]}"; do
    same "${pair%%|*}" "${pair#*|}" || TODO+=("$pair")
done

if [ ${#TODO[@]} -eq 0 ]; then
    say "All ${#PAIRS[@]} installed file(s) match the repository ($new) - nothing to do"
    [ "$CHECK" = 0 ] && echo "$new" > "$STATE"
    exit 0
fi
say "To install (${#TODO[@]}):"
for pair in "${TODO[@]}"; do say "    ${pair%%|*} -> ${pair#*|}"; done
if [ "$CHECK" = 1 ]; then
    say "(--check: nothing was changed)"
    exit 0
fi

# ---- 3. checks: one bad file cancels everything ------------------------------------------
for pair in "${TODO[@]}"; do
    rel=${pair%%|*}; dest=${pair#*|}
    case "$rel" in
        *.py) python3 -c 'import ast,sys; ast.parse(open(sys.argv[1], encoding="utf-8").read(), sys.argv[1])' "$REPO/$rel" \
                  || fail "syntax error in $rel - NOTHING was installed" ;;
        *.sh) bash -n "$REPO/$rel" || fail "syntax error in $rel - NOTHING was installed" ;;
    esac
    if [ "$dest" = "$FLDIGI_DEST" ]; then
        # exit code 126/127 = cannot be executed (wrong architecture, missing library)
        probe=$PSWS/Sstat/fldigi.probe.$$
        cp "$REPO/$rel" "$probe" && chmod 755 "$probe"
        timeout 30 "$probe" --version >/dev/null 2>&1
        rc=$?
        rm -f "$probe"
        if [ $rc -eq 126 ] || [ $rc -eq 127 ]; then
            fail "the new fldigi binary cannot be executed on this station (code $rc) - NOTHING was installed"
        fi
    fi
done

# ---- 4. back up, install atomically, undo on any failure ---------------------------------
bdir=$BACKUPS/$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "$bdir" || fail "cannot create $bdir - NOTHING was installed"
INSTALLED=()
key_of()  { echo "$1" | tr '/' '_'; }
sudo_for() { [ "$1" = "$FLDIGI_DEST" ] && echo "$SUDO"; }      # only fldigi needs root

install_one() {                           # install_one <path in repository> <destination>
    local rel=$1 dest=$2 tmp="$2.new.$$" r
    r=$(sudo_for "$dest")
    if [ "$dest" = "$FLDIGI_DEST" ]; then
        $r install -m 755 "$REPO/$rel" "$tmp" && $r mv -f "$tmp" "$dest" && return 0
    else
        cp -p "$REPO/$rel" "$tmp" && mv -f "$tmp" "$dest" && return 0
    fi
    $r rm -f "$tmp"
    return 1
}
rollback() {
    local d b r
    for d in "${INSTALLED[@]}"; do
        b=$bdir/$(key_of "$d"); r=$(sudo_for "$d")
        if [ -e "$b" ]; then $r cp -p "$b" "$d.rb.$$" && $r mv -f "$d.rb.$$" "$d"; else $r rm -f "$d"; fi
    done
    say "Earlier files restored"
}
for pair in "${TODO[@]}"; do
    rel=${pair%%|*}; dest=${pair#*|}
    r=$(sudo_for "$dest")
    $r mkdir -p "$(dirname "$dest")" || { rollback; fail "cannot create the folder of $dest"; }
    if [ -e "$dest" ]; then
        cp -p "$dest" "$bdir/$(key_of "$dest")" || { rollback; fail "cannot back up $dest"; }
    fi
    if install_one "$rel" "$dest"; then
        INSTALLED+=("$dest")
    else
        rollback
        fail "could not install $dest"
    fi
done
echo "$new" > "$STATE"
say "Installed ${#INSTALLED[@]} file(s); old versions saved in $bdir"
# keep only the newest backups
ls -1d "$BACKUPS"/*/ 2>/dev/null | head -n "-$KEEP_BACKUPS" | xargs -r rm -rf

# ---- 5. restart ------------------------------------------------------------------------
if [ "$RESTART" = 0 ]; then
    say "--no-restart: running programs were left alone"
    exit 0
fi
me=$(id -u)
if ! pgrep -u "$me" -f "$MONITOR_RE" >/dev/null; then
    say "The monitor is not running - files updated, nothing started"
    exit 0
fi

# stop (name, pgrep arguments...): terminate politely, kill after $WAIT_STOP seconds
stop_prog() {
    local name=$1; shift
    local pids i
    pids=$(pgrep -u "$me" "$@") || return 0
    say "Stopping $name (pid $(echo $pids))"
    kill $pids 2>/dev/null
    for i in $(seq 1 "$WAIT_STOP"); do
        sleep 1
        pgrep -u "$me" "$@" >/dev/null || return 0
    done
    say "$name did not exit - killing it"
    kill -KILL $(pgrep -u "$me" "$@") 2>/dev/null
    return 0
}
stop_prog fldigi -x fldigi
stop_prog "the Doppler plot" -f "${OTHER_RE[0]}"
stop_prog "the setup form" -f "${OTHER_RE[1]}"

say "Asking the monitor to restart (creating $FLAG)"
echo "$new" > "$FLAG"
for i in $(seq 1 "$WAIT_MONITOR"); do
    sleep 1
    if [ ! -e "$FLAG" ]; then
        say "The monitor picked up the request and is restarting"
        exit 0
    fi
done
rm -f "$FLAG"
say "WARNING: the monitor did not respond within ${WAIT_MONITOR}s. The new files are installed; restart the monitor by hand."
exit 3
