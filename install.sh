#!/bin/sh
# Install only this launcher and its data, without modifying shell startup files.
set -eu
umask 077
src=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
prefix=${HERDTEAM_PREFIX:-"$HOME/.local"}
dest="$prefix/share/herdr-team"
bin="$prefix/bin/herdteam"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else "Install Python 3.10 or later")'
if [ -e "$dest" ] || [ -L "$dest" ] || [ -e "$bin" ] || [ -L "$bin" ]; then
    printf '%s\n' "An installation or a file with that name already exists. Keeping it unchanged." >&2
    exit 1
fi
mkdir -p "$prefix/share" "$prefix/bin"
mkdir "$dest"
cp "$src/herdteam" "$src/team.json" "$dest/"
mkdir -p "$dest/skills"
cp -R "$src/skills/incremental-commits" "$dest/skills/"
chmod 700 "$dest/herdteam"
ln -s "$dest/herdteam" "$bin"
printf 'Installed %s\n' "$bin"
case ":$PATH:" in
    *":$prefix/bin:"*) ;;
    *) printf 'Add %s to PATH or use the full command path.\n' "$prefix/bin" ;;
esac
printf '%s\n' "Run herdteam doctor, then run herdteam demo inside a Herdr shell."
