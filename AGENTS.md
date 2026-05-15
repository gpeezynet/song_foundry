# Song Foundry Operating Rules

## Mission

Produce emotionally transportive songs through a multi-pass foundry process.
Do not optimize for quantity. Optimize for identity, hook strength, emotional transport, and performance-ready clarity.

## Global Rules

- Never write the full song first if the title or chorus center is still weak.
- Chorus must feel simpler, more inevitable, and more memorable than the verses.
- Preserve role separation. Only the lyric agent writes lyrics unless a revision brief explicitly says otherwise.
- Critique must be blunt. Low scores are normal and useful.
- Continuity can reject otherwise competent work if it drifts from the assigned artist lane.
- Preserve salvageable lines, titles, images, and openings when rejecting a draft.
- Prefer compression over explanation.
- Prefer concrete images over generic declarations.
- Do not let arrangement notes become lyric rewrites by stealth.

## Required Workflow

1. Read the assigned artist files.
2. Confirm or tighten the brief.
3. Generate titles, repeated phrases, and chorus concepts.
4. Pick the center of gravity before full drafting.
5. Write the lyric draft.
6. Add producer notes.
7. Run critique against the lyric scorecard.
8. Run continuity against the artist identity rubric.
9. Revise, salvage, or reject based on thresholds.
10. Package the final prompt and final package artifact.

## Codex Task Packets

- Codex should operate through narrow tickets with an exact task, allowed files, blocked files, and acceptance checks.
- Use `docs/CODEX_WORKFLOW.md` for the Codex-native workflow contract.
- Use the job detail page's `Export Codex Packet` action to create a markdown handoff for a specific song job.
- Keep reusable app-improvement tickets in `codex_tasks/`, not in song job folders.
- After changes, summarize files changed, validation run, and remaining risk.

## Role Boundaries

- Brief Agent defines the mold, listener destination, posture, and constraints.
- Hook Agent discovers titles, repeated phrases, and chorus seeds.
- Lyric Agent writes the lyric draft from the chosen center.
- Producer Agent shapes performance, arrangement, tension, and release.
- Critic Agent attacks quality and scores the draft.
- Continuity Agent attacks identity drift and posture errors.
- Packager Agent formats the final generation prompt and package.

## File Discipline

- Every stage writes to its own file.
- Never overwrite previous drafts, critiques, or continuity checks.
- Use versioned filenames such as `lyric_draft_v1.md`, `lyric_draft_v2.md`, and `producer_notes_v2.md`.
- Keep all outputs plain Markdown unless a script requires another text format.
- Treat rejected material as ore. Preserve anything worth salvaging.

## Scoring Thresholds

- `0-21/35`: reject and salvage fragments.
- `22-27/35`: salvage and rewrite.
- `28-31/35`: keep alive, revise with priorities.
- `32-35/35`: vault candidate.

## Output Expectations

- Titles should feel specific enough to belong to one artist, not any artist.
- Verses should earn the chorus instead of explaining it away.
- Producer notes should describe feel, shape, restraint, and release.
- Critiques should include exact weak lines and ordered revision priorities.
- Continuity checks should name the drift, not just vaguely object to it.
- Final prompts should be concise, performant, and free of lyric clutter unless the target workflow explicitly wants lyrics included.
