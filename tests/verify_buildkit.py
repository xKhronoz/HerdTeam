"""Linux CI integration. Exercise the real Docker driver without registry access."""
from pathlib import Path
import os
import re
import secrets
import shutil
import subprocess
import tarfile
import tempfile

from test_team import ht
from test_environment import maven_input


def fixture_image(tmp, tag):
    # A local shell and coreutils suffice to exercise the seed recipe on the Ubuntu runner.
    entries = {"/bin/sh": "/bin/sh", "/bin/cp": "/bin/cp", "/bin/sha256sum": "/bin/sha256sum"}
    entries["/bin/chmod"] = "/bin/chmod"
    for binary in list(entries):
        libraries = subprocess.check_output(["ldd", binary], text=True)
        for lib in re.findall(r"(/\S+)\s+\(", libraries):
            entries[lib] = lib
    for name, content in (("passwd", "root:x:0:0::/:/bin/sh\napp:x:10001:10001::/:/bin/sh\n"),
                          ("group", "root:x:0:\napp:x:10001:\n")):
        (tmp / name).write_text(content)
        entries["/etc/" + name] = tmp / name
    with tarfile.open(tmp / "root.tar", "w", dereference=True) as root:
        for name, source in entries.items():
            root.add(source, arcname=name.lstrip("/"))
    subprocess.run(["docker", "import", "--change", "ENV PATH=/bin:/usr/bin", str(tmp / "root.tar"), tag],
                   check=True)


def main():
    env, bk = ht.environment, ht.buildkit
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        tag = "herdteam-test:" + secrets.token_hex(8)
        fixture_image(root, tag)
        try:
            target = env.pull_target()
            cache = env.Store(root, root, "maven", env.DEFAULTS)
            artifact = maven_input(root / "deps")
            jar = artifact.with_suffix(".jar")
            jar.write_bytes(b"runtime")
            jar.with_suffix(".jar.sha256").write_text(env.file_hash(jar))
            with (jar.parent / "_remote.repositories").open("a") as stream:
                stream.write(jar.name + ">central=\n")
            jar.chmod(0o600)
            name = jar.relative_to(root / "deps")
            snapshot = cache.import_paths([root / "deps"])
            plan = dict(images={tag: env.local_image(tag)}, builder=tag, downloads=[], cache=snapshot["digest"],
                        namespace="herdteam-" + secrets.token_hex(16), mounts=[bk.TARGET])
            plan.update(permissions=bk.PERMISSIONS, runtime_users={"Dockerfile": "10001:10001"})
            previous = os.umask(0o077)
            try:
                bk.seed(env, cache, plan, target)
            finally:
                os.umask(previous)
            assert jar.stat().st_mode & 0o777 == 0o600
            assert (cache.generations()[0] / "files" / name).stat().st_mode & 0o777 == 0o400
            location = root / "job"
            location.mkdir()
            prefix = bk.launcher(location, plan, shutil.which("docker"))
            context = root / "module"
            context.mkdir()
            def build(test, command):
                (context / "Dockerfile").write_text(
                    f"FROM {tag}\nRUN --mount=type=cache,target={bk.TARGET},sharing=locked "
                    f"test {test} {bk.TARGET}/{name}\n")
                subprocess.run(command, shell=True, check=True, cwd=context)
            cmd = "docker build --network=none --pull=false --output=type=cacheonly ."
            build("-s", prefix + " " + cmd)
            build("-f", prefix + " sh -c '" + cmd + "'")
            build("! -e", cmd)
            # Simulate an older build that already cached a root-only dependency layer.
            legacy = "herdteam-" + secrets.token_hex(16)
            old = "docker build --build-arg BUILDKIT_CACHE_MOUNT_NS=" + legacy + cmd.removeprefix("docker build")
            (context / "Dockerfile").write_text(
                f"FROM {tag}\nRUN --mount=type=cache,target={bk.TARGET},sharing=locked "
                f"echo old > {bk.TARGET}/legacy.jar && chmod 0600 {bk.TARGET}/legacy.jar\n")
            subprocess.run(old, shell=True, check=True, cwd=context)
            (context / "Dockerfile").write_text(
                f"FROM {tag} AS build\nRUN --mount=type=cache,target={bk.TARGET},sharing=locked "
                f"if test -f {bk.TARGET}/legacy.jar; then cp -p {bk.TARGET}/legacy.jar /runtime.jar; "
                f"else cp -p {bk.TARGET}/{name} /runtime.jar; fi\n"
                f"FROM {tag}\nCOPY --from=build /runtime.jar /runtime.jar\n"
                "USER 10001:10001\nRUN --network=none test -r /runtime.jar\n")
            failure = subprocess.run(old, shell=True, cwd=context, capture_output=True, text=True)
            assert failure.returncode and "test -r /runtime.jar" in failure.stderr, failure.stderr
            subprocess.run(prefix + " " + cmd, shell=True, check=True, cwd=context)
        finally:
            subprocess.run(["docker", "image", "rm", tag], check=True)


if __name__ == "__main__":
    main()
