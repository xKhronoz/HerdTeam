# HerdTeam

Give one lead a prompt or GitHub issue. HerdTeam coordinates OpenAI Codex and Google Antigravity in Herdr, runs independent assignments in separate Git worktrees, and produces a local feature branch and a pull request draft.

[Full guide](docs/Herdr-Team-Guide.md) · [15 bundled skills](skills/README.md) · [Agent and model configuration](team.json)

## Install on macOS

Use Python 3.10 or later, Git, Herdr, and the signed-in `codex` and `agy` CLIs. GitHub CLI is optional for public issues and required for private issue lookup.

```sh
git clone https://github.com/xKhronoz/HerdTeam.git
cd HerdTeam
sh install.sh install
herdteam doctor
herdr
```

In a shell inside Herdr, run `herdteam demo` for a live trial in a fresh local repository. It uses both providers and consumes model quota.

## Uninstall or upgrade

HerdTeam uses [one installer](install.sh). Finish any active runs before upgrading or removing it.

| Task | From the HerdTeam checkout | From any directory after installation |
| --- | --- | --- |
| Install or reapply this checkout | `sh install.sh install` | |
| Update from the main branch | `sh install.sh upgrade` | `herdteam upgrade` |
| Apply local files without fetching | `sh install.sh upgrade --local` | `herdteam upgrade --local` |
| Uninstall | `sh install.sh uninstall` | `herdteam uninstall` |

**Upgrading from the old installer?** Run this once in the existing HerdTeam checkout.

```sh
git pull --ff-only && sh install.sh
```

No separate uninstall step is needed. Future upgrades use the original checkout and keep your settings. Uninstall backs up the installed files and leaves Git branches, worktrees and run history alone. See the [maintenance guide](docs/Herdr-Team-Guide.md#uninstall-or-upgrade) for custom prefixes and recovery.

## Bundled skills

All 15 skills assigned by [team.json](team.json) are included in [skills/](skills/README.md). Each agent gets its assigned instructions and supporting files in its run directory. Neither provider requires a separate skill installation. `herdteam doctor` lists each role and its available skills.

## Work in any local repository

Change into your project in Herdr. Choose one command per task.

```sh
herdteam run "Add CSV export with permission checks and regression tests"
herdteam run --issue 42
herdteam run --lead agy "Improve the mobile layout of the settings page"
herdteam run --security --approve --parallel 2 "Add project-level roles"
```

The supervisor stays in the original shell. Use the tab ending in `-lead` for design decisions. Running `herdteam run` without a prompt lets you discuss the request there first.

## How it works

```mermaid
flowchart TD
    Task["Prompt or GitHub issue"] --> Lead["Lead plans assignments"]
    Lead --> Codex["Codex builds backend or platform changes"]
    Lead --> Agy["Antigravity builds UI, tests or docs"]
    Codex --> Git["Integrate local commits"]
    Agy --> Git
    Git --> QA["QA checks the integrated commit"]
    QA -->|Pass| Review["Cross-provider review"]
    QA -->|Defect| Repair["Bounded repair cycle"]
    Review -->|Changes requested| Repair
    Repair --> Lead
    Review -->|Pass| Draft["Local branch and PR draft"]
```

Codex leads by default. Use `--lead agy` to switch. Only assigned specialists launch. Each batch starts at one commit, with disjoint ownership for simultaneous edits. QA and review check the same candidate. The [full guide](docs/Herdr-Team-Guide.md) covers model preferences, skills, approval gates, recovery and cleanup.

## Incremental commits

HerdTeam gives each writer the [incremental-commits skill](skills/incremental-commits/SKILL.md). The writer checks one change and supplies a scoped subject and an explanation. The supervisor validates and commits the change before the same writer starts its next increment.

```text
fix(audit): preserve the project filter in CSV exports

The export path dropped the active project filter and returned unrelated
rows. Reuse the list query so the download matches the visible results.
```

Inspect the commit sequence with `herdteam status RUN_ID`. The [commit guide](docs/Herdr-Team-Guide.md#incremental-commits) covers splitting work, breaking changes and resuming a handoff.

## Local verification

```sh
python3 -B -m unittest discover -s tests -v
```

These tests exercise real Git worktrees with simulated agents and GitHub issue responses. For a live integration check, run the demo in Herdr.

Use trusted repositories only. Both providers can receive source code and issue context. A run starts from committed HEAD and excludes local edits. HerdTeam leaves publishing, merging and deployment to you.
