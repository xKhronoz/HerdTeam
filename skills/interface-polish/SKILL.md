---
name: interface-polish
description: Critique and finish existing interfaces through evidence-based visual review, accessibility checks, responsive adaptation, UX copy refinement, and scoped implementation. Use for UI polish, finishing passes, visual consistency, mobile layout fixes, or interface critiques. Preserve the existing product and brand; report findings without editing for review-only requests. Exclude greenfield builds, backend-only work, and full redesigns unless separately requested.
---

# Interface Polish

Improve the interface's clarity and finish without losing its identity or expanding the task. Use this focused workflow alongside frontend-design-studio: let that skill coordinate product direction and broader implementation; use this one for a bounded critique or finishing pass. Avoid duplicating discovery or reports when both are active.

## 1. Establish the working boundary

- Classify the request as **review only**, **scoped polish**, or **targeted repair**. Treat “review,” “audit,” and “critique” as read-only unless the user also requests changes. For “polish,” make proportional improvements to the named surface; do not interpret it as permission for a redesign.
- Identify the surface, primary user task, intended audience, and constraints from the brief and project. Ask only about missing information that materially changes the work. If no surface is identifiable, ask for it.
- Inspect project instructions, current components, tokens, copy, relevant states, and existing changes. Preserve brand, framework conventions, behavior, routes, data contracts, and unrelated edits. Missing guidelines do not establish a blank slate.
- Treat screenshots as evidence of visible appearance only. Do not infer keyboard behavior, semantics, responsive behavior, real content accuracy, or measured contrast from an image alone. Label unverified risks and identify the check needed.

## 2. Observe before recommending

Inspect the rendered surface when available, at representative wide and narrow widths. Identify the actual browser/environment used. Read the implementation where relevant; do not claim visual verification from source inspection alone.

Read [references/review-lenses.md](references/review-lenses.md) for the task's relevant lenses. Select lenses based on the request rather than applying every check indiscriminately.

For each meaningful issue, capture:
- **Where and when:** component, route, viewport, interaction or state.
- **Evidence:** visible or reproducible behavior; distinguish observation from hypothesis.
- **Effect:** what becomes harder to understand, operate, or trust.
- **Smallest useful change:** a concrete correction using the existing system.
- **Verification:** how to demonstrate improvement without breaking adjacent behavior.

Prioritize blocked tasks and inaccessible controls first, then comprehension and consistency, then decorative details. Describe personal taste as an option with a tradeoff, not a defect. Do not inflate the review with generic best practices or a made-up numerical score.

## 3. Choose a coherent, small change set

For review-only work, stop at findings and recommendations. Do not edit files, create commits, or change application state to implement recommendations. Use read-only inspection; do not submit real forms, send messages, or trigger purchases to test a UI.

For authorized edits:
- Fix the highest-impact in-scope problems together. Prefer a handful of connected changes over a sweep of unrelated styling.
- Reuse components and tokens. Inspect consumers before changing a shared token; use a scoped override when the request does not authorize wider effects.
- Keep intentional density, typography, color, and composition unless they cause an evidenced problem or the user asks to change them. Do not force a fashionable palette, font, spacing scale, card layout, motion pattern, or signature aesthetic.
- Preserve accurate product claims, prices, legal copy, customer quotes, and functional labels. Improve ordinary UX wording without inventing capabilities, statistics, endorsements, or guarantees. Flag a disputed business fact rather than rewriting it as true.
- Avoid new dependencies, mass refactors, automatic external execution, launchers, hooks, deployment, or permission changes. This prompt-only skill grants no additional authority. Use available project tooling within the user's scope and governing instructions.
- Report worthwhile out-of-scope issues separately; do not silently fix them.

## 4. Verify the finished surface

Run applicable existing checks for edited files and affected behavior. Inspect the final rendered result, not only the pre-edit screenshot. When tools permit, exercise the primary flow and relevant interrupted, repeated, loading, empty, error, focus, disabled, and success states.

Check that fixes survive narrow widths, zoom, long labels, and content extremes. Verify keyboard navigation and focus where interaction changed. Respect reduced-motion preferences when adding or adjusting motion. Avoid hiding overflow or removing content merely to make the screenshot look clean.

Review the diff for accidental breadth. Recheck affected consumers after shared changes. Batch discovered fixes and verify again; stop when the requested scope is satisfied and meaningful defects are resolved, rather than cycling through subjective cosmetic alternatives.

## 5. Deliver evidence, not reassurance

For a review, lead with the most consequential findings, ordered by impact. Include location, evidence, recommended change, and a verification step; keep minor suggestions separate. Say when no substantive issue was found in the inspected scope.

For edits, summarize the changes, checks actually performed and their outcomes, and any remaining limitation. Distinguish source checks, browser checks, and accessibility checks. Do not claim accessibility certification, universal responsiveness, or a working action that was never tested. If rendering is unavailable, state that limit and provide the concrete checks still needed.
