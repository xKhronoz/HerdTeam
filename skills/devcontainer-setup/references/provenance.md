# Provenance and adaptation

Original: Trail of Bits, [devcontainer-setup](https://github.com/trailofbits/skills/tree/82fe8226252622fa807643bdca1710901198553a/plugins/devcontainer-setup/skills/devcontainer-setup), revision `82fe8226252622fa807643bdca1710901198553a`.

This is a modified adaptation, not an upstream-endorsed release. Original material and this adaptation are licensed under [Creative Commons Attribution-ShareAlike 4.0 International](https://creativecommons.org/licenses/by-sa/4.0/); full license and warranty disclaimer are in `LICENSE`.

Changed on 2026-10-07:
- Replaced automatic authentication/onboarding and permission bypass configuration with no auth/settings mutation.
- Removed token forwarding, host Git config mount/include, credential/history volumes, broad ownership fixes, and permission-skipping shell alias.
- Removed added networking capabilities/tools; explicitly drop capabilities and prohibit privilege escalation at runtime.
- Removed remote installer pipelines, AI CLI/marketplace installation, shell customization framework, and automatic dependency/build hooks.
- Replaced the large management helper (including forced destruction, updates, session copying, and mounting) with local-only generation. Use the official CLI explicitly after review instead.
- Preserve project-aware language setup, official features, pinned base/uv image references, non-root workspace, and read-only configuration mount. Rewrite documentation so it does not overclaim isolation or compatible runtime verification.
- Add non-overwriting, symlink-aware output handling and standard-library regression tests.

Compatibility: no preinstalled Claude Code, authentication, plugins, `devc` command, extra shell framework, automatic dependencies, or persistent cache volumes. Runtime sudo is intentionally unavailable under no-new-privileges. Debuggers, nested containers, network administration, and tools that demand extra capabilities may require a separate reviewed setup. A client may add credential-sharing behavior outside this template. Image digests are retained from the reviewed upstream source; their availability/platform manifests and container startup were not validated here because Docker and the Dev Containers CLI were absent.
