#!/bin/sh
# Run from a checkout or via the installed HerdTeam CLI.
set -eu
umask 077
exec python3 -I - "$0" "$@" <<'PY'
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


def check(ok, message):
    if not ok:
        raise SystemExit(message)


def exists(path):
    return path.exists() or path.is_symlink()


def regular(path):
    return path.is_file() and not path.is_symlink()


def validate(config):
    check(isinstance(config, dict) and isinstance(config.get("roles"), dict)
          and config["roles"] and isinstance(config.get("models"), dict), "Invalid team configuration.")
    for name, role in config["roles"].items():
        check(isinstance(role, dict) and role.get("kind") in {"codex", "agy"}
              and role.get("model") in config["models"] and isinstance(role.get("skills"), list)
              and all(isinstance(s, str) and re.fullmatch(r"[A-Za-z0-9_.-]+", s) and s not in {".", ".."}
                      for s in role["skills"]), f"Invalid configuration for {name}.")


def merge(old, local, new):
    # Keep overrides and intentional deletions. Take new defaults for untouched fields.
    if local == old:
        return new
    if not all(isinstance(value, dict) for value in (old, local, new)):
        return local
    result = dict(new)
    for key in old.keys() - local.keys():
        result.pop(key, None)
    for key, value in local.items():
        if key in old and key in new:
            result[key] = merge(old[key], value, new[key])
        elif key not in old or value != old[key]:
            result[key] = value
    return result


def refresh(source):
    # Never pull into a parent repository, a fork, a feature branch or a dirty checkout.
    if not exists(source / ".git"):
        print("Using the local source directory (no Git checkout).")
        return

    def git(*args):
        return subprocess.check_output(["git", "-C", str(source), *args], text=True).strip()

    hint = " Use upgrade --local to install the current files without fetching."
    check("origin" in git("remote").splitlines(), "No origin remote." + hint)
    url = git("remote", "get-url", "origin")
    check(re.fullmatch(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)xkhronoz/herdteam(?:\.git)?/?",
                       url, re.IGNORECASE), "Automatic updates require the official HerdTeam origin." + hint)
    check(git("branch", "--show-current") == "main" and not git("status", "--porcelain"),
          "Automatic updates require a clean main branch." + hint)
    subprocess.run(["git", "-C", str(source), "pull", "--ff-only", "origin", "main"], check=True)
    # Execute the updated installer once, without a second fetch.
    os.execv("/bin/sh", ["sh", str(source / "install.sh"), "upgrade", "--local"])


def stage(source, dest, tmp, installed):
    for name in ("herdteam", "herd_environment.py", "herd_runtime.py", "herd_buildkit.py", "herd_cleanup.py", "team.json", "install.sh"):
        check(regular(source / name), f"Missing source file {name}.")
    config = json.loads((source / "team.json").read_text())
    validate(config)
    bundle = source / "skills"
    check(bundle.is_dir() and not bundle.is_symlink(), "Missing skills directory.")
    for path in bundle.rglob("*"):
        check(not path.is_symlink() and (path.is_file() or path.is_dir()), f"Unsafe skill path {path}.")
    for skill in {s for role in config["roles"].values() for s in role["skills"]}:
        doc = bundle / skill / "SKILL.md"
        check(regular(doc) and re.search(r"^name: " + re.escape(skill) + r"\s*$", doc.read_text(), re.M),
              f"Missing or invalid bundled skill {skill}.")
    shutil.copytree(bundle, tmp / "skills", ignore=shutil.ignore_patterns(
        "__pycache__", "*.pyc", "*.pyo", ".DS_Store", ".git", ".venv", ".env"))
    for name in ("herdteam", "herd_environment.py", "herd_runtime.py", "herd_buildkit.py", "herd_cleanup.py", "install.sh"):
        shutil.copyfile(source / name, tmp / name)
        (tmp / name).chmod(0o700)
    for name in ("herdteam", "herd_environment.py", "herd_runtime.py", "herd_buildkit.py", "herd_cleanup.py"):
        compile((tmp / name).read_bytes(), name, "exec")
    (tmp / ".source").write_text(str(source))
    shutil.copyfile(source / "team.json", tmp / ".defaults.json")
    if installed:
        previous = dest / ".defaults.json"
        old = json.loads(previous.read_text()) if regular(previous) else {}
        local = json.loads((dest / "team.json").read_text())
        validate(local)
        if not old:
            # Legacy installations have no baseline. Preserve their existing settings.
            old = {"models": {}, "roles": {}}
        config = merge(old, local, config)
        validate(config)
    if config == json.loads((tmp / ".defaults.json").read_text()):
        shutil.copyfile(tmp / ".defaults.json", tmp / "team.json")
    else:
        (tmp / "team.json").write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n")


