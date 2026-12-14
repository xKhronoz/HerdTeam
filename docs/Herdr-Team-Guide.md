# Herdr development team

Give one lead a task in a Git repository. The lead chooses who works on it, agrees on interfaces and assigns files. A local Python program opens the corresponding Codex and Antigravity tabs in Herdr, integrates the changes, sends the resulting commit to QA and review, and prepares a pull request draft.

The target is a **local feature branch with an evidence-backed PR description**. You decide whether to publish. The program has no push, merge, deployment or issue-comment command.

## First run on macOS

From the root of your HerdTeam checkout, run these commands in Terminal.

```sh
sh install.sh
herdteam doctor
herdr
```

Then run this **inside a Herdr shell**. It uses your signed-in accounts and consumes model quota.

```sh
herdteam demo
```

The demo creates a tiny Python project with no remote, asks Codex to fix blank greetings and Antigravity to write tests, and exercises integration, QA and review. The starting repository stays on `main`. If the demo passes, the terminal prints the separate candidate checkout, commit ID and PR description. Run `python3 -B -m unittest -v` in that checkout for a direct check.

The original shell is the supervisor. Look for the tab ending in `-lead` to talk with the lead. Keep the supervisor running. The other tabs open in the background. Use Herdr to inspect any tab asking for trust, sign-in, permission or a decision. A CLI may prompt for each new worktree. Only trust repositories and actions you recognize.

Requirements are Python 3.10+, Git with an author identity for your own projects, Herdr with `agent start` support for `codex` and `agy`, and both signed-in CLIs on the shell PATH. The installer copies the launcher and team configuration to `~/.local/share/herdr-team` and links `~/.local/bin/herdteam`. It refuses to overwrite existing files and leaves your shell and provider settings alone. If necessary use `~/.local/bin/herdteam` directly. You can also run the launcher in your checkout by absolute path without installing.

## Uninstall or upgrade

1. Finish active runs and close the corresponding agent tabs. To remove a completed run's clean worktrees, run `herdteam cleanup RUN_ID` before uninstalling. Inspect incomplete or dirty worktrees manually.
2. Run the following from the HerdTeam source checkout. Use the latest checkout if your original copy predates the uninstaller.

```sh
sh uninstall.sh
```

For a custom prefix, use the same absolute path used for installation, for example `HERDTEAM_PREFIX="$HOME/tools" sh uninstall.sh`.

The script verifies the launcher symlink before unlinking it. It moves the installed files and configuration to a private backup directory under the prefix's `share` folder and prints the location. A missing or unrelated launcher alongside an existing installation stops the script. Inspect the paths before changing anything manually.

The source checkout, custom configuration outside the install directory, Herdr integrations, user skills and project branches stay in place. The script preserves the run directory (`~/.local/state/herdr-team` or `HERDTEAM_HOME`). It can contain registered Git worktrees and uncommitted work. Keep it until you have reviewed the runs and removed worktrees through Git or HerdTeam.

To upgrade, update the source checkout with `git pull --ff-only`, uninstall the old copy, run `sh install.sh` with the same prefix and then run `herdteam doctor`. Reapply any custom role settings from the backup. Remove the backup manually once you have confirmed the new installation works.

## Everyday commands

In Herdr, change into your local repository. Start from the commit you want to build on. The team reads the committed HEAD, excluding staged and unstaged local edits. The source checkout stays on its original branch.

```sh
herdteam run "Add CSV export to the audit log. Respect filters and project access."
herdteam run --issue 42
herdteam run --issue 42 "Preserve the existing API response format."
herdteam run --lead agy "Make the settings page usable on a phone."
herdteam run --approve --security "Add read-only project members."
```

Each line starts a separate run. To talk first, enter `herdteam run` with no prompt and switch to the lead tab. Supply issue numbers for the repository's GitHub.com `origin`. Issue intake reads the title and body. It does not import comments. Without `gh`, lookup uses the public GitHub REST API. For private issues, install GitHub CLI and run `gh auth login` first, or paste the relevant requirements directly. For GitLab, Jira and other hosts, give the lead a text brief.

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

Only the assigned writers launch. Even a single-writer job gets a separate QA session and cross-provider review. The supervisor performs Git integration deterministically. A model never chooses arbitrary shell commands for the supervisor to run.

### Control cost and autonomy

| Option | Effect |
| --- | --- |
| `--lead agy` | Change the coordinator for this run. Other specialists keep their assignments. |
| `--parallel 2` | Cap concurrently assigned workers and reviewers. Default 3. Completed tabs stay open for inspection. |
| `--repairs 0` | Stop on the first QA or review failure. Default 1 automatic repair cycle, maximum 2. |
| `--approve` | Pause at the plan, each implementation batch, QA, review and release notes. Answer in the original shell. |
| `--security` | Always include the additional defensive review. The lead may also request it. |
| `--minutes 60` | Set the wait for each outstanding report. Default 45 minutes. A timeout pauses the supervisor and leaves sessions running. |

To change model priority or role instructions across repositories, edit the installed `team.json` or set `HERDTEAM_CONFIG` to the absolute path of a custom copy. A single role can use an explicit model ID, for example `HERDTEAM_MODEL_BACKEND=gpt-6.3-astra herdteam run "Trace and fix the retry bug"`. Use `default` to omit the flag. Use underscores for role names with hyphens. Confirm IDs with `agy models` or the Codex model picker. Model routing is frozen per run.

