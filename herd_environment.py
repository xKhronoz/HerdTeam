"""Local execution profiles, dependency snapshots and QA recovery. No provider calls."""
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET


MANAGERS = ("maven", "gradle", "npm", "pip")
BUILD_FILES = {"pom.xml": "maven", "build.gradle": "gradle", "build.gradle.kts": "gradle",
               "settings.gradle": "gradle", "gradle.lockfile": "gradle", "package.json": "npm",
               "package-lock.json": "npm", "pyproject.toml": "pip", "requirements.txt": "pip",
               "poetry.lock": "pip", "uv.lock": "pip", "Dockerfile": "docker", "go.mod": "go",
               "Cargo.toml": "cargo", ".terraform.lock.hcl": "terraform"}
TOOLS = {"maven": ("mvn", "java"), "gradle": ("gradle", "java"), "npm": ("node", "npm"),
         "pip": ("python3", "pip3"), "docker": ("docker",), "go": ("go",),
         "cargo": ("cargo",), "terraform": ("terraform",)}
DEFAULTS = dict(enabled=True, environment_retries=2, dependency_retries=2, flaky_test_retries=1,
                retry_backoff_seconds=15, cache_max_mb=2048, cache_days=30)
RETRY = {"DEPENDENCY_MISSING": "dependency_retries", "NETWORK_RESTRICTED": "dependency_retries",
         "RUNTIME_MISSING": "environment_retries", "ENVIRONMENT_FAILURE": "environment_retries",
         "FLAKY_TEST": "flaky_test_retries"}
CATEGORIES = set(RETRY) | {"CODE_DEFECT", "TEST_FAILURE", "PROVIDER_QUOTA", "PERMISSION_REQUIRED",
                           "PROVIDER_POLICY", "UNKNOWN"}
MAVEN_IMAGE = re.compile(r"\bmaven:[0-9.]+-eclipse-temurin-\d+(?:@sha256:[0-9a-f]{64})?\b")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def settings(config):
    custom = config.get("recovery", {})
    check(isinstance(custom, dict) and not set(custom).difference(DEFAULTS), "Invalid recovery settings")
    values = {**DEFAULTS, **custom}
    for key, value in values.items():
        if key == "enabled":
            check(type(value) is bool, "recovery.enabled must be a boolean")
        else:
            limit = 300 if key == "retry_backoff_seconds" else 1_000_000 if key.startswith("cache_") else 10
            check(type(value) is int and int(key.startswith("cache_")) <= value <= limit,
                  f"Invalid recovery setting {key}")
    return values


def blocked_rows(report):
    rows = report.get("results")
    return [r for r in rows if isinstance(r, dict) and r.get("status", "BLOCKED") == "BLOCKED"] if isinstance(rows, list) else []


def blocker_text(report):
    return " ".join([str(report.get("summary", "")), *[str(r.get("evidence", "")) for r in blocked_rows(report)]])


def jvm_blocked(report):
    return bool(re.search(r"\b(?:java|maven|mvn|jdk|javac)\b", blocker_text(report), re.I))


def docker_denied(report):
    text = blocker_text(report)
    return bool(re.search(r"docker.{0,65}(?:permission denied|access denied|socket denied|access is denied)|"
                          r"(?:permission denied|access denied).{0,65}docker", text, re.I))


def later_docker_access(report):
    """An agent observation can make an old probe stale, never grant access."""
    text = blocker_text(report)
    return (re.search(r"\b(?:approved|approval granted|after (?:normal |operator )?approval)\b", text, re.I)
            and re.search(r"(?:docker|images?).{0,65}(?:success|passed|accessible|succeeded)"
                          r"|successfully (?:inspected|built|ran).{0,30}(?:docker|images?)", text, re.I))


