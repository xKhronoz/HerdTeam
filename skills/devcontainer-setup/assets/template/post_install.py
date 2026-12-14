#!/usr/bin/env python3
"""Create only an absent tmux config; never touch auth or permission settings."""
from pathlib import Path


def configure(home: Path) -> bool:
    """Exclusive creation preserves existing files, including dangling symlinks."""
    target = home / '.tmux.conf'
    try:
        with target.open('x', encoding='utf-8') as output:
            output.write('set -g history-limit 10000\nset -g mouse on\n')
    except FileExistsError:
        return False
    return True


if __name__ == '__main__':
    configure(Path.home())
