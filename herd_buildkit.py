"""Prepare an isolated BuildKit Maven cache from an approved project snapshot."""
import hashlib
import http.client
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import xml.etree.ElementTree as ET


CENTRAL = "repo.maven.apache.org"
TARGET = "/root/.m2/repository"
PERMISSIONS = "runtime-readable-v1"


def runtime_user(text):
    """Only emit numeric identities into the generated probe, never Dockerfile expressions."""
    user = None
    for line in text.replace("\\\n", " ").splitlines():
        fields = line.split()
        if fields and fields[0].upper() == "FROM":
            user = None
        elif fields and fields[0].upper() == "USER":
            user = fields[1] if len(fields) == 2 else "unresolved"
    return user


def probes(users):
    result = set()
    for user in users.values():
        if user and re.fullmatch(r"[0-9]{1,10}(:[0-9]{1,10})?", user):
            uid, _, gid = user.partition(":")
            if 0 < int(uid) <= 2147483647 and int(gid or uid) <= 2147483647:
                result.add(f"{int(uid)}:{int(gid or uid)}")
                continue
        result.add("65534:65534")
    return sorted(result)


def check(ok, message):
    if not ok:
        raise ValueError(message)


def mounts(text):
    result = set()
    for line in text.replace("\\\n", " ").splitlines():
        if not re.match(r"^\s*RUN\s", line, re.I):
            continue
        for spec in re.findall(r"--mount=([^\s]+)", line):
            opts = dict(part.split("=", 1) for part in spec.split(",") if "=" in part)
            if opts.get("type") != "cache" or opts.get("target") != TARGET:
                continue
            cache_id = opts.get("id", TARGET)
            check(cache_id == TARGET or re.fullmatch(r"[a-zA-Z0-9_.-]{1,128}", cache_id),
                  "Unsupported Maven cache ID. Use a literal cache ID.")
            check(opts.get("sharing", "shared") in ("shared", "locked") and "from" not in opts,
                  "Expected a writable shared or locked Maven cache mount.")
            result.add(cache_id)
    return sorted(result)


def permission_failure(report, required):
    """Recognize a measured private-cache failure, never just a missing class."""
    rows = report.get("results")
    if (report.get("status") != "FAIL" or report.get("blocker") or report.get("failure_category")
            or not required or not isinstance(rows, list) or len(rows) != len(required)
            or not all(isinstance(r, dict) and isinstance(r.get("check"), str)
                       and type(r.get("exit")) is int and isinstance(r.get("command"), str)
                       and r["command"] and isinstance(r.get("evidence"), str) and r["evidence"] for r in rows)
            or sorted(r["check"] for r in rows) != sorted(required)):
        return False
    measured = False
    for row in rows:
        status, evidence = row.get("status"), row["evidence"].lower()
        if row.get("failure_category") not in (None, "ENVIRONMENT_FAILURE"):
            return False
        if status == "OK" and row["exit"] == 0:
            continue
        if status == "BLOCKED" and "smoke" in row["command"].lower() and re.search(
                r"noclassdeffounderror|unreadable|packaging defect", evidence):
            continue
        if (status != "FAIL" or not row["exit"] or "docker build" not in row["command"].lower()
                or ".jar" not in evidence or "cache" not in evidence
                or not re.search(r"\b(?:mode\s+)?0?[46]00\b", evidence)
                or not re.search(r"unreadable|cannot read|not readable", evidence)
                or not re.search(r"\buid\s*[:= ]\s*[1-9]\d*\b|non-root", evidence)):
            return False
        measured = True
    return measured