def classify(report):
    status = report.get("status")
    if status == "OK":
        return "OK"
    label = str(report.get("failure_category", report.get("blocker", ""))).upper()
    text = str(report.get("summary", "")).lower()
    for kind, pattern in (("PROVIDER_POLICY", "provider policy|safety policy"),
                          ("PERMISSION_REQUIRED", "permission required|needs approval|awaiting approval"),
                          ("PROVIDER_QUOTA", "usage limit|quota exhausted")):
        if label == kind or re.search(pattern, text):
            return kind
    if status == "FAIL":
        return "TEST_FAILURE" if label == "TEST_FAILURE" else "CODE_DEFECT"
    flags = {r.get("failure_category") for r in blocked_rows(report) if isinstance(r.get("failure_category"), str)}
    for flag in ("PROVIDER_POLICY", "PERMISSION_REQUIRED", "PROVIDER_QUOTA"):
        if flag in flags:
            return flag
    if label in CATEGORIES:
        return label
    if "RUNTIME_MISSING" in flags:
        return "RUNTIME_MISSING"
    if docker_denied(report):
        return "PERMISSION_REQUIRED"
    for kind in ("DEPENDENCY_MISSING", "NETWORK_RESTRICTED", "ENVIRONMENT_FAILURE", "FLAKY_TEST"):
        if kind in flags:
            return kind
    if image_blocked(report) or buildkit_blocked(report):
        return "DEPENDENCY_MISSING"
    patterns = (("DEPENDENCY_MISSING", r"(?:missing|absent|cannot resolve|unavailable).{0,80}(?:dependenc|bom|artifact|maven plugin)|(?:bom|dependenc|artifact|maven plugin).{0,70}(?:missing|absent|not cached|unavailable|not found)"),
                ("RUNTIME_MISSING", r"(?:java|jdk|mvn|maven|docker|node|python).{0,30}(?:not installed|command not found|runtime missing|unavailable|absent)"),
                ("ENVIRONMENT_FAILURE", r"docker daemon|cannot connect to docker|no space left on device"),
                ("NETWORK_RESTRICTED", r"network is unreachable|network restricted|network access denied"))
    return next((kind for kind, pattern in patterns if re.search(pattern, text)), "UNKNOWN")


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def file_hash(path, algorithm="sha256"):
    h = hashlib.new(algorithm)
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def machine():
    return platform.system() + "-" + platform.machine()


