---
name: agentic-actions-auditor
description: Review the permissions and trust boundaries of GitHub Actions workflows that run AI agents. Use for static defensive checks of agent inputs, checkout sources, permission scopes, secret handling and output consumers in the assigned repository.
---

# Review agent workflows

Inspect local YAML, referenced local actions, reusable workflow definitions and documented settings. Keep review static. Never trigger jobs, submit test comments, inspect secret values or contact external systems. Respect the assignment and write scope in the HerdTeam brief.

## Map the workflow

1. Start with changed files under `.github/workflows/`. Follow local `uses` references, including composite actions, scripts and reusable workflows. Identify each step that calls an AI provider or launches an agent. Record unresolved references as coverage gaps.
2. Record the event, actor restrictions, repository and ref of checked-out code, runner type, environment approval requirements and effective job-level permissions. Distinguish a documented repository default from an unknown setting.
3. Trace each agent input to its origin. Include issue and PR text, artifacts, repository content, job outputs and logs. Track intermediate environment variables and reusable workflow parameters.
4. Trace every agent output to its consumer. Distinguish a proposed patch or report from an action that changes state. Check the authority of the consuming job separately.

## Check controls

| Boundary | What to verify |
| --- | --- |
| Trigger and actor | Trusted initiation, narrow event scope and an explicit approval boundary for privileged work |
| Checkout and runner | Isolation of contributed code from privileged jobs, credentials and persistent runners |
| Credentials | Least privilege at the job level, narrowly scoped secrets, no unnecessary credential persistence |
| Model context | Untrusted text is handled as data. Instructions and tool permissions come from trusted configuration. |
| Tools and execution | Only required tools are available. Generated text is never treated as executable shell input. |
| External changes | Validated outputs, explicit destinations, human review for privileged writes and protected deployment environments |
| Dependencies | Reviewed action revisions, controlled updates and explicit permissions for reusable workflows |

Check controls in context. An event name alone is insufficient evidence. Cite the relevant file, line, control, concrete consequence and narrow corrective change. Report unresolved settings honestly. In review mode, use the assigned JSON result only. In platform implementation mode, make only authorized edits and validate locally.

## Source and license

Adapted from [Trail of Bits and contributors](https://github.com/trailofbits/skills/tree/82fe8226252622fa807643bdca1710901198553a/plugins/agentic-actions-auditor/skills/agentic-actions-auditor). This HerdTeam adaptation consolidates the review into a local control checklist, omits remote enumeration and attack demonstrations, and uses the team's existing handoff. Original and adaptation are licensed under [CC BY-SA 4.0](LICENSE). No endorsement is implied.
