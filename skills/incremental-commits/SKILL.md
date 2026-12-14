---
name: incremental-commits
description: Plan and deliver small, reviewable Conventional Commits while implementing code, tests, configuration or documentation. Use for Git commit requests, splitting a mixed diff, drafting scoped subjects and explanatory bodies, or submitting a HerdTeam writer checkpoint.
---

# Incremental commits

## Choose one outcome at a time

1. Read the assignment, applicable repository instructions and recent subjects. Check `git status --short`, `git diff` and `git diff --cached`. Identify existing user changes before editing.
2. Group edits by the behavior someone would want to review or revert together. Keep an implementation and its focused regression test together when both are yours. Separate independent fixes, mechanical refactors and unrelated documentation. Make prerequisites land first.
3. Finish one coherent change, inspect the exact diff including new files and run the narrowest meaningful check. Keep each step usable. A small task may need just one commit. Avoid empty, broken, per-file, timer-based or WIP commits.
4. Commit or hand off this increment **before starting the next**. The same file can change again in a later increment. Preserve other people's work and honor file ownership. Never include secrets, unrelated artifacts or unverified claims.

## Write the message

- Use `type(scope): imperative description`. Choose a short, stable component such as `auth` or `audit-log`. Describe the observable change, avoiding vague subjects such as "update files". Use lowercase type and scope, no final period and at most 72 characters for the subject in HerdTeam.
- Choose `feat` for a new capability, `fix` for a defect, or `docs`, `test`, `refactor`, `perf`, `build`, `ci`, `style`, `chore` or `revert` as appropriate. Choose by the change's purpose, independently of your role.
- Leave a blank line after the subject. Explain the prior problem or constraint, why this change addresses it, and material consequences or trade-offs. Use concrete details from the diff. Keep the body distinct from the subject. Include checks only when actually run.
- For an incompatible change use `type(scope)!: description` and end the body with a separate `BREAKING CHANGE: ...` paragraph explaining migration. Include `Refs: #123` only when the issue is known and relevant. Reserve closing keywords for the approved pull request or merge request.

```text
fix(audit): preserve the project filter in CSV exports

The export path dropped the active project filter and returned unrelated
rows. Reuse the list query so the download matches the visible results.
```

## Hand off a HerdTeam increment

Follow this mode when a HerdTeam writer brief supplies a result path. Leave all edits unstaged. Only the supervisor may write Git history. Return exactly one result in the brief's expected shape using the current checkout SHA. List every changed path, including both sides of renames. Include the actual check and result in `evidence`. Set `commit.subject` and `commit.body` separately.

Set `more` to true only if another distinct change remains within the assignment. Stop after writing the result. Wait for a fresh brief with the committed SHA and a new result path before editing again. Use false on the final increment. If blocked, explain the blocker and use the brief's BLOCKED format. Never bypass the supervisor by staging or committing directly.

## Work in a standalone checkout

If authorized to commit, stage only the intended paths or hunks. Inspect the complete staged diff and run `git diff --cached --check`. If the index already holds unrelated work, preserve it and use safe path-limited operations or ask how to separate mixed hunks. Avoid broad staging, resets, hook bypasses and history rewrites. Pass the subject and body as separate Git message paragraphs. Verify the resulting SHA, message, paths and remaining changes before proceeding. Report the ordered SHAs and checks. Keep commits local unless explicitly asked to publish.

For message-only requests or read-only roles, return proposed messages and file groups without modifying Git.
