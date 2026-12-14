#!/bin/sh
# Unlink only this installation. Preserve local customizations and run data.
set -eu
umask 077
prefix=${HERDTEAM_PREFIX:-"$HOME/.local"}
dest="$prefix/share/herdr-team"
bin="$prefix/bin/herdteam"
if [ ! -e "$bin" ] && [ ! -L "$bin" ] && [ ! -e "$dest" ] && [ ! -L "$dest" ]; then
    printf '%s\n' "HerdTeam is already uninstalled."
    exit 0
fi
if [ ! -L "$bin" ] || [ "$(readlink "$bin")" != "$dest/herdteam" ] ||
   [ ! -d "$dest" ] || [ -L "$dest" ] || [ ! -f "$dest/herdteam" ] || [ ! -f "$dest/team.json" ]; then
    printf '%s\n' "Could not verify this HerdTeam installation. No changes made." >&2
    exit 1
fi
backup=$(mktemp -d "$prefix/share/herdr-team-backup.XXXXXXXX")
mv "$dest" "$backup/installation"
if ! rm "$bin"; then
    mv "$backup/installation" "$dest"
    exit 1
fi
printf 'Uninstalled HerdTeam. Previous installation retained in %s/installation\n' "$backup"
printf '%s\n' "Run data, worktrees and branches are unchanged."
