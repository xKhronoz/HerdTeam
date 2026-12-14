# HerdTeam skills

The [team configuration](../team.json) assigns these skills to roles. The installer includes the folders below with their supporting files. A role uses a skill only when its task calls for it.

| Skill | Roles | Purpose |
| --- | --- | --- |
| [agentic-actions-auditor](agentic-actions-auditor/SKILL.md) | `platform`, `security` | Check permissions, inputs and outputs in CI workflows that run agents. |
| [agentic-engineering-guidelines](agentic-engineering-guidelines/SKILL.md) | `lead`, `backend` | Keep changes scoped and verify the outcome. |
| [devcontainer-setup](devcontainer-setup/SKILL.md) | `platform` | Generate and check a local development container. |
| [differential-review](differential-review/SKILL.md) | `review`, `review-codex`, `security` | Compare the integrated revision against the base and review QA evidence. |
| [frontend-design-studio](frontend-design-studio/SKILL.md) | `frontend` | Plan and implement an accessible interface. |
| [grill-me](grill-me/SKILL.md) | `lead` | Stress-test a design through a user-requested interview. |
| [handoff](handoff/SKILL.md) | `release` | Summarize a session for another agent when requested. |
| [incremental-commits](incremental-commits/SKILL.md) | `backend`, `frontend`, `platform`, `tests`, `docs` | Hand off individual changes with scoped Conventional Commit messages. |
| [interface-polish](interface-polish/SKILL.md) | `frontend`, `qa` | Review interaction, layout, accessibility and responsive states. |
| [modern-python](modern-python/SKILL.md) | `backend` | Choose and configure Python project tooling. |
| [post-patch-validation](post-patch-validation/SKILL.md) | `qa` | Assess local regression evidence before accepting a fix. |
| [property-based-testing](property-based-testing/SKILL.md) | `tests` | Define invariants and test broad input ranges. |
| [sharp-edges](sharp-edges/SKILL.md) | `backend`, `review`, `review-codex` | Check for error-prone APIs and unsafe defaults. |
| [supply-chain-risk-auditor](supply-chain-risk-auditor/SKILL.md) | `platform`, `security` | Assess dependency and package maintenance risks. |
| [unslop](unslop/SKILL.md) | `docs`, `release` | Edit prose for clarity while preserving meaning. |

## Using the bundle

Open the linked instructions for prerequisites and examples. HerdTeam provides file paths, and it embeds the commit workflow in each writer brief. The supervisor controls Git writes and report paths. Project scope, permissions and the role brief take precedence over optional instructions. No skill can independently authorize new tools, external requests, additional agents or uploads.

The core launcher requires Python 3.10 or newer. The optional patch-validation and supply-chain helpers require Python 3.11 or newer. Tools such as browsers, language test runners, scanners and container engines must be available separately. External design references are optional. The installer never installs those tools or runs skill helpers.

## Sources and notices

The Trail of Bits adaptations retain [the upstream revision](https://github.com/trailofbits/skills/tree/82fe8226252622fa807643bdca1710901198553a), change notes and a copy of CC BY-SA 4.0 in each applicable directory. HerdTeam adapts the Actions auditor and differential reviewer to local defensive checks and the supervisor’s JSON handoff.

The [interview](grill-me/LICENSE) and [handoff](handoff/LICENSE) skills retain Matt Pocock’s MIT notices. [Unslop](unslop/LICENSE) retains Lauren Tan’s MIT notice. The project-specific engineering, frontend, interface and commit guidance includes its own references where applicable. Keep per-skill licenses and attribution with any redistributed files.
