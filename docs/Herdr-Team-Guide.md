# HerdTeam guide

Give one lead a task in a Git repository or a folder of related repositories. The lead chooses who works on it, agrees on interfaces and assigns files. A local Python program opens the corresponding Codex and Antigravity tabs in Herdr, integrates the changes and sends the resulting commit to QA and review.

Each changed repository gets a **local feature branch and a draft pull request (GitHub) or merge request (GitLab)** with verification evidence. You decide whether to publish. The program has no push, merge, deployment or issue-comment command.

## Requirements and setup

These instructions cover macOS. The installer uses `/bin/sh` and Python 3.10+ with the standard library, including `fcntl`. Keep `python3` available for upgrades and uninstallation too. No `pip install` step is needed.

### Install the command-line tools

If you use [Homebrew](https://brew.sh/), install the missing packages from this list. You can also use the installation links in the [requirements table](../README.md#requirements).

```sh
brew install python3 git
brew install --cask codex antigravity-cli
```

Choose one way to run Herdr.

- **Desktop app**. Install [Herdr](https://herdr.dev/), open a local space and create a terminal there. Verify `herdr-app --version` and `hc --version` (or `herdr-core --version`) in that terminal. The TUI is optional.
- **TUI**. Install [Herdr TUI](https://herdr.dev/tui/docs/install/) with `brew install herdr`. Run `herdr agent start --help` and check that `--kind` lists both `codex` and `agy`. Start `herdr` and use a shell tab in its workspace.

Check the shared tools inside your chosen terminal.

```sh
python3 --version
git --version
codex --version
agy --version
```

- Use Git 2.31+ for worktrees and the [absolute Git paths](https://git-scm.com/docs/git-rev-parse/2.31.0) used during conflict recovery.
- The Homebrew casks [codex](https://formulae.brew.sh/cask/codex) and [antigravity-cli](https://formulae.brew.sh/cask/antigravity-cli) provide the `codex` and `agy` executables. Both must be available on `PATH` inside Herdr, even with `--lead agy`. If a command is missing, check your shell's `PATH` and open a new terminal after correcting it.

### Sign in to your selected providers

Run each login command once if needed. Follow the prompts for [Codex](https://developers.openai.com/codex/cli/reference/) and [Antigravity](https://antigravity.google/docs/install/?tab=cli). Live runs need network access and available model quota for the selected providers.

```sh
codex login
agy login
```

Check the sign-ins independently. `herdteam doctor` reports installed tools, integration status, model choices and skills. It cannot confirm account access or remaining quota.

```sh
codex login status
agy login --status
```

### Prepare your own repository

You can skip this step for `herdteam demo`, which creates a separate project with its own Git identity. For a real task, run these checks in the target repository.

```sh
git rev-parse --verify HEAD
git var GIT_AUTHOR_IDENT
git var GIT_COMMITTER_IDENT
```

The repository needs at least one commit and a valid Git identity. If the identity checks fail, set `git config user.name "Your Name"` and `git config user.email "you@example.com"` in that repository with your own details. A text brief works without a remote.

### Optional tools

- **Issue lookup.** Install [GitHub CLI](https://cli.github.com/) with `brew install gh` or [GitLab CLI](https://docs.gitlab.com/cli/) with `brew install glab` for authenticated access. See [GitHub and GitLab issues](#github-and-gitlab-issues) for sign-in and self-managed hosts.
- **Provider plugins.** Use a connected tool such as Atlassian for additional context when the chosen CLI exposes it. See [provider plugins and MCP](#provider-plugins-and-mcp).
- **Skills and project checks.** The bundled patch validation and supply chain helpers require Python 3.11+. Install the project's runtimes, dependencies and test tools as needed. Browser checks and container tasks also need their respective tools. See the [skill directory](../skills/README.md#using-the-bundle).

## First run on macOS

If you already cloned HerdTeam, start at `sh install.sh install` in your checkout. Otherwise, run the full block in your Herdr terminal.

```sh
git clone https://github.com/xKhronoz/HerdTeam.git
cd HerdTeam
sh install.sh install
export PATH="$HOME/.local/bin:$PATH"
herdteam doctor
```

The installer places the launcher, configuration and skills in `~/.local/share/herdr-team` and links `~/.local/bin/herdteam`. The `export` line applies to the current shell. If needed, add it to your shell startup file, such as `~/.zshrc`, for future terminals. Keep the checkout for upgrades.

Look for `Herdr runtime: GUI` and a space ID, or `Herdr runtime: TUI` and a workspace ID. If the runtime is unavailable in an ordinary terminal, open a terminal in Herdr and run `herdteam doctor` there.

Run the demo in that same tab. It uses your signed-in accounts and consumes model quota.

```sh
herdteam demo
```

The demo creates a tiny Python project with no remote, asks Codex to fix blank greetings and Antigravity to write tests, and exercises integration, QA and review. The starting repository stays on `main`. If the demo passes, the terminal prints the separate candidate checkout, commit ID and PR description. Run `python3 -B -m unittest -v` in that checkout for a direct check.

The original shell is the supervisor. Look for the tab ending in `-lead` to talk with the lead. Keep the supervisor running. The other tabs open in the background.

The demo uses [automatic review](#automatic-review) by default. It gives both providers temporary trust for the generated worktrees so you can avoid a separate trust decision in each tab. Run `herdteam demo --no-auto` for standard provider prompts. Add `--approve` to either version to review stages in the supervisor tab.

## Desktop and TUI sessions

In a desktop terminal, run `herdteam run` or `herdteam demo` directly. HerdTeam finds the terminal identified by `HC_TERMINAL_ID` in `herdr-app ls` and checks its space and tab against Herdr Core. Switching the active space while a run is working does not redirect the next agent. Remote spaces and standalone Core terminals outside the open desktop window are unsupported.

Each agent starts in a named background tab in its own checkout. The desktop app passes a short reference to the private brief as the initial interactive prompt. Codex uses `--no-daemon` to keep each terminal independent. Antigravity uses `--prompt-interactive`. Keep both CLIs current. Existing model, sandbox, automatic review and stage approval options apply in both runtimes.

For follow-ups, HerdTeam reuses a verified idle terminal with `hc send --if idle`. If Core reports completion without an idle state, or the CLI does not report its status, the next brief opens in a new numbered tab for that role and worktree. The new session gets the brief and recorded progress. It does not inherit the previous chat. A blocked or unfinished turn needs attention before the run proceeds.

An explicitly started TUI inside a desktop terminal uses the TUI workspace. To get native tabs, start a new run from a regular desktop terminal. `herdteam status RUN_ID` shows the saved runtime and space. Resume in the same runtime and space, keeping agents with outstanding work open. Older runs without a recorded runtime belong to the TUI.

## Uninstall or upgrade

Finish active runs and close their agent tabs before maintenance. To remove clean worktrees before uninstalling, [preview and confirm cleanup](#inspect-resume-and-clean-up). Upgrades and uninstallation leave the run directory intact.

### First upgrade from a two-script installation

From your existing HerdTeam checkout, get the new installer and run it once.

```sh
git pull --ff-only && sh install.sh
```

The installer recognizes the previous launcher, keeps the existing team settings and adds the full skill bundle. You do not need to uninstall first. If your old installation used a custom prefix, pass the same absolute prefix to the new script.

### Regular maintenance

| Operation | From the HerdTeam checkout | From the installed CLI |
| --- | --- | --- |
| Install the current checkout | `sh install.sh` or `sh install.sh install` | Use the checkout |
| Fetch and install the latest main | `sh install.sh upgrade` | `herdteam upgrade` |
| Install local changes offline | `sh install.sh upgrade --local` | `herdteam upgrade --local` |
| Remove the installed launcher | `sh install.sh uninstall` | `herdteam uninstall` |

The CLI remembers the source directory and derives the prefix from its installation. For a custom location, use an absolute prefix with shell commands, for example `HERDTEAM_PREFIX="$HOME/tools" sh install.sh install`. Then run `"$HOME/tools/bin/herdteam" upgrade` from any directory. You can also use the same prefix with `sh install.sh upgrade` and `sh install.sh uninstall`.

**Updates.** In a Git checkout, automatic upgrade requires a clean main branch and the official HerdTeam origin. It runs `git pull --ff-only origin main`, then runs the refreshed installer. Use `--local` with forks, other branches or local edits. A source directory without Git metadata uses its local files. If you move or remove the checkout, run `sh install.sh` from the new one to update the saved path. The installed uninstall command works even if the original checkout is gone.

**Settings.** The installer validates the bundle before replacing the installation. Running it again with identical files leaves the installation untouched. Each upgrade merges modified settings from the installed `team.json` with the incoming defaults. Edited lists, such as a role's skills, are preserved as a unit. The first upgrade from a legacy installation keeps existing role settings because it has no saved defaults to compare against. Files selected with `HERDTEAM_CONFIG` are left alone.

**Backups.** When replacing or uninstalling, HerdTeam moves the old installation into a private backup under the prefix's `share` directory and prints its location. Review any local edits to bundled skills in this backup. Run `herdteam doctor` after upgrading. Delete an old backup manually once you no longer need it.

**Removal.** The installer verifies that the launcher points to the expected installation before unlinking it. It refuses to overwrite an unrelated launcher. Uninstall leaves the source checkout, global provider settings, Git branches and run directory (`~/.local/state/herdr-team` or `HERDTEAM_HOME`) intact. Run data may include registered worktrees and uncommitted edits.

## Everyday commands

In Herdr, change into your local repository. Start from the commit you want to build on. The team reads the committed HEAD, excluding staged and unstaged local edits. The source checkout stays on its original branch.

```sh
herdteam run "Add CSV export to the audit log. Respect filters and project access."
herdteam run --issue 42
herdteam run --issue 42 "Preserve the existing API response format."
herdteam run --lead agy "Make the settings page usable on a phone."
herdteam run --approve --security "Add read-only project members."
```

Each line starts a separate run. To talk first, enter `herdteam run` with no prompt and switch to the lead tab.

### Multi-repository workspaces

Open a Herdr desktop or TUI terminal in the folder containing your checkouts. For a project with `backend/`, `frontend/` and `workers/`, choose one command.

```sh
cd /path/to/data-platform
herdteam run "Add CSV export from the UI through the API to the worker"
herdteam run --repo backend --repo frontend --approve "Add a date filter to the API and UI"
herdteam run --repo backend "Add regression tests for the filter"
herdteam run --issue 42 --issue-repo backend
```

| Starting point | What HerdTeam selects |
| --- | --- |
| Inside a Git checkout | The enclosing repository, including when you start in a subdirectory |
| Plain parent folder | Visible direct child checkouts, in name order. Discovery skips symlinks, hidden folders and ordinary directories. It never searches grandchildren. |
| One or more `--repo NAME` options | Only those direct child repositories, even if the parent is a Git repository. Quote names containing spaces. |
| Just one selected repository | The standard single-repository workflow and output paths |

Each selected repository needs a committed HEAD and a Git identity. A linked worktree can be selected, but choose only one checkout of the same Git repository. If one project is uninitialized, finish its first commit or use `--repo` to select the others. Uncommitted changes, loose files from the parent folder and unselected folders stay out of the generated workspaces. All selected repositories are visible to the lead and verification agents. Select only repositories you trust and can share with both providers.

For multiple repositories, `--issue` requires `--issue-repo NAME` to choose the selected origin that owns the issue. The issue provides context for the whole run. Only that repository's draft gets the automatic closing line. A repository with no net changes gets no draft. For a self-managed GitLab issue, include the matching `--gitlab-host HOST`.

**Planning and verification**

The lead sees the selected checkouts side by side. Each assignment names a repository and uses paths relative to its root. For example, two backend writers may each own `src/api.py` in different repositories. A role can appear once per repository in a plan. The lead records shared interfaces and orders dependent assignments in waves. The `--parallel` limit applies across the whole run.

Writers work in individual detached checkouts. QA and reviewers receive fresh workspaces with all selected checkouts at the same set of integrated commits. Ask for a concrete cross-repository check, such as starting the API locally and exercising it with the frontend client. Include any required local fixtures and commands in the task. If the lead plans a repair, QA and review run again against the updated set of commits.

**Results and recovery**

One run ID covers all selected repositories. HerdTeam creates a local `feat/herdr-<run-id>` branch in each repository at its starting commit. The original checkouts stay on their current branches. Under the [run directory](#inspect-resume-and-clean-up), look for these paths.

| Path | Contents |
| --- | --- |
| `candidate/<name>/` | Integrated checkout for that repository |
| `drafts/<name>/title.txt` | Proposed title for a changed repository |
| `drafts/<name>/pr.md` or `mr.md` | Local draft with QA and review evidence. GitLab uses `mr.md`. |
| `run.json` | Repository names, starting commits, assignments and verified candidate commits |

Use `herdteam status RUN_ID`, `herdteam resume RUN_ID` and `herdteam cleanup RUN_ID --dry-run` from the same installation. Resume reuses the saved selection and commit IDs. Keep the original repositories at their recorded paths. Cleanup checks all repositories before removing worktrees and keeps the local branches, reports and drafts. Allow disk space for one checkout per selected repository for each shared role.

### GitHub and GitLab issues

Use `herdteam run --issue 42` for either service. The supervisor reads the fetch URL of `origin` and uses the project in that URL, including any GitLab subgroups. In a fork, check that the issue belongs to the fork. For GitLab, use the [project issue number (IID)](https://docs.gitlab.com/api/issues/#retrieve-a-project-issue) displayed as `#42`. Only the title, description and source URL go into the task. Comments are excluded. Review sensitive issues before sharing their contents with both providers.

| Host | Sign in | Check access |
| --- | --- | --- |
| GitHub.com | [`gh auth login`](https://cli.github.com/manual/gh_auth_login) | `gh auth status` |
| GitLab.com | [`glab auth login --hostname gitlab.com`](https://docs.gitlab.com/cli/auth/login/) | `glab auth status --hostname gitlab.com` |
| Self-managed GitLab | `glab auth login --hostname gitlab.example.com` | `glab auth status --hostname gitlab.example.com` |

HerdTeam uses the matching CLI when installed. If a lookup fails, check your sign-in and project permissions. Without that CLI, public GitHub.com and GitLab.com issues use the public API. Private or confidential issues need an authenticated CLI. All self-managed GitLab issue lookups use [`glab api`](https://docs.gitlab.com/cli/api/).

For **self-managed GitLab**, replace the example hostname with the trusted host in your HTTPS or SSH remote. Use the same host for Git and the GitLab web interface. For example, `git@gitlab.example.com:group/subgroup/project.git` works with either of these approaches.

```sh
# One run
herdteam run --gitlab-host gitlab.example.com --issue 42

# Reuse the same host across projects in this shell
export HERDTEAM_GITLAB_HOST=gitlab.example.com
herdteam run --issue 42 "Preserve the public API."
```

An explicit `--gitlab-host` must match `origin`. The environment variable applies only to matching repositories. Repositories on other hosts still accept text prompts. A prompt alone skips issue lookup.

The supervisor selects the draft format at launch, including for text prompts. GitLab projects get `mr.md`. GitHub, unrecognized remotes and projects without an origin get `pr.md`. Both formats include verification evidence and a separate `title.txt`. Running with `--issue 42` adds `Closes #42` to the description. Check the target project and [GitLab closing rules](https://docs.gitlab.com/user/project/issues/managing_issues/) before publishing. The supervisor leaves the remote unchanged.

### Provider plugins and MCP

Herdr starts the local `codex` and `agy` programs. Each agent sees the plugins and Model Context Protocol (MCP) tools available to its CLI session, subject to sign-in, project trust and workspace policies. HerdTeam does not copy plugins or credentials between providers. An integration visible in a desktop chat may be unavailable to a new terminal session.

| Provider | List plugins | List configured MCP servers |
| --- | --- | --- |
| [Codex](https://developers.openai.com/codex/plugins/) | `codex plugin list --json` | `codex mcp list` |
| [Antigravity](https://antigravity.google/docs/plugins/) | `agy plugin list` | `agy mcp list` |

Run the checks in a Herdr shell. A listing confirms configuration only. After enabling a plugin, start a fresh session and ask the agent which read tools it can use for the named service. Check that the connected account can access the specific resource.

For example, if Atlassian is available to Antigravity, choose it as lead. Replace the example key with a ticket you are allowed to share.

```sh
herdteam run --lead agy --approve "Have the lead read Jira DEV-42 via Atlassian and assign work from its acceptance criteria. Stop if the ticket is unavailable. Leave Jira unchanged."
```

Use `--lead codex` when the Codex CLI has the connection. You can combine a Jira brief with `--issue 42` to link a GitHub or GitLab issue in the local draft. A Jira key by itself is a text prompt. HerdTeam has no built-in Jira lookup.

Use connected services for authorized, read-only context. Keep secrets out of prompts and reports. The plan and assignments can reach both providers. The team instructions prohibit external writes, including ticket updates, comments and publication. Review tool permissions separately because an agent instruction does not restrict the connected account's permissions.

### Example brief for a Django and React project

> Add a preview for imported network policies. Show which rules will be created, changed or skipped. Keep the endpoint read-only and scoped to the caller's project. Do not connect to a gateway. Agree on the response shape before splitting the work. Include empty and unauthorized cases, a mobile layout and regression tests.

The lead can assign Django code to Codex, the preview screen and independent tests to two Antigravity sessions, then request a defensive review. With the API agreed, all three can start together. If a generated client must come first, the next assignments start from the commit that contains it.

## Who does what

Model names are preferences. `herdteam doctor` prints the actual selections and local skills it can find. The launcher checks the Codex model cache and `agy models` at run start. When no preference matches, it omits the model flag so the provider can use its configured default. A cached listing cannot guarantee access or remaining quota.

| Role | Preferred CLI and model | Work and relevant tools |
| --- | --- | --- |
| Lead / architect | Codex · GPT-6.3 Astra High | Scope, baseline, contracts, assignments and repairs. Uses agentic-engineering-guidelines. With `--lead agy`, prefers Gemini 4 Carbon High. |
| Backend | Codex · GPT-6.2 Sol High | Business logic, APIs, data and migrations. Uses project tests and modern-python when relevant. |
| Frontend | Antigravity · Gemini 4 Neon High | Components, interactions, responsive states and browser inspection. Uses frontend-design-studio and interface-polish. |
| Platform | Codex · GPT-6.3 Astra High | CI, containers and infrastructure definitions. Uses devcontainer-setup, agentic-actions-auditor and supply-chain-risk-auditor. |
| Test author | Antigravity · Gemini 4 Neon High | Regression, boundary, contract and property-based tests. Owns test files. |
| Documentation | Antigravity · Gemini 4 Hydrogen Medium | Examples and migration instructions. Uses unslop. |
| QA | Antigravity · Gemini 4 Neon High | Fresh checkout of the integrated commit. Exercises acceptance checks and records commands, results and limitations. |
| Reviewer of Codex work | Antigravity · Gemini 4 Carbon High | Full integrated diff, callers and QA evidence. Uses sharp-edges and differential-review. |
| Reviewer of Antigravity work | Codex · GPT-6.3 Astra High | Independent review of the same diff and evidence. Both reviewers run for mixed implementation. |
| Security | Codex · GPT-6.3 Astra Extra High | Optional additional defensive review of authorization, secrets, CI and dependency changes. |
| Release | Codex · GPT-6.2 Sol Medium | Drafts the title, change summary, limitations and rollback notes. The supervisor appends verification evidence. |

Only the assigned writers launch. Every job gets separate QA and review. Mixed teams use cross-provider review by default. The supervisor performs Git integration deterministically. A model never chooses arbitrary shell commands for the supervisor to run.

### Codex reasoning profiles

When a Codex role uses an explicit model and reasoning effort, HerdTeam checks the installed CLI for [file-based profiles](https://developers.openai.com/codex/config-advanced/#profiles). It creates one private file per effort level on first use. For example, a high-effort reviewer uses `--profile herdteam-effort-high` and reads `$CODEX_HOME/herdteam-effort-high.config.toml`. The default directory is `~/.codex`. The file contains one setting, `model_reasoning_effort = "high"`.

- The team editor, built-in presets and custom presets all use the same launch path. Existing tabs keep their startup options. With the CLI default model or no effort selection, HerdTeam leaves the effort to Codex.
- HerdTeam never edits your `config.toml`. If the profile name belongs to a different file or a symlink, startup stops. Inspect the conflict and keep any personal settings under another name before resuming. Use the same absolute `CODEX_HOME` for the supervisor and Herdr.
- Older CLIs without file-based profiles keep the legacy `-c model_reasoning_effort` override. Automatic approval mode still passes a separate per-launch trust setting for the verified checkout.
- The small profile files persist across upgrades. You may remove these specific generated files when no agent is using them. HerdTeam creates them again on demand.

### Control cost and autonomy

| Option | Effect |
| --- | --- |
| `--lead agy` | Change the coordinator for this run. Other specialists keep their assignments. |
| `--parallel 2` | Cap concurrently assigned workers and reviewers. Default 3. Completed tabs stay open for inspection. |
| `--repairs N` | Allow N repair rounds after initial work. New runs default to 3. Use 0 to stop on the first QA or review failure. |
| `--auto` | Request sandboxed automatic review in both providers for a trusted project. The demo enables this by default. |
| `--approve` | Pause at the plan, each implementation batch, QA, review and release notes. Answer in the original shell. |
| `--security` | Always include the additional defensive review. The lead may also request it. |
| `--external-assurance` | Require operator-recorded external approval of each candidate before delivery. Combine with `--security` to always run the defensive review too. |
| `--minutes 60` | Set the wait for each outstanding report. Default 45 minutes. A timeout pauses the supervisor and leaves sessions running. |

To change model priority or role instructions across repositories, edit the installed `team.json` or set `HERDTEAM_CONFIG` to the absolute path of a custom copy. A single role can use an explicit model ID, for example `HERDTEAM_MODEL_BACKEND=gpt-6.3-astra herdteam run "Trace and fix the retry bug"`. Use `default` to omit the flag. Use underscores for role names with hyphens. Confirm IDs with `agy models` or the Codex model picker. A run retains its selected routes across restarts unless you explicitly change them or authorize fallback.

## Provider routing and recovery

Use `--provider codex` or `--provider agy` on `doctor`, `demo`, `run`, `resume`, `restart`, `continue` and `queue SESSION_ID run`. The selected provider handles every role for that run, including repairs. Use `--provider mixed` to restore the saved role map. Without a flag, resume keeps the run’s choice and new requests use session defaults. `--lead` changes the coordinator only.

```sh
herdteam doctor --provider codex
herdteam run --provider codex "Add CSV export"
herdteam providers SESSION_ID --json
herdteam resume SESSION_ID --provider codex
herdteam continue SESSION_ID --provider mixed "Add permissions"
herdteam queue SESSION_ID run --provider agy
```

In a session use `/resume --provider codex`, `/restart --provider agy`, `/continue --provider mixed TASK` or `/queue --provider codex run`. A choice for one run does not propagate to the rest of the queue. Existing sessions retain their accepted handoffs and original writer identities.

### Team settings

Press **S** from the session list, including when empty, or run `herdteam team`. Use **/team** or `herdteam team SESSION_ID` for session and paused-run choices. Choose the scope to edit. Use ↑ and ↓ to highlight a role, then press Enter. Select a field to change its value. Switching provider replaces incompatible settings, so check the model family, reasoning effort and fallback before saving.

| Key | In the editor |
| --- | --- |
| Enter | Open the highlighted role or field, or select a value |
| Esc or Q in a menu | Go back one screen. Leaving a changed draft offers **Keep editing** and **Discard and go back** |
| S in the role list | Review the draft, including changes across multiple roles |
| `save` at confirmation | Save the draft and stay in the same editor. Esc keeps the draft without saving |

An asterisk marks unsaved changes. Return to the role list to edit another role or save. Reset changes the draft and still requires confirmation. If another terminal saves first, reopen settings to load its changes.

- Installation changes update the active `team.json` for future sessions. The default location is `~/.local/share/herdr-team/team.json`. The editor detects competing saves, keeps a `.bak` copy and asks before editing an external `HERDTEAM_CONFIG` file. Reset uses the installer’s saved defaults.
- Session changes apply to future requests. A run override applies to unfinished work and repairs. Existing reports stay bound to their original candidate. Changing a setting never sends an agent prompt.
- The editor is offline. A listed family is a preference, not a guarantee of availability. Inspect environment overrides before saving. Use `doctor` with the intended provider to check the installation.

### Custom presets and the new-session default

1. Open **Team settings → Custom presets → Create preset from a team**. You can also open **Create or edit custom presets** at the bottom of the session's `/preset` picker.
2. Choose your base team, Balanced, Economy, Quality or an existing custom preset to copy. Name the copy, for example `night-shift`. Use 1–32 lowercase letters, digits, hyphens or underscores starting with a letter. The built-in names, `default` and `reserve` are reserved.
3. Choose providers, compatible model families, Codex reasoning effort and quota fallback by role. Choose **AGY review reserve** for the threshold. Press **S** and review the changes. Type `save`. To revise the preset later, select its name in **Custom presets**.
4. To use it automatically, go back to **Team settings → New-session default**, choose the preset, review provider access and confirm. Choose **Base team** to remove automatic preset selection. You can also select a built-in preset as the default.

The active `team.json` stores `presets` and `default_preset` alongside your installation settings. Upgrades retain them. A custom preset copies routing and the AGY reserve. Missions, skills, repository access rules and the fallback budget still come from the team. Review your fallback choices because they can authorize another provider to receive project context.

```sh
herdteam preset
herdteam run "Use the new-session default"
herdteam run --preset night-shift "Use my saved team"
herdteam run --preset default "Use the base team once"
herdteam preset SESSION_ID night-shift --dry-run
```

The home screen preselects the configured default for **N**. The shell uses it for `run` and `demo` when you omit `--preset`. Existing sessions retain their own copies even when a shared preset changes. To adopt a new version, select it again with `/preset night-shift`. Selecting a custom preset takes its saved reserve unless you supply a percentage, for example `/preset night-shift 30`.

### Session presets and review reserve

Choose **Balanced** for feature work across repositories, **Economy** for a backlog of routine changes, or **Quality** for a difficult migration or a high-impact change. Press **N** to select a preset when starting a session. On an existing session press **P**, type `/preset`, or open **Preset** in `/team`. Review the proposed routes and type `save` to confirm. Esc cancels the picker.

| Role | Balanced | Economy | Quality |
| --- | --- | --- | --- |
| Lead | Astra high | Sol high | Astra high |
| Backend and platform | Sol high | Sol medium | Astra high |
| Frontend | Neon high | Hydrogen medium | Neon high |
| Tests and QA | Sol medium | Sol medium | Sol high |
| Documentation | Hydrogen medium | Hydrogen medium | Hydrogen medium |
| Review of Codex work | Carbon high | Carbon high | Neon high |
| Review of AGY work | Sol high | Sol high | Astra high |
| Security when required | Astra high | Sol high | Astra xhigh |
| Release | Sol medium | Sol medium | Sol medium |

Astra and Sol use Codex. Neon, Carbon and Hydrogen use AGY. The table shows the first choices in the shipped model families. The preset snapshots your model preferences when selected. Actual model availability, CLI defaults and explicit role environment overrides can affect resolution. Check `/providers` for the current run. Presets keep role missions, skills, repository restrictions, verification requirements and the saved fallback budget.

**Provider access.** Selecting a built-in preset allows the other provider to handle a role on quota exhaustion, except that lead and security ask for a decision. When cross-provider review is required, reviewers wait for their provider. Otherwise separate agents can review same-provider work after fallback. Both services may receive project context. Use mixed mode for automatic routing. A single-provider selection overrides the preset for that run.

```sh
herdteam preset
herdteam run --preset balanced --agy-reserve 20 "Add CSV export"
herdteam preset SESSION_ID
herdteam preset SESSION_ID economy --dry-run
herdteam preset SESSION_ID economy --future-only
herdteam preset SESSION_ID economy --apply-current
herdteam resume SESSION_ID
herdteam preset SESSION_ID --agy-reserve 30
herdteam preset SESSION_ID default
```

In an interactive terminal, the shell command asks where to apply a change if the run is unfinished. Use `--future-only` or `--apply-current` to save directly. Scripts default to future runs only. Preview either choice with `--dry-run`. The session prompt accepts `/preset quality 25`, `/preset reserve 10` or `/preset default`. Setting a percentage alone keeps role edits. Choosing a named preset replaces edits to the previous preset. **Default** restores the underlying session settings. The installation and other sessions stay unchanged.

When a run is unfinished, choose a scope before confirming with `save`.

- **Future runs only** keeps the current run's routing. New requests and pending queue items pick up the preset when they start. Completed runs always use this scope.
- **Current unfinished run and future runs** also applies the team and reserve to unfinished work. It replaces run-specific routing overrides, including pending transfers. Completed reports, commits and repair progress stay in place.

For a paused run, make the change in the original Herdr workspace and use `/resume`. If you used `/stop`, use `/restart`. Saving alone does not launch agents. During a run, press Enter on the dashboard and type `/preset`. The supervisor picks up the selection at its next scheduling checkpoint. The live dashboard shows the applied preset and routing mode on wide screens. **Working** means Herdr reported an active turn. **Waiting** alone only means that a report is outstanding. Check `/providers` for the current routes.

You can still use `/resume --provider mixed` to restore the session routes. This clears run-specific fallback overrides and honors explicit job retries and reassignments. A role can stay on the same provider and model. A live agent must finish or close before a replacement can start.

#### How the AGY reserve works

The reserve is a preference for new assignments. It cannot guarantee a remaining balance because other sessions and active turns may spend quota between checks.

- Built-in presets start at **20%**. Without a preset the feature starts off. Set `routing.agy_review_reserve` in `team.json` to change the default for new sessions. A session percentage overrides it. Use whole percentages from 0 through 100, with 0 disabling proactive changes.
- In mixed mode a fresh percentage **below** the threshold in either the five-hour or weekly window of the selected AGY group can send a new task to Codex. At exactly 20% with a 20% reserve the task stays on AGY. Unknown groups, request counts and expired values do not trigger a move. Review and security retain access. An active turn is never moved for low quota.
- A move requires a Codex fallback for that role, an eligible target and available fallback budget. It counts toward the normal per-job and per-run limits. If no eligible alternative exists, usable AGY capacity remains available. At zero the normal exhaustion rules take over. The reserve never creates a shared cooldown.
- Inspect `/usage` for routing decisions. `/providers --json` includes the current preset, reserve, next request settings and history with the observed window and percentage.

#### Evidence behind the defaults

These recommendations use published data available on 18 December 2026. They estimate tradeoffs for a paid Google AI Pro and ChatGPT Pro 100 setup. The presets have no measured end-to-end speed or quality ranking on your repositories.

- [OpenAI’s rate card](https://help.openai.com/en/articles/12642688-chatgpt-rate-card-for-plus-pro-and-business) lists GPT-6.2 Sol at one quarter of the GPT-6.3 Astra standard credit rate per token. [Pro 100](https://help.openai.com/en/articles/9793128-about-chatgpt-pro-tiers) shares its weekly allowance with ChatGPT. Economy keeps routine engineering on Sol.
- [OpenAI’s Astra evaluation](https://openai.com/index/introducing-gpt-6-3-astra/) reports 67.3% for Astra on Terminal-Bench 4.1. [Google DeepMind’s comparison](https://deepmind.google/models/gemini/) reports 65.2% for Neon and 61.5% for Sol on its adjusted evaluation. Harnesses and settings differ. Quality assigns more complex engineering to Astra and review of Codex work to Neon.
- [Google’s model guide](https://antigravity.google/docs/models/) recommends Hydrogen for routine maintenance and Neon or Carbon for complex tasks. [Google AI Pro](https://antigravity.google/docs/plans/?app=antigravity) shares Gemini capacity across these models, with five-hour and weekly limits. The 20% reserve is a starting point chosen for HerdTeam. Adjust it after observing your review workload.

### Automatic quota checks

Use these read-only commands without an open session. They do not submit model prompts, consume reset credits or change billing settings.

```sh
herdteam usage
herdteam usage --provider agy --refresh
herdteam usage --provider codex --json
herdteam usage SESSION_ID --refresh --json
```

During a run, `/usage` and `/providers` include quota windows, the last check and reset times. Add `--refresh` to bypass the shared cache. JSON includes the observed windows under `usage` and the separate operator or Herdr cooldowns under `limits`. Each window reports a remaining amount, units and a Unix reset time. Text output shows local time and zone.

| Provider | Query | Interpretation |
| --- | --- | --- |
| [Antigravity](https://antigravity.google/docs/cli/commands/usage/) | `agy usage --json` with CLI 1.5.22 or newer and a supported account sign-in | Read the five-hour and weekly buckets for Gemini or the separate Claude/GPT group. A Gemini API key does not support this command. |
| [Codex](https://developers.openai.com/codex/app-server/) | `account/rateLimits/read` over local app-server stdio | Read ChatGPT limits. Use the reported duration of each window, including when a weekly window appears first. Additional metered pools are displayed separately. |

The scheduler checks the selected providers on start, resume and continuation, and checks the actual destination before dispatch or approved fallback. A Codex-only run never queries AGY. A still-working turn can finish even after spending the last allowance. A late valid report takes precedence over another attempt.

- A zero remaining balance in either required window holds that pool. If both are empty, the later reset controls recovery. Check again before releasing the hold. A missing balance stays unknown. An incomplete refresh cannot clear an earlier exhausted window. If Codex supplies its ordinary-usage permission field, recovery requires positive permission.
- For AGY, a pinned Gemini model uses `gemini` and a pinned Claude or GPT model uses `3p`. For an unknown CLI default, set `HERDTEAM_AGY_GROUP=gemini` or `HERDTEAM_AGY_GROUP=3p` to identify the pool. Otherwise HerdTeam only infers a block when both groups are exhausted. For Codex, an exact matching model limit takes precedence over the standard `codex` pool, subject to account-wide restrictions.
- A missing CLI, incompatible response, sign-in problem or timeout leaves usage unavailable. Initial availability is never inferred from silence. The normal provider checks, operator controls and structured Herdr signals remain in effect. If the reset stays unknown, inspect the account and run `/usage --refresh` before resuming.
- Checks use the local signed-in CLIs and may access provider services. Set `HERDTEAM_USAGE=off` to disable these checks or set it to `agy` or `codex` to allow only that adapter. This leaves manual and Herdr cooldowns intact. Querying an account never approves a fallback.
- Sessions sharing `HERDTEAM_HOME` reuse sanitized snapshots in `usage-agy.json` and `usage-codex.json` for up to 60 seconds, with earlier refresh at a blocking reset. The cache excludes raw CLI output, credentials, account IDs and credit details. Use separate state directories for separate account profiles and refresh after changing accounts.

### Limits and fallback

| Supervisor | Shell | Effect |
| --- | --- | --- |
| `/providers` or `/usage` | `herdteam usage SESSION_ID --json` | Inspect providers, active limits, recorded decisions, queue impact and observed usage. Both queries support JSON. |
| `/wait agy 1800` | `herdteam wait SESSION_ID agy 1800` | Report 30 minutes remaining across sessions sharing this state directory. Omit seconds for an unknown reset. |
| `/retry agy` | `herdteam retry SESSION_ID agy` | Clear the shared limit after confirming recovery. Use the exact pool ID for a model-specific limit. |
| `/fallback frontend codex` | `herdteam fallback SESSION_ID frontend codex` | Approve a Codex transfer only for frontend in this run. Review requires separate authorization. |
| `/reassign r0-frontend codex` | `herdteam reassign SESSION_ID r0-frontend codex` | Request an isolated replacement of one unfinished attempt. Use the exact job ID from `/agents` or `/providers`. |
| `/retry r0-frontend` | `herdteam retry SESSION_ID r0-frontend` | Reconcile the job and retry on the current provider after closing the original agent. |

Append `--dry-run` to `fallback` or `reassign` to preview the change. You can use a second terminal during a wait. After a supervisor exits, run `resume` in the original workspace. A stop still requires `restart`. A timer cannot override a pending steering decision.

**Example overnight wait.** AGY reports a reset in 90 minutes. Use `/wait agy 5400` if that signal is missing. A five-hour plan window alone does not establish the remaining time. Independent jobs in the same wave keep running. Integration and later queued tasks wait for verification. Known waits suspend that job’s timer and consume no repairs. At the deadline the scheduler reevaluates eligibility. A still-open interrupted agent needs inspection. With an unknown reset the supervisor rechecks shared state before asking for help. No agent prompt is used as a quota probe.

**Signals.** On desktop HerdTeam checks structured Core terminal status. In the TUI it checks Herdr agent records. When supplied, explicit quota codes such as `usage_limit_reached` and `quota_exhausted` trigger quota recovery. A generic 429 indicates throttling only. Reported `retry_after` seconds and timezone-aware `reset_at` timestamps or Unix seconds set the deadline. Observations are stored in `limits.json` as Unix time and displayed in local time. Missing values stay unknown. CLI versions and integrations vary. These signals supplement the account checks. HerdTeam does not inspect terminal text or infer quota from silence, a permission prompt or a failed check. When the tab is the only source, report the limit manually.

**Policy.** Default `wait` keeps the intended provider. `ask` and `pause` require operator intervention for a blocked assignment. A provider name authorizes that provider for the role. `model:ID` allows a compatible alternative only for a confirmed independent model pool. Shared limits cover all models by default. Each job gets at most one automatic change. The optional top-level `routing` object in `team.json` supports the following constraints.

```json
{
  "routing": {
    "cross_provider": true,
    "max_fallbacks": 2,
    "repositories": {"api": ["codex", "agy"], "web": ["codex"]}
  }
}
```

The example requires cross-provider review and caps automatic transfers per run. The cap counts assignments, not monetary cost. Shared roles must be eligible for every selected repository. Under these example restrictions a cross-provider review covering `web` may have to wait. Without stricter rules, choosing a single provider or authorizing a same-provider reviewer keeps separate tabs, checkouts and mailboxes for writing, QA and review. The draft identifies reduced provider diversity.

### Review scope and external approval

The **New session / Security** picker offers three choices. The default lets the lead decide when an extra defensive review is required. The second always requires that review. The third also requires the operator to record independent external approval before a draft can be prepared.

Routine agent reviews check documented controls, agreed requirements and regressions. Independent vulnerability discovery is outside the agent assignment. No external service is contacted. A provider hold on a required check still stops that review. The external option cannot resolve or waive the hold.

| Command | What it does |
| --- | --- |
| `/assurance` | Shows the current defensive review, outstanding requirements, reported results and external approval state. |
| `/agents r0-security` | Shows the detailed handoff for that job. Replace the job ID with the one in your session. |
| `/assurance --json` | Includes earlier review rounds and saved policy observations. |
| `/assurance require` | Adds the external approval requirement to an unfinished session before drafting. Use while the supervisor is idle. |
| `/assurance record TOKEN REFERENCE` | Records your confirmation of a completed external approval for the displayed candidate. |

In a shell use `herdteam assurance SESSION_ID` followed by the same arguments. Existing runs keep their saved review requirements. A replacement handoff marked **awaiting validation** is an agent report. Use `/resume` in the original workspace to validate the report, SHA and checkout. A valid report preserves completed QA and other reviews. An incomplete or mismatched report cannot pass. Older handoffs keep their original schema. New security jobs list `completed_checks` and `outstanding_checks` separately and cannot pass with unfinished checks.

**External approval is optional when setting up the session.** Once required, it applies to follow-ups and queued runs. After all local gates clear, HerdTeam pauses before drafting and displays the exact commit or set of commits and a candidate token in `/assurance`. Compare the commits with the external assessment. Only after it has passed, run `/assurance record TOKEN AUDIT-123` with the displayed token and your own non-sensitive reference, then `/resume`. The reference appears in the draft. This is an operator attestation. HerdTeam does not independently validate the external report. Changed commits, verification evidence or triage invalidate the approval. Each new run requires a fresh record. Waiting for a record consumes no repairs.

### When a provider withholds a response

An idle tab with no report can mean an interrupted turn, an unanswered prompt or a provider safety restriction. Inspect `/agents JOB` and the original tab before closing it. HerdTeam does not read terminal text. A notice visible only in the provider UI cannot be identified automatically.

If access restrictions prevent a required check, inspect `/assurance` and ask the agent to report the unfinished check if permitted. It should write its original candidate SHA, a short safe summary, `"status": "BLOCKED"` and `"blocker": "provider_policy"`. A structured policy signal from Herdr can also put the job on hold. The dashboard shows **Policy** and `/providers --json` identifies the affected job. This leaves other providers' allowances alone.

1. Resolve the restriction with the provider. For Codex, see [OpenAI's guidance on additional safety checks](https://help.openai.com/en/articles/20001326). If the task itself needs to change, use `/steer` to propose a permitted revision.
2. For an unchanged task, have the original agent finish the required checks and replace the blocked handoff. Use `/resume` in the original workspace. Completed checks stay in place.
3. If access is restored but the original agent has closed, explicitly request `/retry JOB` on the same provider and resume. A policy hold suppresses automatic retries, reassignment and quota fallback. Every review still needs a verified result.

**Missing review report.** Use `/agents r2-review` with the job ID shown on your dashboard. Check the tab for a question or an active turn. If the reviewer finished without a report, close its tab and resume. On resume or when applying routes, HerdTeam can replace a confirmed closed review or security agent once in a fresh checkout when there is no policy hold. It still checks quota, provider policy and the candidate commit. A valid report that arrives first takes precedence. An idle prompt or a failed status query alone cannot trigger a replacement. If another attempt closes without a report, inspect it before using `/retry r2-review` or `/reassign r2-review codex`. Resume if paused.

**Interrupted work.** Inspect the original tab and mailbox first. Close the earlier agent before handing off. A verified report wins over a pending transfer. An ambiguous submission requires inspection and is never automatically resent. A replacement starts from pinned commits, including completed increments, in a fresh checkout. Uncommitted edits stay in the old checkout for manual recovery and are excluded from the replacement. Late reports from retired attempts cannot pass the gate. Cleanup still checks their worktrees for retained changes.

### Automatic review

Choose how agents handle routine tool requests separately from when the supervisor pauses for your decisions. A normal `herdteam run` uses the existing provider settings. For a repository you trust, try either of these commands.

```sh
herdteam run --auto --issue 42
herdteam run --auto --approve "Add CSV export and verify project scoping"
```

Both commands request automatic review. The second also asks for stage approval in the original shell. This works with either lead. `herdteam status RUN_ID` shows the requested agent and supervisor settings. Resuming a run keeps those settings. Runs created before this feature keep standard prompts.

| Provider | Tool requests | Folder trust |
| --- | --- | --- |
| [Codex CLI](https://developers.openai.com/codex/cli/reference/) | `--approve-for-me` uses automatic review with the workspace-write sandbox. | Each automatic session receives a temporary [project trust setting](https://developers.openai.com/codex/config-reference/) for its verified launch directory. |
| [Antigravity CLI](https://antigravity.google/docs/cli/reference/) | `--sandbox --mode auto` requests automatic review of commands. | For each automatic session, `--settings` supplies the agent's exact checkout in `trustedWorkspaces`. |

HerdTeam verifies each agent checkout against its source Git repository. In a workspace, a shared role starts in a generated folder containing only its detached child checkouts. A writer starts inside its assigned detached checkout. It passes the agent's own mailbox through `--add-dir`. HerdTeam does not edit either provider's global trust list. Use automatic review only when you trust the repository's code, hooks and configuration.

**If a tab still needs attention**, check for sign-in, project or hook trust, tool permissions, account restrictions or a question from the agent. Provider policies can block requests. [Antigravity auto mode](https://antigravity.google/docs/learn/permissions-and-unattended-runs/) may be unavailable on some accounts or hosts. The supervisor never sends approval keystrokes. If the installed CLIs lack the required flags, update them or use `herdteam demo --no-auto` or a regular `herdteam run`.

### Bundled skills

The [skill directory](../skills/README.md) lists all 15 skills, the roles that use them, their sources and license notices. Installation includes supporting references, templates, helper scripts and metadata. A new task copies only the assigned bundled skills into that agent's mailbox. This lets the agent read the instructions without changing global discovery settings or committing skills to your projects.

Bundled skills take priority over matching personal names. Additional names in a custom team configuration can resolve from `~/.agents/skills`, `~/.gemini/config/skills` or `~/.codex/skills`. Their paths may require provider read permission. The commit workflow is also embedded in every writer brief.

Agents follow only relevant guidance within the assigned scope. Browser checks need a runnable app and an available browser tool. Optional skill helpers can have their own runtime requirements. The installer copies the helpers without executing them.

## Incremental commits

The [incremental-commits skill](../skills/incremental-commits/SKILL.md) applies to backend, frontend, platform, test and documentation writers on either provider. It ships with the installation. No global skill configuration is required. The lead, QA, security, reviewers and release writer have no commit handoff.

**Split by purpose.** Keep a fix and its focused regression test together when one writer owns both. Split independent changes that reviewers might revert separately. A small assignment can end after one commit. A writer can edit the same file again in a later increment.

Each commit has a scoped subject, a blank line and a body that explains the underlying problem and the effect of the change. HerdTeam requires a scope and a body in addition to the [Conventional Commits format](https://www.conventionalcommits.org/en/v1.0.0/). The subject uses a lowercase type and component scope, an imperative description, at most 72 characters and no final period. Use one of `feat`, `fix`, `docs`, `test`, `refactor`, `perf`, `build`, `ci`, `style`, `chore` or `revert`. Mark an incompatible change with `!` and include a separate `BREAKING CHANGE:` footer with migration steps.

A backend writer might first introduce a reusable query, then add CSV export in the same module.

```text
refactor(audit): share the project-scoped query

The list view owns the project and date filters. Extract the query so
new consumers can reuse the same access rules.
```

```text
feat(audit): export filtered events as CSV

Operators need a downloadable copy of their filtered results. Stream
rows from the shared query to keep the export within the active project.
```

**How the handoff works**

1. The agent finishes the current increment, runs a focused check and leaves the edits unstaged. It returns the current checkout SHA, changed paths, evidence, `commit.subject`, `commit.body` and a Boolean `more` in its JSON report.
2. The supervisor checks the SHA, owned files, subject syntax, body and whitespace. The agent and reviewer judge message accuracy. A malformed report pauses the run. Correct the report in the writer tab and use `herdteam resume RUN_ID`.
3. With `more: true`, the supervisor commits locally and sends the writer a fresh brief with the new SHA in the same worktree. With `more: false`, it commits the last change and closes the assignment. Reviewers and QA receive the integrated candidate after all assignments finish.
4. Run `herdteam status RUN_ID` to inspect the subjects and commit IDs. The supervisor records the original and integrated IDs in `run.json`. The IDs can differ after cherry-picking. In the candidate checkout, use `git log -n 10 --format=full` to inspect the bodies.

Finish any runs that used the older, single-commit report format before upgrading.

## How a run moves through the team

1. **Plan.** The lead inspects the code and baseline, specifies acceptance criteria and checks, and groups assignments by dependency. Parallel roles must have disjoint literal file or directory paths.
2. **Build.** Each writer gets a detached Git worktree at the batch's starting commit. The supervisor sends a short Herdr prompt referencing a private brief. Every role must write a structured result tied to the expected commit as its last file operation. HerdTeam waits for a working agent to settle when status is available. For a CLI without status reporting, the written handoff signals completion. An idle terminal alone never counts as success.
3. **Integrate.** The supervisor checks changed paths against declared ownership and the writer's report, stages the listed files, runs whitespace checks, commits each increment locally and cherry-picks the ordered commits onto `feat/herdr-<run-id>`. Conflicts halt integration. The next wave receives the updated commits.
4. **Verify.** QA reports each required check, command or manual action, observed result and exit status. The reviewer receives the same commit and QA report. A failure goes to the lead for a bounded correction and fresh verification. An unavailable check blocks progress.
5. **Deliver.** The supervisor checks for a clean candidate, matching commit IDs and passing verdicts. It runs `git diff --check` and saves `title.txt` and the draft (`mr.md` or `pr.md`) outside the repository. Review the actual diff and evidence before publication. Test evidence is reported by the QA agent. The supervisor validates its structure and commit ID, without independently repeating every test. Remote CI remains a separate check.

## Manage a session

A session is a sequence of development requests. Each request creates a run. The first run ID is also the permanent session ID. Each run has an initial round and its own repairs, worktrees, verification reports and drafts.

Open the home screen with `herdteam` in a UTF-8 terminal. Use the arrow keys or J/K to select a session. Enter opens the prompt. Press / to search, F to filter by status, L to toggle the current project, S for team settings, P to choose a session preset, N to start work in the current directory, A to rename, H for history, R to resume, C to continue, W to watch and Q to quit.

| Command | Behavior |
| --- | --- |
| `herdteam run --name "Order API" "Add CSV export"` | Name a new session. Existing sessions default to their project folder name. |
| `herdteam ls --search order --here` | Find a name, ID or project path in the current project. |
| `herdteam list --active --json` | List sessions with a supervisor lock as JSON. |
| `herdteam list --status exhausted` | Show sessions awaiting an increased repair budget. |
| `herdteam list --all` | Include cleaned sessions. Unreadable records appear separately. |
| `herdteam rename SESSION_ID "Order exports"` | Change only the display name. |
| `herdteam history SESSION_ID` | Show requests, run IDs, verified commits, branches and report locations. |
| `herdteam status SESSION_ID --run RUN_ID` | Inspect a specific run in the session, including the first one. |
| `herdteam open SESSION_ID` | Keep a prompt open across multiple requests. |
| `herdteam continue SESSION_ID "Support date ranges"` | Start another request from the completed candidate. |

### Resume or continue

- For interrupted work, `resume SESSION_ID` continues the latest unfinished run in its original Herdr space. An active supervisor can be watched from another interactive terminal. Use `--plain` for logs and scripts.
- For completed work, interactive `resume SESSION_ID` opens the session prompt. `resume SESSION_ID "New task"` is equivalent to `continue SESSION_ID "New task"`. Run it in the Herdr space where the new agents should start. Old tabs can be closed.
- Follow-ups verify the exact candidate checkouts, including unchanged repositories. The previous lead's goals, contract and checks provide context. Git identities, source paths and pinned commits must remain available. New work uses a separate local branch per repository and fresh tabs. Each run has its own incremental draft.
- The new request inherits the role configuration, provider review mode, security option, stage policy, timeouts and parallelism. Prior approvals and issue-closing references do not carry over. Repairs default to three. Use `continue SESSION_ID --repairs 1 "New task"` to set a different budget.
- After an interrupted setup or failed follow-up, resume the pending run. The previous verified branch and drafts remain available from history. A new request requires a retained, verified latest run.

### Find a supervisor command

Press **?** on the home screen to see all shortcuts grouped by purpose. Press Enter to return to your selection. The session prompt opens with a short summary and suggested commands. A paused run suggests `/resume`. A stopped run needs `/restart`. For the full dashboard, use `/status`.

| Input at the session prompt | Result |
| --- | --- |
| `/help` or `?` | Suggested actions and the topic index |
| `/help inspect` | Progress, checks, assignments and provider prompts |
| `/help run` | When to resume, continue, pause, stop or restart |
| `/help capacity` | Inspect providers, change role settings and resolve cooldowns |
| `/help queue` | Schedule or reorder future tasks |
| `/help steer` | Review changes to the current task |
| `/help session` | Rename, get help or leave |
| `/help cleanup` | Preview worktree cleanup or session deletion |
| `/help all` | All commands available in this prompt, grouped by purpose |

For a specific command, include its slash. For example, `/help /queue` explains the task list and `/help /queue move` explains how to move a pending task. You can omit the slash when the name differs from a topic. Try `/help resume` to understand repair totals. A keyword such as `/help approval` searches the command names and descriptions. Looking up an action never runs it.

During a report wait, press Enter and type `/help` to see commands available there. Press Enter at the supervisor prompt to return. If you need the full session prompt, use `herdteam open SESSION_ID` in another terminal.

### Session prompt

Use **↑** to recall an earlier command and **↓** to move forward to your unfinished input. Edit the line before pressing Enter. The session prompt and the supervisor prompt during report collection share the last 100 inputs for that session. Returning to the picker and reopening the same session preserves recall until you exit HerdTeam. Other sessions and confirmation prompts have separate input. HerdTeam keeps command recall in memory and never writes a shell history file.

This uses Python’s standard `readline` module, including macOS libedit. Redirected input and Python builds without that module use plain input. Use `/history` for the persistent record of runs and verified commits.

Use `/status`, `/status --plain`, `/history`, `/repos`, `/agents`, `/agents JOB_ID`, `/permissions`, `/watch` or `/help`. Use `/rename NAME`, `/resume` or `/resume 4` to change the name, resume work or raise the existing repair total. Enter a new task directly or use `/continue TASK` after successful delivery. `/back` or `/quit` leaves the prompt.

While waiting for an agent report, press Enter for inspection, queue edits or steering. Agents can keep working. Use `/agents JOB_ID` for the provider, model, pane, paths and available summary. Empty input returns to the dashboard. Use a second terminal with `herdteam open SESSION_ID` to leave report collection running. Provider approvals stay in their original panes.

### Queue and steering

Use **T** on the home screen to see tasks. For an independent feature, add it to the queue. For a correction that affects the current delivery, use steering. During active work, plain text prompts you to choose.

| Session prompt | Shell command |
| --- | --- |
| `/next Add monthly exports` | `herdteam queue SESSION_ID add "Add monthly exports"` |
| `/queue` | `herdteam queue SESSION_ID` |
| `/queue edit TASK_ID Export PDF` | `herdteam queue SESSION_ID edit TASK_ID "Export PDF"` |
| `/queue move TASK_ID 1` | `herdteam queue SESSION_ID move TASK_ID 1` |
| `/queue cancel TASK_ID` | `herdteam queue SESSION_ID cancel TASK_ID` |
| `/queue run` | `herdteam queue SESSION_ID run` |
| `/clarify Dates include the final day` | `herdteam clarify SESSION_ID "Dates include the final day"` |
| `/steer Replace polling with events` | `herdteam steer SESSION_ID "Replace polling with events"` |
| `/steering` | `herdteam steering SESSION_ID` |
| `/apply ID` or `/withdraw ID` | `herdteam apply SESSION_ID ID` or `herdteam withdraw SESSION_ID ID` |
| `/pause` then `/resume` | `herdteam pause SESSION_ID` then `herdteam resume SESSION_ID` |
| `/stop` then `/restart` | `herdteam stop SESSION_ID` then `herdteam restart SESSION_ID` |

**Queue execution.** Only pending tasks can be edited, moved or cancelled. Positions start at 1. An active supervisor drains the queue in order after successful delivery. On an idle completed session, start with `/queue run`. A new task gets its own repair budget, fresh tabs and the verified commit for every repository. Queue management works from a second terminal. The supervisor running the task must also be on this version.

If a task blocks, fails verification or exhausts repairs, later tasks remain pending. Inspect the active run, resolve the problem and use `/resume` or `/resume 5` to raise its repair limit. After a crash, resume in the original Herdr workspace. The first run directory holds `control.json` and a separate lock for short updates. Each queued task or approved correction has a stable ID linked to the new run before any Git setup. Recovery uses that link to resume the same run. A task marked running has been assigned a run. Check the session status to see whether that run is paused or blocked.

**Steering and approvals.** A proposal holds new work and draft delivery. Review the run, revision, stage, jobs, repositories, checks and permission mode. Type `apply ID` with the displayed proposal ID to accept, or press Enter to withdraw. If the prompt is interrupted, inspect `/steering` and use `/apply ID` or `/withdraw ID`. Only one proposal can be open. If the preview has become stale, withdraw it and preview again. If the supervisor has paused, resume it after deciding.

Clarifications and scope changes both require review. HerdTeam retains the old branch, reports and worktrees, then creates a fresh revision from the task's original pinned commits. Unverified changes stay in the old run. Confirm the lead's revised plan before any new writer starts, even in continuous mode. Check the assignments and tests against your correction. The selected repositories and provider permissions stay fixed. All verification runs again, including checks that might be unaffected. A completed delivery accepts new tasks through continuation or the queue.

**Pause and stop.** Both prevent new prompts, integration and delivery at safe boundaries. A Git operation or provider call already underway can finish. Stop persists until restart. Neither command kills processes, types into provider tabs or grants permissions. Inspect outstanding tabs separately. Use the session prompt or shell to resume, restart or start an idle queue.

### Storage and cleanup

The first run directory stores a versioned `session.json` with the display name and ordered run IDs. Discovery treats older records as single-run sessions and leaves files untouched. Each continuation records its parent and session in its own `run.json`. The supervisor locks the root and current run before dispatch. Readers can inspect saved state while work proceeds.

The session ID follows the latest run for status and resume. **Cleanup always targets the exact run ID supplied.** Press **X** on the home screen to choose a run or use `/cleanup [RUN_ID] [--dry-run]` at the session prompt. Omitting the run ID there selects the latest run. Review the listed paths and type the exact run ID for completed work or `abandon RUN_ID` for unfinished work. Finish or cancel pending tasks and resolve outstanding steering before cleaning the latest run. Keep the latest verified worktrees if you plan another request.

Press **D**, use `/delete` or run `herdteam delete SESSION_ID` after cleaning every run, including superseded revisions. Preview with `/delete --dry-run` or `herdteam delete SESSION_ID --dry-run`. Only `delete SESSION_ID` confirms the move. The supervisor moves the session's records, drafts and reports together under `trash/SESSION_ID-RANDOM/` in the state directory. It prints the destination. Git branches and source repositories remain in place. To recover the history, move all run directories back to the state directory with their original IDs, without overwriting any existing directories. Restoring history leaves the worktrees cleaned.

## Inspect, resume and clean up

Use the eight-character run ID printed in the supervisor tab.

```sh
herdteam status a1b2c3d4
herdteam resume a1b2c3d4
```

Reports, briefs, the candidate worktree and `run.json` live under `~/.local/state/herdr-team/<run-id>/` by default. Set `HERDTEAM_HOME` to a private directory outside your repositories to relocate future runs. Keep that setting consistent when resuming.

### Read the terminal dashboard

In an interactive UTF-8 terminal, `run`, `demo` and `resume` update a single screen. The workflow shows the current round. The table lists each agent's role, pane and result. A wide window also shows the provider, model and repository details. **Report** means a handoff file exists and the supervisor still needs to validate it. **Passed** means the supervisor accepted a successful check or review. **Integrated** means the writer's commits are on the local candidate branch.

When you use `--approve`, the supervisor leaves the live display to show the plan and ask for a decision. Provider prompts still belong to the agent's tab. A blocked agent appears with its pane and reason when available. The supervisor leaves a summary in your terminal on completion or interruption.

| Command | Output |
| --- | --- |
| `herdteam status a1b2c3d4` | One snapshot of the latest round, including the repair limit, findings and candidate revisions. |
| `herdteam status a1b2c3d4 --watch` | Read-only view in a second terminal. It reloads the saved run every two seconds and checks for blocked agents about every ten seconds. Ctrl+C exits this view without interrupting the supervisor. |
| `herdteam status a1b2c3d4 --plain` | All rounds, individual commit subjects and checkout paths. |
| `herdteam status a1b2c3d4 --ui > status.txt` | A formatted snapshot without terminal control sequences. |

The dashboard uses the Python standard library. Set `NO_COLOR=1` for a monochrome layout. Redirection, CI and terminals with `TERM=dumb` default to the original log format. Use `--plain` with `run`, `demo` or `resume` to keep the full event log and JSON plan visible in any terminal.

### Recover a blocked verification

When a QA or review agent reports a missing dependency or unavailable runtime, inspect its evidence before allocating another repair. Use the original Herdr space or workspace to retry. Older runs work from their saved jobs and results.

```bash
herdteam recovery a1b2c3d4
herdteam env a1b2c3d4 check
herdteam recover a1b2c3d4 --dry-run
herdteam recover a1b2c3d4
```

1. The preview checks the candidate commits, report and retry budget. It lists possible Maven inputs from successful QA on the same commits.
2. If no Maven cache is ready, an interactive recovery can offer to import those directories. Check the paths and type `import` only for trusted inputs. For a noninteractive shell, import them explicitly first.
3. The supervisor archives the blocked attempt and creates a fresh agent checkout, mailbox and dependency copy. All jobs remain bound to their recorded commits. Previously completed jobs are reused.
4. The replacement agent reruns verification. A successful result proceeds through the remaining gates. A confirmed defect still follows the normal repair rules. If multiple jobs are blocked, use `/recover JOB` to choose one.

**Recovery does not increase the repair total.** Only read-only verification roles can retry automatically. Writer edits, provider safety holds, permission prompts, quota holds, unknown blockers and confirmed defects require their existing handling. A blocked agent cannot approve its own verification by reporting an environment problem. Closed or still-open original tabs keep their original reports. Inspect those tabs before cleanup.

| Session command | CLI example | Purpose |
| --- | --- | --- |
| `/env` | `herdteam env a1b2c3d4` | Discover manifests, runtime binaries and local container images. |
| `/env check` | `herdteam env a1b2c3d4 check` | Compare host tools with agent access, inspect local images and verify caches and Maven BOMs. |
| `/env profiles` | `herdteam env a1b2c3d4 profiles --json` | See profile fingerprints, previous successful usage and current inputs. |
| `/cache` | `herdteam cache a1b2c3d4` | Inspect dependency counts, generations and bytes. |
| `/cache import maven PATH` | `herdteam cache a1b2c3d4 import maven PATH1 PATH2 --repo api` | Combine trusted dependency directories into a new snapshot. |
| `/cache verify` | `herdteam cache a1b2c3d4 verify` | Check every saved artifact against its recorded digest. |
| `/cache prune` | `herdteam cache a1b2c3d4 prune --dry-run` | Preview expired and superseded snapshots. |
| `/cache clean` | `herdteam cache a1b2c3d4 clean --dry-run` | Preview all matching snapshots. Both removal actions require confirmation without the preview flag. |
| `/recovery` | `herdteam recovery a1b2c3d4 --json` | List blocked verification jobs, categories, attempts and remaining retries. |
| `/recover` | `herdteam recover a1b2c3d4 r2-qa` | Retry the blocked job and continue the existing run. |
| `/verification` | `herdteam verification a1b2c3d4 --json` | Show check results, status and source of evidence. |
| `/verification maven` | `herdteam verification a1b2c3d4 maven --repo api` | Explicitly run the isolated offline build described below. |
| `/knowledge` | `herdteam knowledge a1b2c3d4` | Read discoveries from successful QA and session notes. |
| `/knowledge add TEXT` | `herdteam knowledge a1b2c3d4 add "Use synthetic fixtures"` | Give future agents a session note. Keep secrets out of shared notes. |

#### Runtime provisioning and agent checks

Run `/env check` before retrying. HerdTeam probes the installed JDK, compiler and Maven outside the checkout. It checks the Java target, verifies that Maven uses the selected Java major version and records the tool paths and versions. Discovery includes standard Java and Maven home variables, SDKMAN, Homebrew and common macOS and Linux install directories. To select specific trusted installations for a recovery, run the following in the original workspace.

```bash
HERDTEAM_JAVA_HOME=/opt/jdk-21 HERDTEAM_MAVEN_HOME=/opt/apache-maven \
  herdteam recover a1b2c3d4
```

A previous attempt may have unpacked tools under `/tmp/herdr-RUN_ID-tools`. A preview can suggest these paths without executing them. Interactive recovery can offer these tools even when QA stopped on a missing Docker image. Only confirm installations you recognize. HerdTeam remembers the selection for this run and rechecks paths and hashes of launchers and selected version files. It never installs or downloads tools.

Each relevant job receives a private launcher. Its `environment.runtime.preflight` command runs inside the agent tab and records observations for that attempt and candidate. The launcher supplies the Java and Maven homes and updates the tool search path for each command. Maven runs offline. With a single managed Maven repository, the launcher selects the job's private copy. With multiple repositories the agent must select the matching copy from the brief.

#### Approve an image pull and local tools

Run `/recover --dry-run` to inspect proposed changes. For a missing image dependency, HerdTeam checks whether the exact reference appears in the candidate's committed Dockerfile. It recognizes literal tagged or digest-pinned `FROM` references and simple `ARG` defaults. For an image-only failure, only images identified in the blocker and confirmed absent by the local Docker engine are eligible. BuildKit recovery also checks the related production and smoke Dockerfiles. If Docker reports a permission error, check Docker Desktop and access from the supervisor terminal first.

Run `/recover` in the original workspace. Review the registry and image, local Docker socket and installation paths. The prompt shows the options that apply.

| Input | Effect |
| --- | --- |
| `setup` | Validate the proposed JDK and Maven, then pull the listed images. |
| `pull` | Pull the listed images without approving additional tools. |
| `trust` | Validate and use the proposed tools when no download is needed. |
| `skip` | Proceed without optional tools when the image is already local. |
| Enter | Cancel without using a retry. |

Only the interactive supervisor can make an approved download. The approval applies to the displayed references for this invocation. Previews, automatic retries, `--auto` and noninteractive runs cannot authorize downloads. Docker uses its configured registry access. Pulled images stay in the local Docker cache, including after a later step fails. HerdTeam rechecks the candidate, handoff, selected tools and image IDs before retrying. A cancelled or failed setup leaves the original job and retry budget intact.

**Agent Docker access is checked separately.** An image recovery requires the same image ID inside the agent. If the agent reports a denial, inspect its tab and use the provider's normal approval flow if appropriate. Have the agent rerun the preflight and affected checks, finish its handoff, then use `/resume`. The preflight alone never satisfies a QA or review check.

#### Recover a BuildKit Maven cache

A successful Maven test in a container can use a private copy of the managed repository while a Dockerfile build sees an empty cache mount. When QA reports missing Maven artifacts in BuildKit, run `/recover --dry-run` in the session. The preview lists the committed Dockerfiles, local base images, verified file count and any proposed downloads.

1. Check the module and smoke-test inputs. This recovery supports one Maven module with a recognized Maven Temurin builder and a cache at `/root/.m2/repository`. It includes nested Dockerfiles in test, tests, integration and smoke directories. A current managed Maven snapshot is required.
2. Run `/recover`. Type `buildkit` to prepare the cache offline. If the preview lists missing dependencies or images, `setup` approves those downloads and cache preparation together. Press Enter to cancel. The supervisor rechecks the handoff and candidate before acting.
3. The supervisor copies verified artifacts into a project-specific [BuildKit cache namespace](https://docs.docker.com/reference/dockerfile/#buildkit-built-in-build-args). The preparation build uses a generated Dockerfile, a private artifact directory and checksums. Its build steps have networking disabled. No project scripts run during preparation. The original project files stay unchanged.
4. The replacement agent uses the supplied `environment.buildkit_prefix` before both `docker build` and the shell command that runs the original smoke script. This shares the prepared cache with nested Docker builds. The agent needs a fresh Docker preflight, matching image IDs, a successful build using that prefix and the complete verification report.

**Downloads.** Only exact missing release paths derived from the committed POM are proposed for Maven Central. These include imported BOMs, the parent POM and explicitly versioned direct dependencies and plugins. The supervisor checks published checksums before adding a new cache generation. Dynamic versions, snapshots, private repositories and arbitrary transitive resolution require a trusted cache import. Missing smoke-test images follow the same exact-reference approval rules as production images. Approved downloads can remain cached even if a later operation fails.

**Access and retries.** A prior Docker denial can show as stale when later QA evidence records successful access after approval. This does not grant Docker access. If the supervisor cannot inspect the local Docker engine, restore access in the original terminal first. If the replacement agent needs approval, handle it in that tab and have the agent rerun its assigned preflight. A report of a current permission denial still pauses recovery.

The cache persists in the local builder until Docker removes it. Later verification jobs in the same run reuse the namespace while the module, input files, snapshot and base images match. Docker cleanup and HerdTeam cache cleanup are separate. A prepared cache never counts as a passed test.

An explicit recovery can use one additional BuildKit attempt per logical job after its positive dependency budget has been exhausted. Setup must succeed before the attempt is recorded. A repeated setup with the same namespace, automatic resumption and a zero dependency budget cannot use this exception. Existing repair limits, prior handoffs and required checks are preserved.

#### Recover unreadable runtime JARs

A build can pass Maven verification and still fail in the final image. A dependency copied with mode `0600` belongs to the build user. A different runtime user cannot read it. HerdTeam now stages verified JARs and POMs as `0644` under `0755` directories inside a private temporary directory. The source, managed cache, agent copies and Dockerfiles keep their original permissions.

The new cache namespace includes a permission policy version. The launcher uses that namespace as the BuildKit sandbox hostname so a build cannot reuse an old layer with private dependencies. This affects the build steps only. Runtime containers retain their configured hostnames. Before QA starts, the supervisor verifies every seeded file by checksum as root and again through a read-only mount as the final numeric Dockerfile user. A bare UID uses the same numeric GID for the probe. For root, inherited, named or unresolved users, the preview shows a conservative `65534:65534` probe. This checks dependency readability only. The original image and smoke tests still have to run.

If the latest full QA failed after older BuildKit setup, check `/recovery`. A `DEPENDENCY_UNREADABLE` diagnosis requires evidence of a private cached JAR that the non-root user could not read. A missing class alone is insufficient. Unrelated failures, provider holds or changes to the candidate, handoff, module, snapshot or local images prevent this recovery.

1. Run `/recover --dry-run` in the original workspace. Check the images, Dockerfile users and probe identities.
2. Run `/recover` and type `buildkit` to approve one offline migration. This works at the repair limit with a positive dependency retry setting, even after the ordinary retries and the initial setup attempt have been used. Cancellation or failed preparation spends nothing.
3. The supervisor archives the failed QA report and dispatches fresh QA at the same commits. Prior successful independent results are available to the agent for review only when the plan, environment and toolchain match. The agent must account for every check and rerun packaging and affected smoke checks. A successful build stage alone is insufficient. A second packaging failure needs investigation before another repair.

#### Environments and dependency storage

HerdTeam scans up to five subdirectory levels in each relevant checkout. It identifies supported manifests, hashes build inputs, records tool paths and inspects local Dockerfile base images. Preflight reports missing host tools as advisory because agents can use a container or a separate JDK. It cannot prove every transitive dependency is available. Agents report missing dependencies separately from test failures. Execution profiles and successful usage are saved with the run. The next request in the session can recognize an unchanged profile. Operator notes are stored in the session controls.

Dependency snapshots live in `$HERDTEAM_HOME/cache/projects`, under the state directory by default. Scope includes the repository path, Git identity and configuration fingerprint, OS, architecture and package manager. Reusing the same trusted checkout allows separate sessions to share its snapshots. Use separate state directories for different trust or package source boundaries. A new import replaces the active selection. Supply all required roots in one command. Conflicting payloads and symlinks are rejected. SHA-256 manifests detect changes after import. Local metadata and checksums do not authenticate a publisher, so import only trusted sources.

| Manager | Input directory and coverage |
| --- | --- |
| Maven | Local repository root. Imports release JARs and POMs with Maven Central metadata and matching checksum sidecars. No settings, snapshots or credentials. |
| Gradle | Gradle user home. Imports content-hashed dependency files under `caches/modules-2/files-2.1`. |
| npm | npm cache root. Imports verified SHA-512 payloads from `_cacache/content-v2`. Request logs and HTTP metadata are excluded. |
| pip | Trusted wheel directory. Imports wheel files for offline installation. |

The Gradle and npm adapters supply artifacts only. A fresh build may also need resolver metadata. Agent builds use local images. Use interactive recovery to approve a missing image download. No agent receives write access to the shared store through this feature. Each relevant job gets a private copy under its mailbox. Normal run cleanup removes those copies and preserves shared caches. Inspect or prune project caches before removing the final checkout. Cache limits apply per repository and manager, excluding private job copies. Expired generations are ignored until pruned or refreshed.

#### Retry limits and evidence

Edit the optional `recovery` section in the installed `team.json`. These are the defaults.

```json
{
  "recovery": {
    "enabled": true,
    "environment_retries": 2,
    "dependency_retries": 2,
    "flaky_test_retries": 1,
    "retry_backoff_seconds": 15,
    "cache_max_mb": 2048,
    "cache_days": 30
  }
}
```

Limits apply per logical job, including across restarts. Set `enabled` to false for manual retries only. Dependency and restricted-network failures share a budget and require existing managed inputs. Runtime and environment failures share another. A suspected flaky test needs an explicit blocked handoff and has its own diagnostic budget. A confirmed failed test stays failed. Automatic retries observe the backoff. Retries leave provider permissions unchanged. A supervisor image pull requires its own explicit approval.

For missing dependencies or runtimes, unchanged inputs hold the retry. A transient environment failure allows one diagnostic attempt on the same inputs, subject to the configured budget. A blocked JVM job from an older installation may have exhausted its positive environment budget before it had a job launcher. In that case, an explicit `/recover` can use one additional attempt per job with a newly validated toolchain. This exception never runs automatically, never resets the existing counters and requires a successful agent runtime preflight. Setting the environment budget to zero disables it.

The verification register distinguishes agent reports from supervisor checks. A previous QA summary can explain how to run a build. It cannot authorize delivery. Focused QA receives targeted checks. Full QA retains every required check. Matching supervisor whitespace evidence can be shared within the active process. The supervisor repeats the final Git check before producing a draft.

For a trusted project with blocked QA, `/verification maven` explicitly runs an offline clean verification in a local, network-disabled Maven container. It requires a single matching Maven module, an existing Maven Temurin image in its Dockerfile and a managed cache. The supervisor sends committed sources and a fresh dependency copy through standard input. The non-root container has a read-only root filesystem, temporary working storage and no host mounts. A successful build with a clean test summary records an evidence fingerprint. A different image ID, platform, dependency snapshot, manifest, candidate, command or check list prevents reuse. The job still needs its complete QA handoff, any additional checks and all applicable reviews.

### Guide a repair

Use `/help repair` in the session or run the equivalent commands from a terminal. These controls apply to the current run. A new request starts with its own settings.

| Session command | Terminal example | Effect |
| --- | --- | --- |
| `/repairs` | `herdteam repairs a1b2c3d4` | Show failed rounds, group counts, typical stage times and saved guidance. |
| `/findings` | `herdteam findings a1b2c3d4` | List open groups with priority, ID and related rounds. |
| `/findings ID` | `herdteam findings a1b2c3d4 ID` | Read every linked note and the decision history. Use `--all` for earlier entries. |
| `/guide TEXT` | `herdteam guide a1b2c3d4 "Cover all reported boundary cases together"` | Append a direction for the next repair lead. |
| `/repairs fixed` | `herdteam repairs a1b2c3d4 fixed` | Keep the configured writer models. Use `auto` to restore escalation. |
| `/triage ID defer REASON` | `herdteam triage a1b2c3d4 ID defer "Track naming in issue 42"` | Defer an eligible finding on the paused candidate. |

**Preserving work.** A new repair starts from the current integrated commits. Guidance and model settings are saved when the supervisor starts that round. Later instructions go to the following repair. Guidance cannot change the scope or remove original checks. Use `/steer` or `/clarify` for a change that needs a new plan and verification. Older checkpoints need no conversion. Existing assignments and reports are reused. The next new repair picks up the new behavior.

**Verification.** The lead identifies targeted regression checks separately from the complete checks. Focused QA and independent review run together on the diff from the previous candidate, including affected callers and contracts. Their jobs have names such as `r2-f-qa` and `r2-f-review`. A defect here can skip the expensive full checks on a failing candidate. When the focused checks clear, full QA runs on the integrated candidate. All required reviewers and any required security review then check the full changes from the original baseline. Only this full verification can authorize a draft. A successful repair can take longer because it includes both stages.

**Progress and timing.** The register reconstructs findings from saved reports. Overlapping lines in the same file suggest a relationship. Inspect the individual notes before treating them as one defect. A full check can resolve a previously reported issue. A focused check alone cannot clear unrelated issues. Use `/findings --all` to see resolved, recurring, accepted and deferred entries. Both `/findings --json` and `/repairs --json` include the register, timing and recorded decisions.

Before the next repair the estimate uses the median elapsed time through full review for up to three recent repairs. During work it uses the last five samples per stage and elapsed time. Parallel jobs count once. Older runs use mailbox timestamps when available. Estimates can include waits and exclude stages with no timing history. The estimate covers one round through review. Further repairs and delivery time are unknown.

**Repeated failures.** After two failed rounds, automatic escalation can use a stronger writer model already selected on the same team and provider, subject to quota. Sol can move to Astra and Hydrogen to Neon. Explicit model overrides and CLI defaults stay in place. The preset and provider permissions stay unchanged. The supervisor pauses if the same location recurs three times, three comparable rounds show no reduction in groups, four rounds fail, or only optional findings remain. Inspect `/findings`, add guidance if useful and use `/resume` to acknowledge the pause. An exhausted budget still needs a higher total for additional repairs.

**Operator decisions.** P0 is critical, P1 is high priority, P2 is required and P3 is optional polish. Only groups entirely rated P3 by regular reviewers qualify. QA failures, security findings, unrated notes and higher priorities remain blocking. With the supervisor idle, inspect `/findings ID` and use one of the following commands with an explicit reason.

- `/triage ID accept REASON` accepts the finding as it stands.
- `/triage ID defer REASON` records a follow-up decision. It does not create an issue or queue a task.
- `/triage ID reopen REASON` restores the requirement before resuming.

Use `/resume` to reevaluate. Decisions apply only to the exact report group, candidate and verification stage. A focused decision cannot clear a full review. The original reports stay intact. The audit history and reasons appear in the local draft, so keep reasons suitable for that audience.

### Extend a repair limit

Round `r0` is the initial work. Repairs start at `r1`. New runs and demos allow three repairs by default. A plain resume keeps the saved limit, including on older runs. To raise the total after the first repair failed, run the following in the original desktop space or TUI workspace.

```sh
herdteam resume a1b2c3d4 --repairs 3
```

This allows rounds `r2` and `r3`. Repeating the same command adds no extra attempts. HerdTeam rejects a lower limit. The supervisor checks the candidate against the recorded commits and reuses completed jobs. When a new repair starts on resume, a fresh lead tab opens at the reviewed commits. The previous lead tab can be closed once its work is complete.

The lead receives reviewer notes grouped by overlapping file and line ranges or matching text. Each note retains its sources. Recurring groups identify earlier rounds so the lead can revisit the previous fix and request regression checks. QA and review still have to pass before delivery.

When verification exhausts the limit, `partial-rN.md` records the integrated commits, report paths, outstanding findings and a command to extend the run. It stays available after subsequent repairs. Older runs may have only the individual reports. You can extend those runs directly. Keep the candidate intact and skip cleanup while you intend to resume.

### Diagnose a paused agent

While waiting, the supervisor checks for blocked agents. You can also run `herdteam status RUN_ID` from another terminal. Look for the tab name, provider, pane and the reported type of prompt. If Herdr supplies no reason, inspect that tab. HerdTeam uses structured status and leaves decisions about sensitive operations to you.

- A blocked agent needs attention in its own tab. Resolve the prerequisite, then ask it to complete the same brief and replace its blocked result. Resume from the original desktop space or TUI workspace. The supervisor reuses accepted reports and worktree commits.
- If the lead returned an empty plan (`"waves": []`), repeating `resume` reads that same report. For implementation work, ask the lead to replace the result for the same brief with at least one real writer assignment, then resume. If the request depends on unstaged files from the original checkout, the lead should report `BLOCKED`. Normal runs see committed snapshots only. A new wave cannot make those files appear.
- If startup timed out, inspect the tab and finish sign-in or trust review. If prompt delivery is uncertain, check its history before pasting the displayed prompt once. Never blindly submit a second copy.
- If the candidate changed, a conflict occurred, an agent exited before reporting, or the original session was lost, inspect the saved worktrees and reports before recovering manually. Resume depends on live session identities for outstanding work. Abrupt interruption during a Git write can require manual reconciliation.
- To publish later, inspect `git status`, the exact branch, commit and intended remote in the candidate checkout. Check for an existing pull request or merge request, then use your normal GitHub or GitLab workflow with the generated title and body. If code changes, repeat verification.

### Retire a finished or unfinished run

If you intend to resume, keep agents with unfinished work open and skip cleanup. Otherwise, stop any running supervisor with Ctrl+C in its original tab and close this run's agent tabs. Ctrl+C alone leaves the agents running.

```sh
herdteam cleanup a1b2c3d4 --dry-run
herdteam cleanup a1b2c3d4
```

The preview lists the worktrees and retained branch. Cleanup checks for an active supervisor. For desktop runs it checks live Core terminals before and after confirmation. Close the run’s tabs, including numbered continuation tabs. Closing the window alone can leave those terminals running. If Core is unreachable, restore access and retry. For unfinished TUI runs it checks for named agents in the current session when available. If the TUI is unreachable, verify the listed tabs are closed yourself.

| Run state | Type when prompted | Result |
| --- | --- | --- |
| Completed | `a1b2c3d4` | Remove clean worktrees and keep the branch, draft and reports. |
| Unfinished, including a demo waiting for its first plan | `abandon a1b2c3d4` | End the run and remove clean worktrees. Keep the branch and run records. Resume is no longer available. |

Any other answer cancels. A demo's original sample repository remains in the `demos` directory. Cleanup never deletes the source repository or the feature branch.

### Ignored files and backups

Cleanup checks the candidate and every recorded agent checkout, including retries and earlier repair rounds. The summary shows logical file sizes, including tracked files. Actual disk space recovered can differ because of shared storage, links, compression and separate dependency caches.

| Command | What it does |
| --- | --- |
| `herdteam cleanup RUN_ID --dry-run` | Group ignored files by top-level path, list changes and show blockers across repositories. |
| `herdteam cleanup RUN_ID --dry-run --details` | List each ignored file. Git marks ignored files with `!!` and untracked files with `??`. |
| `herdteam cleanup RUN_ID --backup` | Type `backup RUN_ID` to save private copies without removing any worktrees. |
| `herdteam cleanup RUN_ID --include-ignored` | Remove worktrees including **all** ignored files after confirmation. Type `RUN_ID ignored` or `abandon RUN_ID ignored` for unfinished work. |

The same options work with `/cleanup` or the **X** prompt. These commands work with existing run records. Review ignored files closely. Git can ignore private settings, local databases and credentials alongside build output. Move anything valuable out of the worktrees first. Cleanup checks again after confirmation. Tracked changes, untracked files, nested repositories, locked worktrees and unsaved detached commits still block removal.

Backups go into a new private `backup-RUN_ID-*` directory beside the run. Keep it private because it includes ignored files. Each changed checkout has its original repository and revision in `head.json`, staged and unstaged binary-capable patches, and any extra files under `files/`. To restore, start with a clean checkout at that revision. Apply nonempty patches in order with `git apply --index staged.patch` then `git apply unstaged.patch` using the paths in the backup. Review extra files before copying them back. Resolve index conflicts and move untracked or ignored symlinks aside before backing up.

For a new run you can explicitly designate disposable output directories, for example `herdteam run --clean-output build --clean-output ui/dist "Update the dashboard"`. Each path is literal and relative to each repository root. Choose directories that contain only disposable output across the selected projects. After verified delivery, HerdTeam checks for closed agents and removes only ignored regular files under those paths in agent worktrees. It leaves the candidate, source repositories and symlinks alone. If agents are still open, their state cannot be checked or a checkout is unsafe, inspect the preview and clean up manually later. This option is off by default and applies only to that run.

If cleanup stops, inspect the named worktree with `git -C "/path/to/worktree" status --ignored`. Preserve any edits, untracked files and ignored build outputs you need. For a detached commit that has no local branch, create a branch at that commit before retrying, for example `git -C "/path/to/worktree" branch saved-work HEAD`. If cleanup was interrupted after removing some worktrees, rerun the same cleanup command to finish.

Older versions report “Retaining unfinished worktrees” even when the checkouts are clean. Run `herdteam upgrade`, then preview the same run ID again.

## Trust and verification

Use only repositories whose code, hooks, configuration, and tests you trust. Both providers can receive task details, issue text and repository context. Keep secrets and production data out. Worktrees separate ordinary edits but share Git metadata and the local machine. The launcher requests normal Codex workspace restrictions and Antigravity's terminal sandbox. Availability depends on the provider and host. Reviewer write restrictions are instructions plus clean-checkout checks. They are not an OS security boundary. No auto-approval bypass flag is passed.

The included tests use real Git with simulated agent responses and simulated issue data. Run them from the repository root with `python3 -B -m unittest discover -s tests -v`. They do not consume provider quota. The separate `herdteam demo` is the live integration test.

## References

- [Chase's original development team article](https://x.com/0xchasetm/status/2109980695787454803) · [Readable mirror](https://xitter.cf/0xChaseTM/article/2109980695787454803)
- [Herdr desktop commands](https://github.com/herdrdev/herdr-app/blob/master/docs/commands.md) · [Herdr Core](https://github.com/herdrdev/herdr-core)
- [Herdr TUI agent automation](https://herdr.dev/tui/docs/agent-automation/) · [Supported agents](https://herdr.dev/tui/docs/agents/)
- [Codex models](https://developers.openai.com/codex/models/) · [Codex CLI flags](https://developers.openai.com/codex/cli/reference/)
- [Google Antigravity models](https://antigravity.google/docs/models/) · [CLI flags](https://antigravity.google/docs/cli/reference/) · [Skills](https://antigravity.google/docs/skills/)