def coordinates(raw):
    """Consider only literal release artifacts declared by the committed module."""
    check(b"<!DOCTYPE" not in raw.upper(), "Unsupported Maven document type.")
    try:
        pom = ET.fromstring(raw)
    except ET.ParseError as error:
        raise ValueError("Cannot parse the Maven project.") from error
    props = {p.tag.split("}")[-1]: p.text or "" for p in pom.findall("./{*}properties/*")}
    paths = set()
    for query in ("./{*}dependencyManagement/{*}dependencies/{*}dependency",
                  "./{*}dependencies/{*}dependency", "./{*}build/{*}plugins/{*}plugin", "./{*}parent"):
        for entry in pom.findall(query):
            if "dependencyManagement" in query and entry.findtext("{*}scope") != "import":
                continue
            group, name, version = [entry.findtext("{*}" + k, "") for k in ("groupId", "artifactId", "version")]
            if version.startswith("$" + "{") and version.endswith("}"):
                version = props.get(version[2:-1], "")
            if not all(re.fullmatch(r"[A-Za-z0-9_+-][A-Za-z0-9_.+-]*", part) for part in
                       [*group.split("."), name, version]) or "SNAPSHOT" in version.upper() or version in ("LATEST", "RELEASE"):
                continue
            stem = f"{group.replace('.', '/')}/{name}/{version}/{name}-{version}"
            paths.add(stem + ".pom")
            if ("dependencyManagement" not in query and "parent" not in query
                    and entry.findtext("{*}type", "jar") == "jar" and entry.find("{*}classifier") is None):
                paths.add(stem + ".jar")
    return paths


def committed(repo, sha, profile, name):
    path = (Path(profile["directory"]) / name).as_posix()
    result = subprocess.run(["git", "-C", str(repo), "cat-file", "blob", f"{sha}:{path}"],
                            capture_output=True, timeout=30)
    check(not result.returncode and hashlib.sha256(result.stdout).hexdigest() == profile["manifests"][name],
          f"Build input must match the committed file · {path}")
    return result.stdout


def related(profiles, repo, folder):
    for profile in profiles:
        path = Path(profile["directory"])
        if profile["repository"] != repo or "Dockerfile" not in profile["manifests"] or not path.is_relative_to(folder):
            continue
        if path == folder or set(path.relative_to(folder).parts).intersection({"test", "tests", "smoke", "integration"}):
            yield profile


def prepare(env, team, info, config):
    profiles = info["profiles"]
    modules = [p for p in profiles if p.get("image") and "pom.xml" in p["manifests"]]
    check(len(modules) == 1, "Expected one Maven module with a supported BuildKit cache. Inspect /env check.")
    module = modules[0]
    repo, folder = module["repository"], Path(module["directory"])
    sha = info["sha"][repo] if repo is not None else info["sha"]
    root = team.paths(team.tree)[repo]
    pom = committed(root, sha, module, "pom.xml")
    files, images, ids, users = {}, {}, set(), {}
    for p in related(profiles, repo, folder):
        path = Path(p["directory"])
        raw = committed(root, sha, p, "Dockerfile")
        name = (path / "Dockerfile").as_posix()
        files[name] = p["manifests"]["Dockerfile"]
        text = raw.decode(errors="replace")
        users[name] = runtime_user(text)
        ids.update(mounts(text))
        images.update(p["base_images"])
    check(ids and len(ids) <= 8 and module["image"] in images, "No compatible Maven cache mounts.")
    store = env.Store(team.root.parent, team.sources[repo], "maven", config)
    check(store.path.is_dir(), "Import a trusted Maven cache before preparing BuildKit.")
    with store.locked():
        generations = store.generations()
        check(generations, "Import a trusted Maven cache before preparing BuildKit.")
        snapshot = store.manifest(generations[0])
        check(not store.expired(snapshot), "Refresh the expired Maven snapshot before preparing BuildKit.")
    missing = sorted(coordinates(pom).difference(snapshot["files"]))
    check(len(missing) <= 64, "Import a more complete Maven snapshot before setup.")
    check(set(module.get("boms", [])).issubset(set(snapshot["files"]).union(missing)),
          "Import the missing BOMs from a trusted cache before setup.")
    return dict(repository=repo, directory=folder.as_posix(), dockerfiles=files, mounts=sorted(ids),
                pom=module["manifests"]["pom.xml"], images=images, builder=module["image"],
                artifacts=len(snapshot["files"]), permissions=PERMISSIONS, runtime_users=users,
                cache=snapshot["digest"], downloads=missing,
                namespace="herdteam-" + env.digest([PERMISSIONS, store.key, folder.as_posix(), snapshot["digest"]])[:32])


