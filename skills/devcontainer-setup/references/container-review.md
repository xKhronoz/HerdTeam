# Container review notes

- Keep the build context narrow; don't COPY `.env`, host credentials, or the whole checkout for convenience.
- Install root-owned system packages at image build time, then use a non-root runtime. Changes to host security are not part of template generation.
- Combine apt update/install/cleanup in one layer and retain `--no-install-recommends`. Shell `pipefail` does not make downloaded installers trustworthy; this template uses no such pipelines.
- Keep default Docker seccomp and no-new-privileges; adding features can change image metadata, entrypoints, and sudoers, so re-review the final resolved configuration.
- A read-only nested configuration mount does not protect every path to the underlying files or prevent changes made from the host. Review every rebuild.
- Bind mounts expose existing secrets inside the checkout. Prefer an isolated, secret-free worktree and separate daemon/VM for untrusted work. Ordinary devcontainers share the kernel and are not a complete hostile-code sandbox.
- Client-side credential helper reuse and SSH agent forwarding are independent of `remoteEnv`. Check current client settings before launch; never silently grant persistent access.
- Features and extensions execute third-party code. Use maintained official sources, review effective versions, and lock as appropriate; version tags are not immutable pins.

References:
- [Dev Container specification](https://containers.dev/implementors/json_reference/)
- [Docker security](https://docs.docker.com/engine/security/)
- [Dockerfile best practices](https://docs.docker.com/build/building/best-practices/)
- [VS Code credential sharing](https://code.visualstudio.com/remote/advancedcontainers/sharing-git-credentials)