def identical(left, right):
    def files(root):
        return {f.relative_to(root) for f in root.rglob("*") if f.is_file() or f.is_symlink()}
    paths = files(left)
    return paths == files(right) and all(regular(left / p) and
        (left / p).read_bytes() == (right / p).read_bytes() and
        os.access(left / p, os.X_OK) == os.access(right / p, os.X_OK) for p in paths)


def main():
    check(sys.version_info >= (3, 10), "Install Python 3.10 or later.")
    parser = argparse.ArgumentParser(prog="sh install.sh", description="Manage a user-local HerdTeam installation.")
    parser.add_argument("action", choices=("install", "upgrade", "uninstall"), nargs="?", default="install")
    parser.add_argument("--local", action="store_true", help="Upgrade using this checkout without fetching")
    args = parser.parse_args(sys.argv[2:])
    source = Path(sys.argv[1]).resolve().parent
    prefix = Path(os.environ.get("HERDTEAM_PREFIX") or Path.home() / ".local").expanduser()
    check(prefix.is_absolute(), "HERDTEAM_PREFIX must be an absolute path.")
    dest = prefix / "share/herdr-team"
    launcher = prefix / "bin/herdteam"
    installed = exists(launcher) or exists(dest)
    if installed:
        check(launcher.is_symlink() and launcher.resolve() == (dest / "herdteam").resolve()
              and dest.is_dir() and not dest.is_symlink()
              and regular(dest / "herdteam") and regular(dest / "team.json"),
              "Cannot verify this installation. Leaving existing files untouched.")
    if args.action == "uninstall" and not installed:
        print("HerdTeam is already uninstalled.")
        return
    if args.action != "uninstall":
        check(source != dest.resolve(), "Use the original checkout for installation.")
        if args.action == "upgrade" and not args.local:
            refresh(source)

    dest.parent.mkdir(parents=True, exist_ok=True)
    launcher.parent.mkdir(parents=True, exist_ok=True)
    with open(dest.parent / ".herdteam-install.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        check(installed == (exists(launcher) or exists(dest)), "Installation changed. Run the command again.")
        with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".herdteam-stage-") as folder:
            tmp = Path(folder) / "installation"
            if args.action != "uninstall":
                tmp.mkdir()
                stage(source, dest, tmp, installed)
                if installed and identical(dest, tmp):
                    print("HerdTeam is already up to date.")
                    return
            if installed:
                backup = Path(tempfile.mkdtemp(dir=dest.parent, prefix="herdr-team-backup.")) / "installation"
                dest.rename(backup)
            try:
                if args.action == "uninstall":
                    launcher.unlink()
                else:
                    tmp.rename(dest)
                    if not installed:
                        launcher.symlink_to(dest / "herdteam")
            except BaseException:
                if installed and not exists(dest):
                    backup.rename(dest)
                elif not installed and not exists(tmp) and exists(dest):
                    dest.rename(tmp)
                raise
    if installed:
        print(f"Previous installation saved in {backup}")
    if args.action == "uninstall":
        print("Uninstalled HerdTeam. Run data, worktrees and branches are unchanged.")
    else:
        print("Upgraded" if installed else "Installed", launcher)
        if str(launcher.parent) not in os.environ.get("PATH", "").split(os.pathsep):
            print(f"Add {launcher.parent} to PATH or use the absolute launcher path.")
        print("Run herdteam doctor to check the installation.")


try:
    main()
except (OSError, ValueError, subprocess.CalledProcessError) as exc:
    sys.exit(f"HerdTeam setup failed: {exc}")
PY