def fetch(path, limit):
    # A fixed HTTPS host, no user settings, redirects, repository scripts or agent URLs.
    connection = http.client.HTTPSConnection(CENTRAL, timeout=30)
    try:
        connection.request("GET", "/maven2/" + path)
        response = connection.getresponse()
        if response.status == 404:
            return None
        check(response.status == 200, f"Maven Central returned {response.status} for {path}")
        data = response.read(limit + 1)
        check(0 < len(data) <= limit, f"Invalid artifact size · {path}")
        return data
    except (OSError, http.client.HTTPException) as error:
        raise ValueError(f"Maven Central unavailable for {path}") from error
    finally:
        connection.close()


def download(store, plan, guard):
    with tempfile.TemporaryDirectory() as tmp:
        remaining = min(store.config["cache_max_mb"], 256) * 1024 * 1024
        for path in plan["downloads"]:
            guard()
            data = fetch(path, min(remaining, 64 * 1024 * 1024))
            check(data, f"Artifact unavailable · {path}")
            remaining -= len(data)
            for algo in ("sha512", "sha256", "sha1"):
                sidecar = fetch(path + "." + algo, 4096)
                if sidecar is None:
                    continue
                checksum = hashlib.new(algo, data).hexdigest()
                check((sidecar.split() or [b""])[0].lower() == checksum.encode(), f"Checksum mismatch · {path}")
                break
            else:
                raise ValueError(f"No checksum available · {path}")
            out = Path(tmp) / path
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
            out.with_name(out.name + "." + algo).write_text(checksum)
            with (out.parent / "_remote.repositories").open("a") as stream:
                stream.write(out.name + ">central=\n")
        guard()
        return store.import_paths([Path(tmp)], extend=plan["cache"])["digest"]


def seed(env, store, plan, target):
    """The context is only verified artifacts and hashes. No application source is executed."""
    check(plan.get("permissions") == PERMISSIONS and plan.get("runtime_users"), "Preview BuildKit setup again.")
    check(not plan["downloads"] and all(plan["images"].values()), "Incomplete BuildKit inputs.")
    check(target == env.pull_target(), "Docker context changed. Preview recovery again.")
    cli, host = target
    for tag, identity in plan["images"].items():
        check(env.inspect_for_pull(target, tag) == identity, f"Image changed before setup · {tag}")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        repo = root / "repository"
        check(store.materialize(repo) == plan["cache"], "Maven snapshot changed before setup.")
        # Only the disposable verified copy is shared with non-root container users.
        # Keep its enclosing temporary directory private, even under a permissive umask.
        repo.chmod(0o755)
        lines = []
        for file in sorted(repo.rglob("*")):
            check(not file.is_symlink(), "Unexpected Maven cache link.")
            if file.is_dir():
                file.chmod(0o755)
            else:
                check(file.is_file(), "Unexpected Maven cache entry.")
                file.chmod(0o644)
                name = file.relative_to(repo).as_posix()
                check(re.fullmatch(r"[a-zA-Z0-9_+./-]+\.(pom|jar)", name), "Unexpected Maven cache entry.")
                lines.append(f"{env.file_hash(file)}  {name}\n")
        check(lines, "No Maven files to seed.")
        (root / "checksums").write_text("".join(lines))
        (root / "checksums").chmod(0o644)
        # Invalidate the seed step even after builder garbage collection. Keep the mount itself reusable.
        recipe = [f"FROM {plan['builder']}", "ARG HERDTEAM_SEED"]
        for cache_id in plan["mounts"]:
            opts = f"type=cache,target={TARGET},sharing=locked"
            if cache_id != TARGET:
                opts += ",id=" + cache_id
            recipe.append(f"RUN --network=none --mount=type=bind,target=/inputs --mount={opts} "
                          f'test -n "$HERDTEAM_SEED" && cd {TARGET} && '
                          "umask 022 && cp -R /inputs/repository/. . && sha256sum --quiet -c /inputs/checksums")
        # Probe the same cache ID outside /root so only artifact permissions affect this test.
        for identity in probes(plan["runtime_users"]):
            recipe.append("USER " + identity)
            for cache_id in plan["mounts"]:
                recipe.append("RUN --network=none --mount=type=bind,source=checksums,target=/checksums "
                              f"--mount=type=cache,id={cache_id},target=/probe,sharing=locked,ro "
                              'test -n "$HERDTEAM_SEED" && cd /probe && sha256sum --quiet -c /checksums')
        args = [cli, "--host", host, "build", "--network=none", "--pull=false", "--progress=plain", "--output=type=cacheonly",
                "--build-arg", "BUILDKIT_CACHE_MOUNT_NS=" + plan["namespace"],
                "--build-arg", "HERDTEAM_SEED=" + secrets.token_hex(12), "-f", "-", "."]
        settings = dict(os.environ, DOCKER_BUILDKIT="1")
        for name in ("BUILDX_BUILDER", "BUILDKIT_HOST", "DOCKER_CONTEXT", "DOCKER_HOST"):
            settings.pop(name, None)
        try:
            result = subprocess.run(args, cwd=root, input="\n".join(recipe) + "\n", env=settings,
                                    capture_output=True, text=True, errors="replace", timeout=600)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ValueError("BuildKit preparation failed or timed out. Check Docker Desktop.") from error
        if result.returncode:
            details = (result.stderr or result.stdout or "").strip().splitlines()
            reason = " · ".join("".join(c for c in line if c.isprintable()) for line in details[-12:])
            if "Permission denied" in reason:
                raise ValueError("BuildKit cache unreadable. Check non-root permissions. " + reason[-1500:])
            raise ValueError("BuildKit cache preparation failed. " + reason[-1500:])


