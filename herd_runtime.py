"""Local tool discovery and job-local launcher. Also runs inside an agent's own sandbox."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


TOOLS = {"java": ("java", "javac"), "maven": ("mvn",)}
STATES = {"ok", "missing", "denied", "unavailable", "mismatch", "unconfirmed", "not_requested"}


def file_id(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for part in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(part)
    return h.hexdigest()


def identity(home, kind):
    """Reject launchers owned by another account, replaced links and writable installations."""
    root = Path(home)
    if not root.is_absolute() or ":" in str(root) or not str(root).isprintable():
        return None
    try:
        if root.resolve() != root or not root.is_dir():
            return None
        files = [root / "bin" / name for name in TOOLS[kind]]
        if any(not path.is_file() or not os.access(path, os.X_OK) for path in files):
            return None
        if kind == "maven":
            files.extend(sorted((root / "lib").glob("maven-core-*.jar")))
        elif (root / "release").exists():
            files.append(root / "release")
        for path in [root, root / "bin", *files]:
            stat = path.stat()
            if path.resolve() != path or stat.st_uid not in (0, os.getuid()) or stat.st_mode & 0o022:
                return None
        return {"home": str(root), "files": {str(p.relative_to(root)): file_id(p) for p in files}}
    except (OSError, RuntimeError):
        return None


def suggested_homes(run_id):
    """Run-specific scratch tools are proposals. Never execute them on discovery."""
    if not re.fullmatch("[a-f0-9]{8}", run_id):
        return {}
    root = Path("/tmp").resolve() / f"herdr-{run_id}-tools"
    if (not root.is_dir() or root.is_symlink() or root.stat().st_uid != os.getuid()
            or root.stat().st_mode & 0o022):
        return {}
    found = {}
    for kind, patterns in (("java", ("*/Contents/Home", "*/*.jdk/Contents/Home", "jdk-*", "zulu*")),
                           ("maven", ("apache-maven-*", "maven-*"))):
        for pattern in patterns:
            for path in sorted(root.glob(pattern), reverse=True):
                item = identity(path, kind)
                if item:
                    found[kind] = item
                    break
            if kind in found:
                break
    return found


def candidates(kind):
    variable = "JAVA_HOME" if kind == "java" else "MAVEN_HOME"
    override = os.getenv("HERDTEAM_" + variable)
    if override:
        yield Path(override).expanduser()
        return
    for key in ([variable] if kind == "java" else [variable, "M2_HOME"]):
        if os.getenv(key):
            yield Path(os.environ[key]).expanduser()
    launcher = shutil.which(TOOLS[kind][0])
    if launcher and Path(launcher).is_absolute() and launcher != "/usr/bin/java":
        home = Path(launcher).resolve().parent.parent
        if home.is_relative_to("/usr") or home.is_relative_to("/opt"):
            yield home
    yield Path.home() / ".sdkman/candidates" / kind / "current"
    if kind == "java":
        for root in (Path.home() / "Library/Java/JavaVirtualMachines", Path("/Library/Java/JavaVirtualMachines"),
                     Path("/usr/lib/jvm")):
            yield from sorted(root.glob("*/Contents/Home" if root.name != "jvm" else "*"), reverse=True)
        for prefix in ("/opt/homebrew/opt", "/usr/local/opt"):
            yield from sorted(Path(prefix).glob("openjdk*/libexec/openjdk.jdk/Contents/Home"), reverse=True)
    else:
        for path in ("/opt/homebrew/opt/maven/libexec", "/usr/local/opt/maven/libexec", "/usr/share/maven",
                     "/opt/maven", "/usr/local/apache-maven"):
            yield Path(path)
        yield from sorted(Path("/opt").glob("apache-maven-*"), reverse=True)


def process_env(selection):
    env = os.environ.copy()
    bins = []
    for kind, item in selection.items():
        home = item["home"]
        if identity(home, kind) != item:
            raise ValueError(f"{kind} installation changed or is inaccessible. Run /env check.")
        env[kind.upper() + "_HOME"] = home
        bins.append(str(Path(home) / "bin"))
    env["PATH"] = os.pathsep.join([*bins, env.get("PATH", os.defpath)])
    if "maven" in selection:
        env["MAVEN_SKIP_RC"] = "true"
        env["M2_HOME"] = selection["maven"]["home"]
    return env


def probe(args, env):
    try:
        with tempfile.TemporaryDirectory() as cwd:
            p = subprocess.run(args, cwd=cwd, stdin=subprocess.DEVNULL, env=env, timeout=8,
                               capture_output=True, text=True, errors="replace")
        text = p.stdout + "\n" + p.stderr
        if not p.returncode:
            return "ok", text
        if re.search(r"permission denied|operation not permitted|access denied", text, re.I):
            return "denied", ""
        return "unavailable", ""
    except FileNotFoundError:
        return "missing", ""
    except PermissionError:
        return "denied", ""
    except (OSError, subprocess.TimeoutExpired):
        return "unavailable", ""


def tool_versions(selection, target):
    env = process_env(selection)
    for name in ("JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "_JAVA_OPTIONS", "MAVEN_OPTS", "MAVEN_ARGS",
                 "MAVEN_BASEDIR", "CLASSPATH", "MAVEN_PROJECTBASEDIR"):
        env.pop(name, None)
    versions = {}
    for kind, item in selection.items():
        for name in TOOLS[kind]:
            state, text = probe([str(Path(item["home"]) / "bin" / name), "-version"], env)
            if state != "ok":
                return state, versions
            match = re.search({"java": r'version "([\d._+-]+)', "javac": r"javac ([\d._+-]+)",
                               "mvn": r"Apache Maven ([\d.]+)"}[name], text)
            if not match:
                return "mismatch", versions
            versions[name] = match[1]
            if name == "mvn":
                version = re.search(r"Java version: ([\d._+-]+)", text)
                if not version or version[1].split(".")[0] != versions.get("java", "").split(".")[0]:
                    return "mismatch", versions
    if "java" in versions:
        major = versions["java"].split(".")[0]
        if major != versions["javac"].split(".")[0] or int(major) < target:
            return "mismatch", versions
    return "ok", versions


def discover(plans, run_id, sources, approved=None):
    """Only operator-selected or conventional installed tools may run host probes."""
    tools = {name for p in plans for name in p["tools"]}
    target = max((int(p["java"]) for p in plans if re.fullmatch(r"[1-9]\d?", str(p.get("java")))), default=0)
    required = ["java", "maven"] if "maven" in tools else ["java"] if "gradle" in tools else []
    info = dict(target=target, required=required, selection={}, versions={}, suggestions={},
                images=sorted({tag for p in plans for tag in p.get("base_images", {})}),
                docker="docker" in tools, status="not_requested" if not required else "missing")
    if not required:
        return info
    suggestions = suggested_homes(run_id)
    seen = set()
    for kind in required:
        choices = []
        if approved and kind in approved:
            item = approved[kind]
            if item == suggestions.get(kind) and item == identity(item["home"], kind):
                choices.append(Path(item["home"]))
        for path in candidates(kind):
            try:
                if not path.is_absolute():
                    continue
                resolved = path.resolve()
                if (any(resolved.is_relative_to(repo) for repo in sources)
                        or any((p / ".git").exists() for p in (resolved, *resolved.parents))):
                    continue
                if not os.getenv("HERDTEAM_" + kind.upper() + "_HOME") and (
                        resolved.is_relative_to(Path("/tmp").resolve())
                        or resolved.is_relative_to(Path(tempfile.gettempdir()).resolve())):
                    continue
                if resolved not in choices:
                    choices.append(resolved)
            except (OSError, RuntimeError):
                continue
        for home in choices:
            if (home, kind) in seen:
                continue
            seen.add((home, kind))
            item = identity(home, kind)
            if not item:
                continue
            selection = {**info["selection"], kind: item}
            try:
                state, versions = tool_versions(selection, target)
            except ValueError:
                state, versions = "mismatch", {}
            info["status"] = state
            if state == "ok":
                info.update(selection=selection, versions=versions)
                break
        if kind not in info["selection"]:
            if info["status"] == "ok":
                info["status"] = "missing"
            break
    info["suggestions"] = {k: v for k, v in suggestions.items() if k in required and k not in info["selection"]}
    return info


def agent_check(config):
    """Called by the agent, never by the supervisor on its behalf."""
    runtime = config["runtime"]
    try:
        state, versions = tool_versions(runtime["selection"], runtime["target"])
    except ValueError:
        state, versions = "mismatch", {}
    if not runtime["required"]:
        state = "not_requested"
    elif state == "ok" and versions != runtime["versions"]:
        state = "mismatch"
    elif state == "ok" and runtime["status"] != "ok":
        state = runtime["status"]
    docker = "not_requested"
    if runtime["docker"]:
        if (not (os.getenv("DOCKER_HOST") or "unix://").startswith("unix://")
                or (os.getenv("DOCKER_CONTEXT") or "default") not in ("default", "desktop-linux", "colima", "orbstack")):
            docker = "unconfirmed"
        else:
            docker, _ = probe(["docker", "version", "--format", "{{.Server.Version}}"], os.environ.copy())
    images = {}
    if docker == "ok":
        for tag in runtime.get("images", []):
            state_image, output = probe(["docker", "image", "inspect", "--format", "{{.Id}}", tag],
                                        os.environ.copy())
            images[tag] = output.strip() if re.fullmatch(r"sha256:[0-9a-f]{64}", output.strip()) else state_image
    return dict(id=config["id"], sha=config["sha"], runtime=state, versions=versions, docker=docker,
                images=images)


def main():
    root = Path(__file__).resolve().parent
    config = json.loads((root / "runtime.json").read_text())
    args = sys.argv[1:]
    if args == ["check"]:
        result = agent_check(config)
        with tempfile.NamedTemporaryFile(mode="w", dir=root, delete=False) as stream:
            json.dump(result, stream)
        Path(stream.name).replace(root / "agent-check.json")
        print(json.dumps(result))
        return
    if not args or args[0] not in ("java", "javac", "mvn"):
        raise SystemExit("Use check, java, javac or mvn.")
    kind = "maven" if args[0] == "mvn" else "java"
    selection = config["runtime"]["selection"]
    if kind not in selection:
        raise SystemExit("No validated installation. Inspect /env check.")
    executable = Path(selection[kind]["home"]) / "bin" / args[0]
    if kind == "maven":
        args.insert(1, "-o")
        if config.get("repository"):
            args.insert(2, "-Dmaven.repo.local=" + config["repository"])
    os.execve(executable, args, process_env(selection))


if __name__ == "__main__":
    main()
