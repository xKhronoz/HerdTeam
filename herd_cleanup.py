"""Project-independent worktree inspection and opt-in preservation of local files."""
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
from typing import NamedTuple


def git_bytes(tree, *args):
    result = subprocess.run(["git", "-C", tree, "--no-optional-locks", *args],
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace").strip() or "Git inspection failed")
    return result.stdout


class Snapshot(NamedTuple):
    repo: Path
    head: str
    size: int
    changes: dict
    ignored: dict


def fingerprint(info):
    return info.st_size, info.st_mode, info.st_ino, info.st_mtime_ns, info.st_ctime_ns


def inspect(tree, repo, head):
    # Read paths as bytes. Text-mode subprocesses normalize CR and LF even with -z.
    # Status can hide local edits to paths marked assume-unchanged or skip-worktree.
    for entry in git_bytes(tree, "ls-files", "-v", "-z").split(b"\0"):
        if entry[:1].islower() or entry.startswith(b"S "):
            raise ValueError(f"Git may hide edits to {os.fsdecode(entry[2:])!r}. Inspect git ls-files -v.")
    raw = git_bytes(tree, "status", "--porcelain=v1", "-z", "--no-renames",
                    "--ignore-submodules=none", "-uall", "--ignored")
    changes, ignored = {}, {}
    for record in raw.split(b"\0"):
        if not record:
            continue
        name = os.fsdecode(record[3:])
        path = Path(name)
        if name.endswith("/") or path.is_absolute() or ".." in path.parts:
            raise ValueError(f"Nested repository or unsafe path {name!r}")
        if record[:2] == b"!!":
            ignored[path] = None
        else:
            changes[path] = record[:2].decode()

    # Git can omit nested repositories and mounts from the ignored-file listing.
    total = 0
    pending = [tree]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                path = Path(entry.path)
                if path == tree / ".git":
                    continue
                if entry.name.casefold() == ".git":
                    raise ValueError(f"Nested repository at {path.parent}")
                info = entry.stat(follow_symlinks=False)
                if stat.S_ISDIR(info.st_mode):
                    if os.path.ismount(path) or ((path / "HEAD").is_file() and (path / "objects").is_dir()
                                                and (path / "refs").is_dir()):
                        raise ValueError(f"Mounted directory or nested repository at {path}")
                    pending.append(path)
                    continue
                if not (stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode)):
                    raise ValueError(f"Special file at {path}")
                total += info.st_size
                relative = path.relative_to(tree)
                if relative in ignored:
                    ignored[relative] = fingerprint(info)
    if None in ignored.values():
        raise ValueError("Ignored paths changed during inspection")
    return Snapshot(repo, head, total, changes, ignored)


def size_text(size):
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            return f"{size:,} B" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024


def preview(root, plan, details):
    total = count = ignored_bytes = 0
    for tree, item in plan.items():
        total += item.size
        print(f"  {str(tree.relative_to(root))!r} · {size_text(item.size)}")
        for path, code in item.changes.items():
            print(f"    {code} {str(path)!r}")
        groups = {}
        for path, (size, *_) in item.ignored.items():
            label = str(path) if details or len(path.parts) == 1 else path.parts[0] + "/"
            n, amount = groups.get(label, (0, 0))
            groups[label] = n + 1, amount + size
            count += 1
            ignored_bytes += size
        for label, (n, amount) in sorted(groups.items()):
            print(f"    !! {label!r} · {n} ignored · {size_text(amount)}")
    print(f"{len(plan)} worktrees · estimated {size_text(total)} including "
          f"{count} ignored {'file' if count == 1 else 'files'} ({size_text(ignored_bytes)})")


def backup(root, plan):
    """Save patches and extra files outside the run. Never authorize deletion."""
    target = Path(tempfile.mkdtemp(dir=root.parent, prefix=f"backup-{root.name}-"))
    try:
        for tree, item in plan.items():
            if not (item.changes or item.ignored):
                continue
            if any("U" in code or code in ("AA", "DD") for code in item.changes.values()):
                raise ValueError(f"Resolve index conflicts before backing up {tree}")
            dest = target / tree.relative_to(root)
            dest.mkdir(parents=True)
            (dest / "head.json").write_text(json.dumps(dict(head=item.head, repo=str(item.repo))))
            for label, args in (("staged", ["--cached", "HEAD"]), ("unstaged", [])):
                patch = git_bytes(tree, "diff", "--binary", "--no-ext-diff", "--no-textconv", *args)
                (dest / (label + ".patch")).write_bytes(patch)
            extras = [path for path, code in item.changes.items() if code == "??"]
            for path in [*extras, *item.ignored]:
                source = tree / path
                if source.parent.resolve() != source.parent or not source.is_file() or source.is_symlink():
                    raise ValueError(f"Cannot back up non-regular file {source}")
                copy = dest / "files" / path
                copy.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, copy, follow_symlinks=False)
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise
    return target


def output_dir(value):
    path = Path(value)
    if (not path.parts or path.is_absolute() or any(p.casefold() in ("..", ".git") for p in path.parts)
            or any(c in value for c in "*?[]") or not value.isprintable()):
        raise ValueError("Specify a literal relative output directory")
    return path


def prune_outputs(tree, item, directories):
    """Unlink only individually verified ignored files under operator-selected directories."""
    removed = 0
    parents = set()
    for path, stamp in item.ignored.items():
        if not stat.S_ISREG(stamp[1]) or not directories.intersection(path.parents):
            continue
        file = tree / path
        if file.parent.resolve() != file.parent or fingerprint(file.lstat()) != stamp:
            raise ValueError(f"Output changed during cleanup at {file}")
        file.unlink()
        removed += 1
        for parent in path.parents:
            parents.add(parent)
            if parent in directories:
                break
    for parent in sorted(parents, key=lambda p: len(p.parts), reverse=True):
        try:
            (tree / parent).rmdir()
        except OSError:
            pass  # Leave nonempty directories alone.
    return removed
