# Portable post-patch workflow

Preserve the Python runner and the evidence contract in SKILL.md. Map this orchestration to the currently available internal delegation and execution tools. Do not use an unregistered plugin workflow or external agent. Keep each reviewer independent of the artifact author when internal subagents are available. This workflow does not grant permission to run target code.

## 1. Inventory

Require the finding, repository, immutable vulnerable base, patched ref or patch file (exactly one), and a safe relative output directory with no `..`. Ask for missing inputs before executing. Scaffold a source-evidence plan using the bundled Python CLI. Record the base/patch commits or patch hash, changed files, submodules, and root cause. Keep the user's original worktree untouched and do not fetch network dependencies.

## 2. Four fixed coverage lenses

Delegate these read-only lenses independently when possible; each returns observations and concrete proposals with a stable ID, kind, rationale, exact covered invariant/path, and implementation strategy:

- Root cause: original safety assertion plus a distinct root-cause variant; sibling callers, alternative entry/output, error and teardown paths.
- Behavior: stable benign behavior requiring byte-identical output and targeted non-security boundary regressions.
- Adjacent security: newly introduced ownership, cleanup, authorization, bounds, concurrency, error handling, and state-transition vulnerabilities.
- Harness: smallest deterministic project-native suite, sanitizer, or bounded fixed-seed corpus plus a benign control exercising the component on both sides.

Missing lenses are coverage gaps. Do not let parallel agents edit the same plan or run the target.

## 3. Plan

Have one author consolidate proposals and write helper artifacts only in the plan's checks directory. Read print-schema; include every required kind and sorted IDs. Invoke real project code. Use argv arrays, safe placeholders, and per-check scratch directories. Exploit/variant checks are side-blind and emit a flushed PPV_REACHED line immediately before a security assertion. Do not conflate error-type, timing, or liveness behavior with that assertion. Choose source/build/runtime honestly. Preserve pinned submodules. Forward only needed non-secret toolchain variables, knowing their values are recorded. Run validate-plan. If a required check cannot honestly be constructed, preserve the incomplete plan and report BLOCKED.

## 4. Execute once

After confirming authorization to execute the target in an appropriate OS/container sandbox, run the bundled engine once on the pinned plan. Worktree isolation is not a host sandbox. Preserve result.json, report.md, plan.snapshot.json, patch.diff, raw logs, helper artifacts, findings, and gaps. Exit 0 is complete without findings, 1 is complete with findings, 10 is incomplete, and 64 is invalid input. Read artifacts after nonzero exits; never rerun solely to seek a pass or invent an assessment when no result exists.

## 5. Two independent read-only reviews

- Surface completeness: read actual source and find omitted siblings, entry/output paths, boundaries, errors, or teardown paths beyond declared covers fields.
- Evidence integrity: read result, patch, plan snapshot, raw logs, and content-addressed helper artifacts. Verify hashes, real component execution, non-vacuous assertions, markers, and that evidence supports each kind. Reject mocks, reimplemented vulnerable logic, unarchived relevant helpers, and unsupported conclusions.

Each reviewer returns a lens, approval boolean, specific concerns with check IDs, and a nonempty list of artifacts actually read. Keep reviewer concerns separate from runner findings and gaps. Reviewers neither edit artifacts nor rerun validation.

## Result status

- NEEDS_REPAIR if any supported runner finding exists, even alongside gaps.
- BLOCKED if assessment is incomplete or gaps remain without a supported finding.
- REVIEW_REQUIRED if complete with no findings but two independent evidence reviews are missing, reject approval, or read no evidence.
- READY_FOR_HUMAN_REVIEW only if complete, no findings/gaps, and both reviewers approved after reading evidence.

Always require human review before acceptance. Return status, exact runner assessment, evidence level, artifact paths, reviewer concerns, and coverage limits. After revision, pin fresh inputs and preserve prior results.