def scope(source, manager, origin="local"):
    check(manager in MANAGERS and re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", origin), "Invalid dependency source")
    repo = source.resolve()
    identity = (repo / ".git") if (repo / ".git").exists() else repo
    st = identity.stat()
    config = identity / "config"
    # Invalidate the namespace when the repository's remote configuration changes.
    config_id = file_hash(config) if regular(config) else None
    return digest([str(repo), st.st_dev, st.st_ino, config_id, machine(), manager, origin])


def directory(path):
    check(not path.is_symlink() and path.resolve() == path, f"Unsafe cache directory {path}")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def regular(path):
    return not path.is_symlink() and path.is_file() and path.stat().st_uid == os.getuid()


def maven_artifact(path, relative):
    if path.suffix not in (".jar", ".pom") or len(relative.parts) < 4:
        return False
    artifact, version = relative.parts[-3:-1]
    if not path.name.startswith(artifact + "-" + version) or "SNAPSHOT" in version.upper():
        return False
    marker = path.parent / "_remote.repositories"
    check(regular(marker) and marker.stat().st_size < 1_000_000 and
          path.name + ">central=" in marker.read_text().splitlines(), f"Expected Maven Central metadata for {relative}")
    for algo in ("sha512", "sha256", "sha1"):
        sidecar = path.with_name(path.name + "." + algo)
        if regular(sidecar) and sidecar.stat().st_size <= 4096:
            check((sidecar.read_text().split() or [""])[0].lower() == file_hash(path, algo),
                  f"Dependency checksum mismatch for {relative}")
            return True
    raise ValueError(f"No checksum for {relative}")


def artifact(manager, path, relative):
    """Import only dependency payloads. Ignore settings, logs and project outputs."""
    name = relative.as_posix()
    if manager == "npm":
        match = re.fullmatch(r"_cacache/content-v2/sha512/([a-f0-9]{2})/([a-f0-9]{2})/([a-f0-9]{124})", name)
        if match:
            check("".join(match.groups()) == file_hash(path, "sha512"), "Invalid npm content digest")
            return True
        # Do not expose cached HTTP request metadata or private registry URLs.
        return False
    if not re.fullmatch(r"[a-zA-Z0-9_+./-]+", name) or any(p.startswith(".") for p in relative.parts):
        return False
    if manager == "maven":
        return maven_artifact(path, relative)
    if manager == "gradle":
        if not re.fullmatch(r"caches/modules-2/files-2.1/[^/]+/[^/]+/[^/]+/[a-f0-9]{40}/[^/]+\.(jar|pom|module|aar)", name):
            return False
        check(path.parent.name == file_hash(path, "sha1"), "Invalid Gradle artifact digest")
        return True
    return manager == "pip" and path.suffix == ".whl" and len(path.stem.split("-")) >= 5


class Store:
    """Immutable generations serialized per repository, platform, package source and tool."""
    def __init__(self, state, source, manager, config, origin="local"):
        self.key = scope(source, manager, origin)
        self.path = state / "cache" / "projects" / self.key
        self.manager, self.origin, self.config = manager, origin, config

    @contextlib.contextmanager
    def locked(self):
        directory(self.path)
        lock = self.path / "cache.lock"
        check(not lock.is_symlink(), "Unsafe cache lock")
        with lock.open("r" if lock.exists() else "a") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            yield

    def generations(self):
        if not self.path.exists():
            return []
        check(self.path.resolve() == self.path, "Unsafe project cache")
        return sorted((p for p in self.path.iterdir() if re.fullmatch(r"g\d+-[a-f0-9]{10}", p.name)),
                      reverse=True)

    def manifest(self, generation):
        marker = generation / "manifest.json"
        check(generation.resolve() == generation and regular(marker) and marker.stat().st_size < 64_000_000,
              "Unsafe cache manifest")
        data = json.loads(marker.read_text())
        check(data["scope"] == self.key and digest(data["files"]) == data["digest"], "Invalid cache manifest")
        return data

    def verify(self, generation, target=None):
        info = self.manifest(generation)
        base = generation / "files"
        for name, expected in info["files"].items():
            check(not Path(name).is_absolute() and ".." not in Path(name).parts, "Unsafe cache entry")
            path = base / name
            check(path.is_relative_to(base) and path.resolve() == path and regular(path)
                  and file_hash(path) == expected, f"Invalid cached dependency {name}")
            if target is not None:
                out = target / name
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, out)
                check(file_hash(out) == expected, "Dependency changed while copying")
        return info

    def details(self, verify=False):
        if not self.path.exists():
            return []
        with self.locked():
            return [dict(generation=g.name, bytes=m["bytes"], count=len(m["files"]), digest=m["digest"],
                         created=m["created"], expired=self.expired(m)) for g in self.generations()
                    for m in [self.verify(g) if verify else self.manifest(g)]]

    def expired(self, manifest):
        return time.time() - manifest["created"] >= self.config["cache_days"] * 86400

    def import_paths(self, roots, *, extend=None):
        check(roots, "Specify a dependency directory")
        maximum = self.config["cache_max_mb"] * 1024 * 1024
        with self.locked(), tempfile.TemporaryDirectory(dir=self.path, prefix=".import-") as temp:
            stage = Path(temp) / "snapshot"
            directory(stage / "files")
            files, size = {}, 0
            if extend is not None:
                items = self.generations()
                check(self.manager == "maven" and items, "Expected an existing Maven snapshot.")
                base = self.verify(items[0])
                check(not self.expired(base) and base["digest"] == extend, "Maven snapshot changed during setup.")
                files, size = dict(base["files"]), base["bytes"]
                for name in files:
                    dest = stage / "files" / name
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    os.link(items[0] / "files" / name, dest)
            for root in roots:
                check(not root.is_symlink() and root.is_dir() and root.stat().st_uid == os.getuid(),
                      f"Use an owned dependency directory {root}")
                root = root.resolve()
                check(not self.path.is_relative_to(root) and not root.is_relative_to(self.path), "Recursive cache import")
                for folder, dirs, names in os.walk(root):
                    parent = Path(folder)
                    check(not any((parent / d).is_symlink() for d in dirs), "Refusing linked dependency directories")
                    for name in names:
                        path = parent / name
                        rel = path.relative_to(root)
                        check(not path.is_symlink(), "Refusing linked dependency files")
                        if not regular(path) or not artifact(self.manager, path, rel):
                            continue
                        key = rel.name if self.manager == "pip" else rel.as_posix()
                        checksum = file_hash(path)
                        if key in files:
                            check(files[key] == checksum, f"Conflicting artifacts for {key}")
                            continue
                        size += path.stat().st_size
                        check(size <= maximum and len(files) < 100000, "Dependency snapshot exceeds cache limit")
                        dest = stage / "files" / key
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(path, dest)
                        check(file_hash(dest) == checksum, "Dependency changed during import")
                        dest.chmod(0o400)
                        files[key] = checksum
            check(files, f"No supported {self.manager} dependencies found")
            now = int(time.time())
            info = dict(files=files, scope=self.key, manager=self.manager, origin=self.origin,
                        created=now, bytes=size, digest=digest(files))
            existing = self.generations()
            if existing and not self.expired(self.manifest(existing[0])) and self.manifest(existing[0])["digest"] == info["digest"]:
                return self.verify(existing[0])
            check(size + sum(self.manifest(g)["bytes"] for g in existing) <= maximum,
                  "Cache limit exceeded. Preview /cache prune or /cache clean before importing.")
            (stage / "manifest.json").write_text(json.dumps(info, sort_keys=True))
            stage.rename(self.path / f"g{time.time_ns()}-{secrets.token_hex(5)}")
            return info

    def materialize(self, target):
        if not self.path.exists():
            return None
        with self.locked():
            items = self.generations()
            if not items or self.expired(self.manifest(items[0])):
                return None
            directory(target.parent)
            check(not target.is_symlink() and not target.exists(), "Dependency workspace already exists")
            with tempfile.TemporaryDirectory(dir=target.parent) as scratch:
                tmp = directory(Path(scratch) / "files")
                info = self.verify(items[0], tmp)
                tmp.rename(target)
            return info["digest"]

    def remove(self, generations):
        with self.locked():
            valid = set(self.generations())
            for name in generations:
                path = self.path / name
                check(path in valid and path.resolve() == path, "Cache changed during cleanup")
                shutil.rmtree(path)