HerdTeam includes the incremental commit instructions in every writer brief, even with a custom team configuration. Other skill names in the configuration are suggestions. The supervisor sends existing local SKILL.md paths from `~/.agents/skills`, `~/.gemini/config/skills` or `~/.codex/skills`. Agents use them only when relevant and accessible. This avoids copying personal skills into a project or rewriting discovery settings. A provider can request read permission. Browser checks require an available browser tool and a runnable application.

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
3. With `more: true`, the supervisor commits locally and sends a fresh brief with the new SHA to that same tab. With `more: false`, it commits the last change and closes the assignment. Reviewers and QA receive the integrated candidate after all assignments finish.
4. Run `herdteam status RUN_ID` to inspect the subjects and commit IDs. The supervisor records the original and integrated IDs in `run.json`. The IDs can differ after cherry-picking. In the candidate checkout, use `git log -n 10 --format=full` to inspect the bodies.

Finish any runs that used the older, single-commit report format before upgrading.

## How a run moves through the team

1. **Plan.** The lead inspects the code and baseline, specifies acceptance criteria and checks, and groups assignments by dependency. Parallel roles must have disjoint literal file or directory paths.
2. **Build.** Each writer gets a detached Git worktree at the batch's starting commit. The supervisor sends a short Herdr prompt referencing a private brief. A structured result file and a settled CLI are both required. Terminal idle status alone never counts as success.
3. **Integrate.** The supervisor checks changed paths against declared ownership and the writer's report, stages the listed files, runs whitespace checks, commits each increment locally and cherry-picks the ordered commits onto `feat/herdr-<run-id>`. Conflicts halt integration. A later batch receives the updated commit.
4. **Verify.** QA reports each required check, command or manual action, observed result and exit status. The reviewer receives the same commit and QA report. A failure goes to the original lead for a bounded correction and fresh verification. An unavailable check blocks progress.
5. **Deliver.** The supervisor checks for a clean candidate, matching commit IDs and passing verdicts. It runs `git diff --check` and saves `pr.md` and `title.txt` outside the repository. Review the actual diff and evidence before publication. Test evidence is reported by the QA agent. The supervisor validates its structure and commit ID, without independently repeating every test. Remote CI remains a separate check.

## Inspect, resume and clean up

Use the eight-character run ID printed in the supervisor tab.

```sh
herdteam status a1b2c3d4
herdteam resume a1b2c3d4
herdteam cleanup a1b2c3d4
```

Reports, briefs, the candidate worktree and `run.json` live under `~/.local/state/herdr-team/<run-id>/` by default. Set `HERDTEAM_HOME` to a private directory outside your repositories to relocate future runs. Keep that setting consistent when resuming.

- A blocked agent needs attention in its own tab. Resolve the prerequisite, then ask it to complete the same brief and replace its blocked result. Resume from the original Herdr workspace. The supervisor reuses accepted reports and worktree commits.
- If startup timed out, inspect the tab and finish sign-in or trust review. If prompt delivery is uncertain, check its history before pasting the displayed prompt once. Never blindly submit a second copy.
- If the candidate changed, a conflict occurred, an agent exited before reporting, or the original session was lost, inspect the saved worktrees and reports before recovering manually. Resume depends on live session identities for outstanding work. Abrupt interruption during a Git write can require manual reconciliation.
- Stop the supervisor with Ctrl+C. This leaves its tabs, processes and edits in place. Close finished agent tabs yourself. Cleanup asks for the run ID, accepts completed runs only and refuses dirty or ignored files. It keeps the local feature branch and reports. Worktree dependencies, ignored build outputs and caches may need attention first.
- To publish later, inspect `git status`, the exact branch, commit and intended remote in the candidate checkout. Check for an existing PR, then use your normal GitHub workflow with the generated title and body. If code changes, repeat verification. The launcher does not create GitHub Actions or require API keys of its own.

## Trust and verification

Use only repositories whose code, hooks, configuration, and tests you trust. Both providers can receive task details, issue text and repository context. Keep secrets and production data out. Worktrees separate ordinary edits but share Git metadata and the local machine. The launcher requests normal Codex workspace restrictions and Antigravity's terminal sandbox. Availability depends on the provider and host. Reviewer write restrictions are instructions plus clean-checkout checks. They are not an OS security boundary. No auto-approval bypass flag is passed.

The included tests use real Git with simulated agent responses and simulated issue data. Run them from the repository root with `python3 -B -m unittest discover -s tests -v`. They do not consume provider quota. The separate `herdteam demo` is the live integration test.

## References

- [Chase's original development team article](https://x.com/0xchasetm/status/2109980695787454803) · [Readable mirror](https://xitter.cf/0xChaseTM/article/2109980695787454803)
- [Herdr agent automation](https://herdr.dev/tui/docs/agent-automation/) · [Supported agents](https://herdr.dev/tui/docs/agents/)
- [Codex models](https://developers.openai.com/codex/models/) · [Codex CLI flags](https://developers.openai.com/codex/cli/reference/)
- [Google Antigravity models](https://antigravity.google/docs/models/) · [CLI flags](https://antigravity.google/docs/cli/reference/) · [Skills](https://antigravity.google/docs/skills/)
