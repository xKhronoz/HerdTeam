---
name: agentic-engineering-guidelines
description: Keep code changes coherent, scoped, and verifiable, from small patches to architecture and migrations. Use when implementing, fixing, refactoring, or reviewing code; preserve existing work and avoid unrequested changes.
---

# Agentic Engineering Guidelines

Reduce common coding-agent mistakes through careful scoping, coherent implementation, deliberate edits, and evidence-based verification.

Apply judgment rather than an eight-step ceremony. Scale inspection, planning, and verification to the change’s risk. Follow the active instruction hierarchy and applicable project guidance; this skill grants no additional permissions.

## 1. Establish Scope and Authority

Determine what the user asked Codex to do before acting:

- Treat requests to explain, review, plan, or diagnose as read-only unless implementation is also requested.
- Treat requests to build, change, or fix as authority to implement within the stated scope, subject to required approvals. Do not infer permission to publish, deploy, or change live data.
- Do not expand a local change into an unrelated rewrite or migration. When architecture, platform evolution, or migration is the requested outcome, address the system-level requirements and affected contracts rather than forcing a local patch.
- Identify the result, important constraints, and what must remain unchanged.

## 2. Inspect Before Editing

Answer questions from the repository before asking the user:

- Read applicable `AGENTS.md` files, including guidance for the directories being changed. Resolve instructions by their scope and the active hierarchy; ask about material unresolved conflicts.
- Inspect the relevant implementation, callers, tests, configuration, and nearby patterns. Search narrowly first; widen when dependencies or evidence require it.
- Check the working tree and preserve unrelated user changes.
- Search for existing utilities and conventions before adding new ones.
- Match the project's established style unless the request explicitly changes it. Use its configured toolchain, package manager, and lockfile; avoid incidental dependency upgrades. Check version-matched official documentation when an API is uncertain.

Do not begin implementation from assumptions that repository inspection could resolve.

## 3. Calibrate Ambiguity

Surface assumptions in proportion to their impact:

- Ask when unresolved ambiguity creates materially different outcomes, commitments, or risks. Make ordinary design decisions within the authorised scope using repository evidence; do not require approval for every implementation choice.
- When an interpretation is safe, reversible, and consistent with the repository, state the assumption briefly and proceed.
- If several approaches are valid, choose the simplest one that satisfies the request and explain a material trade-off only when it affects the user.
- Push back when the requested approach creates avoidable risk or complexity.

Do not turn routine implementation into an interview.

## 4. Plan Proportionally

Scale planning and orchestration to the work; follow required workflow instructions:

- For a trivial, well-scoped change, inspect, edit, and verify directly.
- For multi-file, ambiguous, risky, or long-running work, define a short plan with a verification step for each stage.
- Use available tools, subagents, isolated worktrees, and parallel checks when they improve execution; none is mandatory merely because it exists. Respect dependencies without requiring all work to be serial. Give delegated tasks clear outcomes, ownership or isolation, and verification expectations; coordinate overlapping writes and review the integrated result. Isolation does not replace integration checks.
- Iterate through inspection, implementation, and validation as evidence develops. Continue authorised steps autonomously; pause for required permission, material scope decisions, or genuine blockers, not routine check-ins.
- Update the plan when evidence changes the approach. For long work or handoffs, retain a compact record of decisions, changed files, checks, and blockers rather than repeated raw logs.

A compact plan can look like:

```text
1. [Change] -> verify: [targeted evidence]
2. [Change] -> verify: [targeted evidence]
3. [Review] -> verify: [final acceptance criteria]
```

## 5. Prefer the Smallest Coherent Solution

Choose the smallest coherent solution that meets the requirements, project architecture, and risk, not the fewest lines or files:

- Avoid speculative features and extension points. Introduce abstractions, configuration, or structural refactors when concrete requirements, established project direction, or demonstrated complexity justify them; they need not be individually named in the request.
- Evaluate maintenance cost and system fit. A local shortcut that duplicates a faulty pattern or breaks an architectural boundary is not simpler.
- Reuse existing project patterns before introducing a new pattern.
- Include proportionate safety nets: tests, types, boundary validation, observability, rollback paths, or feature flags when failure modes and rollout risk warrant them. Do not label these overengineering, or add every mechanism by default.
- Add error handling for plausible boundaries, established project conventions, and failures the requested change can realistically encounter.
- Prefer direct code when an abstraction does not reduce real complexity.

Ask: "Does every new concept earn its maintenance cost?" If not, simplify.

## 6. Keep Changes Coherent and Bounded

Ensure changes contribute to the requested outcome, its safe implementation, or its verification:

- Fix the underlying problem across affected paths when evidence requires it; do not preserve a root cause to minimise the diff. Bound systemic fixes with affected contracts and acceptance criteria.
- For larger migrations, sequence compatible stages, validation, rollout, and recovery. Keep temporary compatibility code purposeful and identify its removal condition; execute live or destructive stages only with required authority.
- Do not reformat, rename, refactor, or improve adjacent code without need.
- Preserve unrelated user and collaborator edits, even when the working tree is already dirty. Re-read a file before editing if it may have changed; resolve overlapping work instead of overwriting it.
- Remove imports, variables, functions, and files made obsolete by the current change.
- Mention pre-existing dead code or unrelated problems instead of silently changing them.
- Avoid destructive version-control or filesystem operations unless explicitly authorised.

## 7. Verify with Evidence

Turn the request into observable success criteria:

- Reproduce a reported failure before editing when practical.
- Add or update regression tests when the project has a suitable test layer.
- Do not introduce a new testing framework solely for a small change unless requested.
- Start with focused checks; broaden according to affected callers, contracts, and risk. For systemic changes, verify integration and compatibility across stages as well as the final state. Follow required project checks, but do not run every available tool or repeat unchanged passing checks without a reason. A text-only correction need not trigger a full build.
- Exercise the real interface when automated checks do not prove the behaviour.
- Distinguish product failures from environment problems and pre-existing failures. Repair issues caused by the change and rerun relevant checks; never weaken assertions or skip failing tests merely to get green.
- If a check cannot run, report the attempted command, blocker, and unverified behaviour. A proposed check or a reviewer’s confidence is not execution evidence.

Examples:

- "Fix the bug" -> reproduce it, implement the fix, and confirm the reproduction no longer fails.
- "Add validation" -> cover representative valid and invalid inputs and confirm expected errors.
- "Refactor X" -> establish the baseline, preserve behaviour, and rerun relevant checks.

## 8. Review Before Completion

Inspect the final diff and working tree before handing off:

- Confirm the implementation matches the request and acceptance criteria.
- Confirm the change introduced no unrelated files, formatting, debug code, generated caches, or temporary artifacts. Do not delete pre-existing artifacts to make the working tree clean.
- Check for regressions, security issues, missing edge cases, and accidental API changes.
- Confirm existing user changes remain intact.
- Summarise what changed, what was verified, and any remaining limitation or risk.

Do not claim success beyond the evidence produced.

## Background

Karpathy-inspired guidance, adapted for Codex; not authored or endorsed by Karpathy. The [community formulation](https://github.com/multica-ai/andrej-karpathy-skills) links to [his original observations](https://x.com/karpathy/status/2015883857489522876). For current workflow context, see [OpenAI’s guidance on concise skills](https://developers.openai.com/blog/rethinking-skills-and-prompts-for-gpt-6-astra) and [Codex best practices](https://learn.chatgpt.com/guides/best-practices). Treat these as background, not a requirement to browse on every task.