def pom_info(file):
    raw = file.read_bytes()
    if b"<!DOCTYPE" in raw.upper():
        return {}
    try:
        xml = ET.fromstring(raw)
    except ET.ParseError:
        return {}
    properties = {child.tag.split("}")[-1]: child.text for child in xml.findall("./{*}properties/*")}
    required = []
    for entry in xml.findall("./{*}dependencyManagement/{*}dependencies/{*}dependency"):
        if entry.findtext("{*}scope") != "import":
            continue
        group, name, version = [entry.findtext("{*}" + key, "") for key in ("groupId", "artifactId", "version")]
        if version.startswith("$" + "{"):
            version = properties.get(version[2:-1], "")
        if all(re.fullmatch(r"[\w.-]+", v or "") for v in (group, name, version)):
            required.append(f"{group.replace('.', '/')}/{name}/{version}/{name}-{version}.pom")
    return dict(boms=required, java=properties.get("maven.compiler.release", properties.get("java.version")))


def local_image(tag):
    """Query a local image only. Never pull or execute project commands during discovery."""
    if not shutil.which("docker") or not (os.getenv("DOCKER_HOST") or "unix://").startswith("unix://"):
        return None
    if (os.getenv("DOCKER_CONTEXT") or "default") not in ("default", "desktop-linux", "colima", "orbstack"):
        return None
    try:
        p = subprocess.run(["docker", "image", "inspect", "--format", "{{.Id}}", tag], timeout=4,
                           capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if not p.returncode and re.fullmatch(r"sha256:[0-9a-f]{64}", p.stdout.strip()):
            return p.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


def docker_command(cli, *args, timeout=6):
    """Use argv only. Never run project scripts or pass registry output back to a prompt."""
    try:
        with tempfile.TemporaryDirectory() as cwd:
            return subprocess.run([cli, *args], cwd=cwd, timeout=timeout, capture_output=True,
                                  text=True, errors="replace", stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("Docker unavailable or timed out. Check Docker Desktop and retry.") from exc


def pull_target():
    """Pin the same local engine for the preview, pull and subsequent inspection."""
    cli = shutil.which("docker")
    check(cli and Path(cli).is_absolute(), "Docker CLI unavailable. Check PATH.")
    cli = str(Path(cli).resolve())
    context = os.getenv("DOCKER_CONTEXT")
    check(context in (None, "", "default", "desktop-linux", "colima", "orbstack"),
          "Use a supported local Docker context for image setup.")
    host = os.getenv("DOCKER_HOST") if not context else None
    if not host:
        result = docker_command(cli, "context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
        check(not result.returncode, "Cannot inspect the Docker context. Check Docker Desktop.")
        host = result.stdout.strip()
    check(host.startswith("unix:///") and host.isprintable(), "Image setup requires a local Docker socket.")
    return cli, host


def inspect_for_pull(target, tag):
    cli, host = target
    result = docker_command(cli, "--host", host, "image", "inspect", "--format", "{{.Id}}", tag)
    if not result.returncode:
        value = result.stdout.strip()
        check(re.fullmatch(r"sha256:[0-9a-f]{64}", value), "Docker returned an invalid image ID.")
        return value
    if re.search(r"permission denied|operation not permitted|access denied", result.stderr, re.I):
        raise ValueError("Supervisor Docker access denied. Check Docker access in this terminal.")
    check(re.search(r"no such (?:image|object)\b", result.stderr, re.I),
          "Could not confirm image absence. Check Docker Desktop and the active context.")
    return None


def pull_approved_image(target, tag):
    """The caller has confirmed this exact Dockerfile reference on this engine."""
    check(target == pull_target(), "Docker target changed. Preview recovery again.")
    check(base_images("FROM " + tag) == [tag], "Invalid Dockerfile image.")
    image = inspect_for_pull(target, tag)
    if image:
        return image
    cli, host = target
    result = docker_command(cli, "--host", host, "image", "pull", "--quiet", tag, timeout=600)
    check(not result.returncode, f"Docker pull failed for {tag}. Check registry access and image availability.")
    image = inspect_for_pull(target, tag)
    check(image, f"Docker could not verify {tag} after the pull.")
    return image


def base_images(dockerfile):
    """Resolve literal FROM tags and simple ARG defaults without evaluating a build."""
    defaults = {}
    tags = []
    for line in dockerfile.splitlines():
        arg = re.fullmatch(r"\s*ARG\s+(\w+)=(\S+)\s*", line, re.I)
        if arg:
            defaults[arg[1]] = arg[2]
        source = re.match(r"\s*FROM\s+(?:--platform=\S+\s+)?(\S+)", line, re.I)
        if not source:
            continue
        ref = source[1]
        variable = re.fullmatch(r"\$(?:\{(\w+)\}|(\w+))", ref)
        if variable:
            ref = defaults.get(variable[1] or variable[2], "")
        if (ref not in tags and len(ref) <= 256 and
                re.fullmatch(r"[a-z0-9][a-z0-9./_-]*(?::[\w.-]+(?:@sha256:[0-9a-f]{64})?|@sha256:[0-9a-f]{64})", ref)):
            tags.append(ref)
        if len(tags) == 12:
            break
    return tags


def profiles(paths):
    output, images = [], {}
    for name, repo in paths.items():
        for folder, dirs, files in os.walk(repo):
            parent = Path(folder)
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in {
                "node_modules", "target", "vendor", "__pycache__", "dist", "build", "venv"})
            if len(parent.relative_to(repo).parts) >= 5:
                dirs.clear()
            inputs, tools = {}, set()
            for f in sorted(set(files).intersection(BUILD_FILES)):
                path = parent / f
                if not regular(path) or path.stat().st_size > 8_000_000:
                    continue
                inputs[f] = file_hash(path)
                tools.add(BUILD_FILES[f])
            if not inputs:
                continue
            info = dict(repository=name, directory=parent.relative_to(repo).as_posix(), tools=sorted(tools),
                        binaries={t: shutil.which(t) for k in sorted(tools) for t in TOOLS[k]},
                        manifests=inputs, platform=machine())
            if "pom.xml" in inputs:
                info.update(pom_info(parent / "pom.xml"))
                info.update(offline_verify=["mvn", "-B", "-o", "-ntp", "-Dsun.net.httpserver.nodelay=true",
                                            "-Dmaven.repo.local=/work/repository", "clean", "verify"])
            if "Dockerfile" in inputs:
                tags = base_images((parent / "Dockerfile").read_text(errors="replace"))
                for tag in tags:
                    if tag not in images:
                        images[tag] = local_image(tag) if len(images) < 24 else None
                info["base_images"] = {tag: images[tag] for tag in tags}
                for tag in tags:
                    if MAVEN_IMAGE.fullmatch(tag):
                        info.update(image=tag, image_id=images[tag])
                        break
            info["fingerprint"] = digest(info)
            output.append(info)
    return output


def history(state, sha):
    """Only validated QA on this exact candidate can suggest legacy inputs."""
    hints, notes = [], []
    for key, job in reversed(list(state["jobs"].items())):
        report = job.get("reply", {})
        if (job["role"] != "qa" or report.get("status") != "OK" or report.get("sha") != sha
                or job["sha"] != sha):
            continue
        text = json.dumps(report.get("results", []))
        image = MAVEN_IMAGE.search(text)
        if image or "maven" in text.lower():
            notes.append(dict(source=key, sha=sha, at=job.get("finished_at"), tool="maven",
                              image=image[0] if image else None, offline=bool(re.search(r"\s-o\b", text)),
                              clean_verify="clean verify" in text))
        for raw in re.findall(r"(?:/private)?/tmp/[\w.+-]+(?:/[\w.+-]+)*", text):
            path = Path(raw.rstrip("."))
            if (".." in path.parts or not path.is_dir() or path.is_symlink()
                    or path.stat().st_uid != os.getuid() or not (path / "org/apache").is_dir()):
                continue
            if path.name != "repository" and "maven" not in path.name.lower():
                continue
            resolved = path.resolve()
            if resolved.is_relative_to(Path("/tmp").resolve()) and str(resolved) not in hints:
                hints.append(str(resolved))
    return hints, notes


def latest_sha(state):
    for j in reversed(list(state["jobs"].values())):
        if j["role"] == "qa":
            return j["sha"]
    return state.get("candidate") or state["base"]


def stores(team, profiles, config, origin="local"):
    return {(p["repository"], manager): Store(team.root.parent, team.sources[p["repository"]], manager, config, origin)
            for p in profiles for manager in p["tools"] if manager in MANAGERS}


def inspect(team, config, sha=None, *, verify=False, target=None, paths=None, origin="local"):
    sha = sha or latest_sha(team.s)
    plans = profiles(paths if paths is not None else team.paths(team.tree))
    available = stores(team, plans, config, origin)
    caches, issues, copies = [], [], []
    for (repo, tool), store in available.items():
        items = store.details(verify=verify and target is None)
        if items:
            caches.append(dict(repository=repo, manager=tool, generations=items))
        if not items or items[0]["expired"]:
            issues.append(f"{repo or team.repo.name} · {tool} · no current managed cache")
            continue
        if target:
            dest = target / store.key[:16] / tool
            checksum = store.materialize(dest)
            check(checksum, "Dependency cache changed before dispatch")
            copies.append(dict(repository=repo, manager=tool, directory=str(dest), digest=checksum))
        if tool == "maven":
            with store.locked():
                newest = store.generations()
                check(newest, "Cache removed during preflight")
                files = store.manifest(newest[0])["files"]
            for plan in plans:
                if plan["repository"] == repo:
                    for pom in plan.get("boms", []):
                        if pom not in files:
                            issues.append(f"Missing Maven BOM {pom}")
    for p in plans:
        for tag, identity in p.get("base_images", {}).items():
            if not identity:
                issues.append(f"Local image unavailable or unconfirmed · {tag}")
        issues.extend(f"Host tool not found · {name}" for name, binary in p["binaries"].items() if not binary)
    hints, observations = history(team.s, sha)
    return dict(profiles=plans, issues=sorted(set(issues)), caches=caches, copies=copies,
                suggestions=hints, observations=observations, sha=sha, checked_at=int(time.time()))


def buildkit_blocked(report):
    text = blocker_text(report)
    return bool(re.search(r"buildkit|cache mount|/root/\.m2/repository", text, re.I)
                and re.search(r"\b(?:maven|mvn|boms?)\b|/root/\.m2", text, re.I)
                and re.search(r"missing|absent|not cached|cannot resolve|lacks?|unavailable|not found", text, re.I))


def image_blocked(report):
    if buildkit_blocked(report):
        return False
    return bool(re.search(r"\b(?:image|tag)\b.{0,60}(?:unavailable|absent|missing|not found)|"
                          r"(?:missing|unavailable).{0,40}\b(?:image|tag)\b", blocker_text(report), re.I))


def required_images(report, info):
    if not image_blocked(report):
        return {}
    text = blocker_text(report)
    images = {tag: value for p in info["profiles"] for tag, value in p.get("base_images", {}).items()}
    return {tag: value for tag, value in images.items()
            if re.search(r"(?<![\w./:-])" + re.escape(tag) + r"(?![\w.@-])", text)}


def check_recovery(report, info):
    category = classify(report)
    check(category in RETRY, f"{category} requires inspection. Automatic environment recovery is unavailable.")
    text = blocker_text(report)
    if image_blocked(report):
        images = required_images(report, info)
        check(images, "Confirm the exact Dockerfile image locally. Inspect /env check.")
        for tag in images:
            check(images[tag], f"Required local image unconfirmed · {tag}. Make it available before /recover.")
        if category == "DEPENDENCY_MISSING" and not re.search(r"\bboms?\b|\bartifacts?\b|\bdependenc(?:y|ies)\b", text, re.I):
            return category
    if category in ("DEPENDENCY_MISSING", "NETWORK_RESTRICTED"):
        active = {c["manager"] for c in info["caches"] if not c["generations"][0]["expired"]}
        needed = {tool for tool, pattern in (("maven", r"maven|\bbom|\bmvn"), ("gradle", "gradle"),
                                              ("npm", r"\bnpm\b"), ("pip", r"\bpip\b|wheel"))
                  if re.search(pattern, str(report.get("summary", "")), re.I)}
        check(active and needed.issubset(active), "No matching managed dependencies. Import a trusted cache first.")
        if "maven" in needed:
            check(not any(issue.startswith("Missing Maven BOM") for issue in info["issues"]),
                  "The imported Maven cache still lacks required BOMs.")
    if category == "RUNTIME_MISSING":
        runtime = info.get("runtime", {})
        if runtime.get("required") and jvm_blocked(report):
            check(runtime.get("status") == "ok", "Validate the JDK and Maven first. Inspect /env check.")
        else:
            check(info["profiles"] and not any(i.startswith("Host tool") for i in info["issues"]),
                  "Required runtime unavailable. Inspect /env check.")
    return category


def register(state):
    rows = []
    for key, job in state["jobs"].items():
        if job["role"] not in ("qa", "review", "review-codex", "security"):
            continue
        report = job.get("reply", {})
        rows.append(dict(job=key, sha=job["sha"], status=report.get("status", "pending"),
                         focused=bool(job.get("focused")), required=job.get("required_checks", []),
                         results=report.get("results", []), category=classify(report),
                         environment=job.get("environment_id"), source="agent", reusable=False))
    return rows + state.get("verified_checks", [])



def maven_receipt(plan, sha, environment_id, required):
    """The resolved image, command, full workspace and dependencies all bind the evidence."""
    inputs = dict(sha=sha, repository=plan["repository"], directory=plan["directory"], required=required,
                  runtime=plan["image_id"], environment=environment_id, command=plan["offline_verify"],
                  platform=plan["platform"], isolation="offline-v1")
    return dict(inputs, fingerprint=digest(inputs), job="Maven clean verify", source="supervisor")


def offline_verify(repo, plan, sha, dependencies):
    """Explicit operator action. Only committed sources and a private cache enter the container."""
    import tarfile
    image = plan["image_id"]
    check(re.fullmatch(r"sha256:[a-f0-9]{64}", image or ""), "The pinned Maven image is unavailable.")
    revision = sha[plan["repository"]] if isinstance(sha, dict) else sha
    tree = revision if plan["directory"] == "." else revision + ":" + plan["directory"]
    check(re.fullmatch(r"[0-9a-f]{40,64}", revision), "Invalid candidate revision")
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        with (scratch / "sources.tar").open("wb") as files:
            result = subprocess.run(["git", "-C", str(repo), "archive", "--format=tar", tree],
                                    stdout=files, timeout=90, stderr=subprocess.DEVNULL)
            check(not result.returncode, "Cannot export the selected Maven module")
        with tarfile.open(scratch / "sources.tar") as files:
            check(all((m.isfile() or m.isdir()) and not Path(m.name).is_absolute()
                      and ".." not in Path(m.name).parts for m in files), "Unsupported links in Maven build inputs")
        with tarfile.open(scratch / "inputs.tar", "w") as archive:
            archive.add(scratch / "sources.tar", arcname="sources.tar")
            archive.add(dependencies, arcname="repository")
        argv = ["docker", "run", "--rm", "--pull=never", "--network=none", "--read-only",
                "--cap-drop=ALL", "--security-opt=no-new-privileges", "--user=10001:10001",
                "--tmpfs=/work:rw,uid=10001,gid=10001", "--tmpfs=/tmp:rw,mode=1777",
                "--workdir=/work", "--env=HOME=/work", "--env=MAVEN_OPTS=-Duser.home=/work",
                "--entrypoint=/bin/sh", "-i", image, "-ec",
                'tar xf - && mkdir project && cd project && tar xf ../sources.tar && exec "$@"',
                "verify", *plan["offline_verify"]]
        with (scratch / "inputs.tar").open("rb") as stream, (scratch / "output").open("wb") as log:
            result = subprocess.run(argv, stdin=stream, stdout=log, stderr=subprocess.STDOUT, timeout=1800)
        check(not result.returncode, "Offline Maven verification failed. No reusable evidence recorded.")
        totals = []
        with (scratch / "output").open(errors="replace") as lines:
            for line in lines:
                match = re.search(r"Tests run: (\d+), Failures: (\d+), Errors: (\d+), Skipped: (\d+)\s*$", line)
                if match:
                    totals.append(list(map(int, match.groups())))
        check(totals and totals[-1][0] > 0 and not any(totals[-1][1:]),
              "No clean test summary. No reusable evidence recorded.")
        return dict(exit=0, tests=totals[-1][0], log_sha256=file_hash(scratch / "output"))