def matches(plan, info):
    """A later repair may reuse the mount only with the same validated inputs."""
    if plan.get("permissions") != PERMISSIONS:
        return False
    repo = plan["repository"]
    if not any(c["repository"] == repo and c["manager"] == "maven" and c["digest"] == plan["cache"]
               for c in info["copies"]):
        return False
    plans = list(related(info["profiles"], repo, Path(plan["directory"])))
    files = {(Path(p["directory"]) / "Dockerfile").as_posix(): p["manifests"].get("Dockerfile") for p in plans}
    images = {k: v for p in plans for k, v in p.get("base_images", {}).items()}
    return (plan["dockerfiles"] == files and plan["images"] == images
            and any(p["directory"] == plan["directory"] and p["manifests"].get("pom.xml") == plan["pom"]
                    for p in plans))


def launcher(location, plan, cli):
    """Prefix only the requested build or smoke command. Nested docker builds inherit PATH."""
    import shlex
    namespace = plan["namespace"]
    check(re.fullmatch(r"herdteam-[a-f0-9]{32}", namespace), "Invalid cache namespace.")
    check(":" not in str(location) and Path(cli).is_absolute(), "Invalid Docker launcher path.")
    wrapper = location / "docker"
    with wrapper.open("x") as script:
        script.write("#!/bin/sh\nset -eu\n")
        script.write("cli=" + shlex.quote(cli) + "\n")
        script.write('if [ "$1" = build ]; then\n  shift\n')
        script.write('  unset BUILDX_BUILDER BUILDKIT_HOST\n')
        # A cache mount namespace alone does not invalidate an existing RUN layer.
        # Scope the build sandbox to this snapshot too. Keep the seeded mount intact.
        script.write('  DOCKER_BUILDKIT=1 "$cli" build --build-arg BUILDKIT_CACHE_MOUNT_NS=' + namespace
                     + ' --build-arg BUILDKIT_SANDBOX_HOSTNAME=' + namespace + ' "$@"\n')
        script.write("  printf '%s\\n' " + namespace + " > " + shlex.quote(str(location / "built")) + "\n")
        script.write('  for arg do case "$arg" in --target|--target=*) exit 0 ;; esac; done\n')
        script.write("  printf '%s\\n' " + namespace + " > " + shlex.quote(str(location / "final-build")) + "\n")
        script.write('else\n  exec "$cli" "$@"\nfi\n')
    wrapper.chmod(0o700)
    return "env PATH=" + shlex.quote(str(location)) + ':"$PATH"'
