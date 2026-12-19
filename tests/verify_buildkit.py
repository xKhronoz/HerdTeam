"""Linux CI integration. Exercise the real Docker driver without registry access."""
from pathlib import Path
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
    for binary in list(entries):
        libraries = subprocess.check_output(["ldd", binary], text=True)
        for lib in re.findall(r"(/\S+)\s+\(", libraries):
            entries[lib] = lib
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
            name = maven_input(root / "deps").relative_to(root / "deps")
            snapshot = cache.import_paths([root / "deps"])
            plan = dict(images={tag: env.local_image(tag)}, builder=tag, downloads=[], cache=snapshot["digest"],
                        namespace="herdteam-" + secrets.token_hex(16), mounts=[bk.TARGET])
            bk.seed(env, cache, plan, target)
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
        finally:
            subprocess.run(["docker", "image", "rm", tag], check=True)


if __name__ == "__main__":
    main()
