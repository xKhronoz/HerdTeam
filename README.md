# HerdTeam

Give one lead a prompt, a GitHub issue or a GitLab issue. HerdTeam coordinates OpenAI Codex and Google Antigravity in Herdr across one Git repository or a folder of repositories. Agents work in isolated Git worktrees. Each changed repository gets a local feature branch and a draft pull request (GitHub) or merge request (GitLab).

[Full guide](docs/Herdr-Team-Guide.md) · [15 bundled skills](skills/README.md) · [Agent and model configuration](team.json)

## Requirements

Choose **one Herdr runtime**. Mixed teams use both agent CLIs. For a single-provider run, install only the selected CLI. Keep the tools on your terminal’s `PATH`.

| Required tool | Purpose and setup | Check |
| --- | --- | --- |
| [Python](https://www.python.org/downloads/macos/) 3.10+ | Runs the supervisor and the Python code inside `install.sh` for installation, upgrades and removal. | `python3 --version` |
| [Git](https://git-scm.com/downloads/mac) 2.31+ | Creates worktrees and local commits. Configure your Git name and email for your projects. | `git --version` |
| [Herdr desktop app](https://herdr.dev/) **or** [Herdr TUI](https://herdr.dev/tui/docs/install/) | Desktop opens native tabs with `herdr-app` and uses `hc` (or `herdr-core`). The TUI uses `herdr` with the `codex` and `agy` agent kinds. | Desktop `herdr-app --version` and `hc --version` · TUI `herdr agent start --help` |
| [OpenAI Codex CLI](https://developers.openai.com/codex/cli/) | Sign in with `codex login`. | `codex login status` |
| [Google Antigravity CLI](https://antigravity.google/docs/install/?tab=cli) | Sign in with `agy login`. | `agy login --status` |

**Optional tools.** Use [GitHub CLI](https://cli.github.com/) (`gh`) for private GitHub issues or [GitLab CLI](https://docs.gitlab.com/cli/) (`glab`) for private, confidential and self-managed GitLab issues. Text prompts work without either CLI. Some [skill helpers](skills/README.md#using-the-bundle) require Python 3.11+. The core installer and supervisor use only the Python standard library.

## Install on macOS

For native tabs, install the [Herdr desktop app](https://herdr.dev/) and open a terminal in a local space. If you prefer the TUI, install it with `brew install herdr` and start `herdr`. Install and sign in to the providers you plan to use.

```sh
brew install python3 git
brew install --cask codex antigravity-cli
codex login
agy login
```

Clone HerdTeam and run the installer. Skip the `export` line if `~/.local/bin` is already on your `PATH`.

```sh
git clone https://github.com/xKhronoz/HerdTeam.git
cd HerdTeam
sh install.sh install
export PATH="$HOME/.local/bin:$PATH"
herdteam doctor
```

### Run directly in the desktop app

In a Herdr desktop terminal, `herdteam doctor` should show **Herdr runtime: GUI** and your space ID. Run these commands in that terminal. There’s no need to start `herdr`.

```sh
cd /path/to/your/project
herdteam run "Add CSV export with regression tests"
```

Keep this terminal open. The lead and specialists appear in background tabs in the same space. Switch to the tab ending in `-lead` to talk to the coordinator. See [runtime detection and recovery](docs/Herdr-Team-Guide.md#desktop-and-tui-sessions) for details.

For a live trial in a fresh local repository, run `herdteam demo` in either runtime. It uses both providers and consumes model quota. The demo uses sandboxed automatic review and trusts each generated worktree for that agent session. Use `herdteam demo --no-auto` for standard provider prompts.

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

## Customize your team

Press **S** on the home screen or use `/team` in a session. Choose **Custom presets → Create preset from a team**. Copy the base team, a built-in preset or a saved preset. Edit several roles and the AGY review reserve together. **Esc** goes back one screen. Press **S** in the role list to review changes and type `save`. The editor stays open.

In **Team settings → New-session default**, choose which team to use for future sessions. Existing sessions keep their own settings. Run `herdteam preset` to see the default and available names. Use `--preset default` to start with the base team for one session. See [custom presets](docs/Herdr-Team-Guide.md#custom-presets-and-the-new-session-default) for examples.

For explicit Codex models, HerdTeam loads the role's reasoning effort through [dedicated Codex profiles](docs/Herdr-Team-Guide.md#codex-reasoning-profiles) when supported. Your personal `config.toml` stays unchanged.

If a reviewer stops without a handoff, inspect its tab with `/agents JOB`. A [provider policy hold](docs/Herdr-Team-Guide.md#when-a-provider-withholds-a-response) requires attention before retrying. It never counts as a passed review.

## Choose a session preset

Press **P** on a session or type `/preset` inside it. **Balanced** keeps Astra for planning and security, **Economy** favors Sol and Hydrogen for routine work, and **Quality** uses Astra for more engineering tasks. The settings stay with that session. Use **Default** to return to your saved team.

```sh
herdteam run --preset balanced --agy-reserve 20 "Add CSV export"
herdteam preset SESSION_ID quality --dry-run
herdteam preset SESSION_ID quality --future-only
herdteam preset SESSION_ID quality --apply-current
herdteam resume SESSION_ID
```

When a run is unfinished, choose **Future runs only** or **Current unfinished run and future runs**, then type `save`. For a paused run, use `/resume` in the original Herdr workspace. From a running dashboard, press Enter and use `/preset`. The supervisor applies the change at its next scheduling checkpoint. Completed reports stay in place.

Built-in presets enable approved provider fallbacks. Below 20% remaining in either AGY window, new eligible tasks can move to Codex to save AGY for review. Use `/preset reserve 0` to turn this off for the scope you choose. See [session presets and review reserve](docs/Herdr-Team-Guide.md#session-presets-and-review-reserve) for role choices, evidence and limits.

## When one provider runs out of quota

HerdTeam checks the selected CLIs for remaining quota and reset times before dispatch. Check both accounts without starting a run with `herdteam usage`. Inside a session, use `/usage --refresh`. Missing values stay unknown. Only an approved fallback can move a task automatically.

```sh
herdteam usage --provider agy --refresh
herdteam usage --provider codex --json
```

The CLI queries may contact the providers’ account services. Set `HERDTEAM_USAGE=off` to disable account queries. See [quota checks and privacy](docs/Herdr-Team-Guide.md#automatic-quota-checks) for supported sign-ins and how to limit checks to one provider.

Use `--provider codex` to run every role on Codex, including frontend, tests, QA and review. Use `--provider agy` for the reverse. QA and review still run in separate tabs. Mixed routing is the default.

```sh
herdteam run --provider codex "Add a settings page"
herdteam resume SESSION_ID --provider codex
herdteam continue SESSION_ID --provider agy "Add form validation"
```

Press **S** on the home screen or use **/team** in a session to choose providers, models and fallback per role. Use **/providers** to inspect a wait. If a job was already sent, inspect and close its original agent before transferring it. See [provider controls and safe recovery](docs/Herdr-Team-Guide.md#provider-routing-and-recovery).

## Work in any local repository

Change into your project in Herdr. Choose one command per task.

```sh
herdteam run "Add CSV export with permission checks and regression tests"
herdteam run --issue 42
herdteam run --lead agy "Improve the mobile layout of the settings page"
herdteam run --security --approve --parallel 2 "Add project-level roles"
```

The supervisor stays in the original shell. Use the tab ending in `-lead` for design decisions. Running `herdteam run` without a prompt lets you discuss the request there first.

### Review scope

Use `--security` to require a defensive review of documented controls and regression tests. Otherwise the lead can request it. Routine reviews exclude independent vulnerability discovery. Use `/assurance` to inspect results, outstanding requirements and provider holds.

For a project that requires separate external approval, start with `herdteam run --security --external-assurance "Add project-level roles"`. This pauses before delivery until an operator records the approval for those commits. [Review scope and external approval](docs/Herdr-Team-Guide.md#review-scope-and-external-approval) covers existing runs and follow-ups.

### Work across repositories

In a parent folder containing independent Git checkouts such as `backend/`, `frontend/` and `workers/`, run one task across the project. Each example starts a separate run.

```sh
cd /path/to/data-platform
herdteam run "Add CSV export across the API, UI and worker"
herdteam run --repo backend --repo frontend "Add a filter and verify the UI against the API"
herdteam run --issue-repo backend --issue 42
```

A plain folder selects its visible direct Git children. Inside a Git checkout, the current repository wins unless you specify child names with `--repo`. Repeat the option to limit what the team sees. Trust every selected repository before using `--auto`.

One lead plans the work. Each writer edits one repository. QA and reviewers see the integrated checkouts side by side. Use `herdteam status RUN_ID` for the candidate commits and local drafts. See [workspace selection and delivery](docs/Herdr-Team-Guide.md#multi-repository-workspaces) for issue routing, paths and cleanup.

### Find a session or add another feature

Type `herdteam` in an interactive terminal to open the session manager. Use the arrow keys and Enter to open a session, `/` to search, `F` to filter by status, `L` to limit results to this project and `Q` to quit. With redirected output the same command prints the session list.

Press **?** on the home screen for the keyboard reference. Open a session to see suggested actions for its current state. Use `/help` for topics, `/help queue` for queue commands or `/help queue move` for an example. See the [supervisor help guide](docs/Herdr-Team-Guide.md#find-a-supervisor-command).

On the home screen, **X** cleans a run and **D** moves a cleaned session to trash. Both require confirmation. Inside a session, use **↑** and **↓** to recall and edit recent commands. Press Enter to submit.

```sh
herdteam run --name "Order API" "Add a CSV export"
herdteam list --here
herdteam open SESSION_ID
herdteam history SESSION_ID
herdteam continue SESSION_ID "Support an optional date range"
```

Replace `SESSION_ID` with the first run's eight-character ID. Older runs work without migration. Enter a new task in the session prompt after a successful delivery. Each follow-up gets a separate branch per repository, fresh tabs, a new repair budget and its own verification. It starts from the last verified commits, even if the source branches have moved.

During a report wait, press Enter to inspect or steer the run. Use `/agents`, `/permissions` or `/status` and press Enter again to return. Resolve permissions in the provider's own tab. You can also run `herdteam open SESSION_ID` in another terminal.

### Queue a feature or change the current task

| In the session prompt | What happens |
| --- | --- |
| `/next Add a monthly export` | Queue a separate task. The active supervisor starts it after verification. |
| `/queue` · `/queue move TASK_ID 1` | List tasks or move one to the front. Use `/queue run` to start an idle queue. |
| `/steer Use UTC for all timestamps` | Preview the impact, confirm a new revision and review the revised plan before writers start. |
| `/pause` · `/resume` | Hold work at a checkpoint or resume it. |
| `/stop` · `/restart` | Stop new dispatch until an explicit restart. Existing agents may keep working. |

Steering starts over from the current task's pinned baseline and reruns verification. Old tabs, branches and handoffs stay separate. A blocker or failed verification holds later tasks. See [queue and steering](docs/Herdr-Team-Guide.md#queue-and-steering) for editing, cancellation and recovery.

### Follow a run

In an interactive terminal, `run`, `demo` and `resume` display a live dashboard. The top row shows the run ID and any action you need to take. Follow the workflow from planning through draft delivery, check each agent's pane and verdict, and see which repositories changed.

From a second terminal, replace `RUN_ID` with the eight-character ID.

```sh
herdteam status RUN_ID
herdteam status RUN_ID --watch
herdteam status RUN_ID --plain
```

The first command shows a snapshot. The second follows the run until delivery, repair exhaustion or Ctrl+C. Stopping the watcher leaves the supervisor running. The third lists the full history, including previous rounds and individual commits.

Use `--plain` on any of these commands or on `run`, `demo` and `resume` for the original log format. Pipes and redirected output use plain text automatically. Set `NO_COLOR=1` to keep the layout without color.

### Choose how approvals work

| Command | Agent approvals | Supervisor |
| --- | --- | --- |
| `herdteam demo` | Automatic review | Continues between stages |
| `herdteam run` | Standard provider prompts | Continues between stages |
| `herdteam run --auto` | Automatic review | Continues between stages |
| `herdteam run --approve` | Standard provider prompts | Asks before each stage |
| `herdteam run --auto --approve` | Automatic review | Asks before each stage |

For a trusted project, combine both switches to review the plan and each stage from the original shell while agents handle routine approvals.

```sh
herdteam run --auto --approve "Add a regression test and fix the date filter"
```

Use `--auto` only with repositories you trust. HerdTeam requests session-only trust for each agent's verified checkout in Codex and Antigravity. Sign-in, provider policies and sensitive operations can still require attention. The supervisor and `herdteam status RUN_ID` identify blocked tabs and show the reason when Herdr reports it. See [automatic review](docs/Herdr-Team-Guide.md#automatic-review) for details.

### Recover a blocked verification

If a build stopped before compilation, inspect the environment before raising the repair limit. In the original Herdr workspace, substitute the current run ID.

```bash
herdteam recovery RUN_ID
herdteam env RUN_ID check
herdteam recover RUN_ID --dry-run
herdteam recover RUN_ID
```

Recovery retries eligible QA or review work on the same commits. It preserves the original handoff and uses a separate retry budget. A successful earlier QA report can suggest local Maven inputs. Confirm only directories you trust. No downloads, manual report edits or increased repair total are required for a complete local cache.

If QA needs a missing Dockerfile image, `/recover` can pull it for you. Check the image reference, Docker socket and any proposed Java and Maven paths. When both actions are offered, type `setup` to approve both or `pull` for images only. Press Enter to cancel. A preview or automatic retry never pulls an image.

If offline Maven passes but a Docker build reports missing dependencies, preview `/recover --dry-run`. For a supported BuildKit cache, type `buildkit` during `/recover` to copy the verified Maven files into a separate cache for the production and smoke builds. If downloads are needed, review the exact list and type `setup` instead. [BuildKit recovery](docs/Herdr-Team-Guide.md#recover-a-buildkit-maven-cache) also covers jobs with no regular dependency retries left.

If a non-root image user cannot read cached JARs, check `/recovery` before raising the repair limit. [Recover unreadable runtime JARs](docs/Herdr-Team-Guide.md#recover-unreadable-runtime-jars) explains the one-time offline retry for affected older jobs and the permission checks for new builds.

Approved tool paths apply to agent commands for this run only. Use `/env check` to compare supervisor and agent access. If Docker is unreachable or setup fails, the retry remains available.

Use `/help environment` in the supervisor. The [environment and recovery guide](docs/Herdr-Team-Guide.md#recover-a-blocked-verification) covers cache import, evidence reuse, retry budgets, prerequisites and cleanup.

### Keep repairs focused

Use `/help repair` in a session. Inspect the trend with `/repairs` and the outstanding checks with `/findings`. Send an instruction such as `/guide Add a boundary test for each reported failure` to the next repair lead. Your existing commits and original requirements stay in place.

New repairs run targeted QA and review on the latest changes together. A failure can go straight back for repair. A passing candidate still needs full QA and review before delivery. HerdTeam pauses on repeated failures so you can inspect the evidence before spending more attempts. See [repair guidance and triage](docs/Herdr-Team-Guide.md#guide-a-repair).

### Continue after a repair limit

New runs allow three repairs after the initial round. Use `--repairs 0` to stop at the first failed verification. If the limit runs out, inspect `partial-rN.md` in the run directory for candidate commits, check results and unresolved findings. To continue in the original Herdr space or workspace, replace `RUN_ID` with your run ID.

```sh
herdteam status RUN_ID
herdteam resume RUN_ID --repairs 3
```

The number is the **total** repair limit. Raising it from one to three after one repair gives the team two more attempts. A plain `resume` keeps the saved limit. [Recovery details](docs/Herdr-Team-Guide.md#extend-a-repair-limit) cover older runs and closed tabs.

### Clean up a stopped run

Stop the supervisor and close the run's agent tabs. Replace `RUN_ID` with the eight-character ID printed at startup.

```sh
herdteam cleanup RUN_ID --dry-run
herdteam cleanup RUN_ID
```

For a finished run, type the ID when prompted. For an unfinished run, type `abandon RUN_ID` only if you're done with it. Cleanup removes clean worktrees and keeps the branch and run records. To continue working instead, use [resume](docs/Herdr-Team-Guide.md#inspect-resume-and-clean-up) before closing your agents.

For existing and new runs, the preview lists all rounds and retries with estimated sizes. Git-ignored files are protected by default. Review them with `herdteam cleanup RUN_ID --dry-run --details`. If every ignored file can go, use `herdteam cleanup RUN_ID --include-ignored` and type the confirmation shown. Tracked edits, untracked files and unsaved detached commits still block removal. See [backup and automatic output cleanup](docs/Herdr-Team-Guide.md#ignored-files-and-backups).

In the session manager, press **X** to choose a run to clean or **D** to move an entirely cleaned session to local trash. The prompt also accepts `/cleanup RUN_ID --dry-run` and `/delete --dry-run`. Deletion requires typing `delete SESSION_ID` and keeps all Git branches.

### GitHub and GitLab

`herdteam run --issue 42` reads issue #42 from the current project's `origin`. GitLab subgroups are supported. Use the issue number shown in that project.

| Origin | Sign in for issue access | Local draft |
| --- | --- | --- |
| GitHub.com | `gh auth login` | `pr.md` |
| GitLab.com | `glab auth login --hostname gitlab.com` | `mr.md` |
| Self-managed GitLab | `glab auth login --hostname gitlab.example.com` | `mr.md` |

For self-managed GitLab, replace the example hostname with the one in your remote.

```sh
herdteam run --gitlab-host gitlab.example.com --issue 42
```

The supervisor writes the draft and `title.txt` locally. You decide when to push and publish. See [issue access and setup](docs/Herdr-Team-Guide.md#github-and-gitlab-issues) for public lookups and persistent host configuration.

### Connected plugins

Each agent can use the tools available to its own signed-in CLI. For example, if Antigravity has Atlassian access, choose `--lead agy` and ask it to read a Jira ticket. The other agents can work from the acceptance criteria in the plan. See [provider plugins and MCP](docs/Herdr-Team-Guide.md#provider-plugins-and-mcp) for checks and an example.

## How it works

```mermaid
flowchart TD
    Task["Prompt, GitHub or GitLab issue"] --> Lead["Lead plans assignments"]
    Lead --> Codex["Codex builds backend or platform changes"]
    Lead --> Agy["Antigravity builds UI, tests or docs"]
    Codex --> Git["Integrate local commits"]
    Agy --> Git
    Git --> Round{"Repair?"}
    Round -->|No| QA["Full QA on the integrated commit"]
    Round -->|Yes| Focus["Targeted QA and review"]
    Focus -->|Clear| QA
    Focus -->|Defect| Repair
    QA -->|Pass| Review["Cross-provider review"]
    QA -->|Defect| Repair["Bounded repair cycle"]
    Review -->|Changes requested| Repair
    Repair --> Lead
    Review -->|Cleared| Draft["Local branch and PR or MR draft"]
```

Codex leads by default. Use `--lead agy` to switch. Only assigned specialists launch. Each wave starts from a fixed commit per repository, with disjoint ownership for simultaneous edits. QA and review check the same set of commits. The [full guide](docs/Herdr-Team-Guide.md) covers model preferences, skills, approval gates, recovery and cleanup.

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

These tests use real Git worktrees and simulate the Herdr desktop, Core and TUI commands, provider responses and issue lookups. For a live integration check, run the demo in your chosen Herdr runtime.

Use trusted repositories only. Both providers can receive source code and issue context. A run starts from committed HEAD and excludes local edits. HerdTeam leaves publishing, merging and deployment to you.
