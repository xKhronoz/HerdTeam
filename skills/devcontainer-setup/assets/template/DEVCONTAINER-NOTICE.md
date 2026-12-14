# Development container notice

Adapted from Trail of Bits devcontainer-setup, revision 82fe8226252622fa807643bdca1710901198553a:
https://github.com/trailofbits/skills/tree/82fe8226252622fa807643bdca1710901198553a/plugins/devcontainer-setup

Original and modifications licensed CC BY-SA 4.0, provided as-is without warranties:
https://creativecommons.org/licenses/by-sa/4.0/

Modified 2026-10-07: no automatic AI/auth/plugin setup, credential forwarding, elevated capabilities, permission bypass, or project dependency hooks. Non-root runtime, all capabilities dropped, no-new-privileges, and non-overwriting bootstrap. The workspace is writable; the nested configuration mount is read-only, not a complete sandbox. Client/editor credential sharing is outside these files and must be reviewed separately. Versions may need adjustment; features and major/minor runtime versions can change. Runtime sudo is unavailable. Review before building or starting; neither is performed by the generator.
