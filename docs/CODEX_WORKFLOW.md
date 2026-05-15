# Codex Workflow

Song Foundry is a file-first creative pipeline. The app is a control surface over markdown files, not the source of truth. Codex should work inside that structure as a workflow engineer and stage-specific helper.

## Operating Model

- Treat each song job as a folder of durable handoff files.
- Work through narrow tickets with a specific stage, goal, allowed files, and acceptance checks.
- Keep machine stages and creative stages separate.
- Use machine stages for validation, packet export, package compilation, routing, and UI support.
- Use creative stages for brief, hook lab, lyric drafting, critique, continuity, producer notes, final prompts, and render review.
- Do not overwrite prior drafts, critiques, continuity checks, producer notes, prompt revisions, or packages.
- Preserve versioned files such as `lyric_draft_v1.md`, `lyric_draft_v2.md`, and `final_prompt_v2.md`.
- Produce a clear summary after every change: files changed, behavior changed, validation run, and any remaining risk.

## Intended Song Workflow

```text
idea -> request.md -> brief.md -> titles.md -> chorus_lab.md -> chorus_gate.md -> lyric_draft_vN.md -> drift_check_vN.md -> producer_notes_vN.md -> critique_vN.md -> continuity_check_vN.md -> revision_brief_vN.md -> final_prompt.md -> final_package.md -> generation_review_vN.md -> final_prompt_vN+1.md
```

The chorus center must be chosen before a full lyric draft. If the title or chorus center is weak, Codex should tighten that stage instead of writing the full song.

## Codex Task Packets

A Codex task packet is a reusable markdown handoff for one job and one task. It should give Codex enough context to act without turning the session into a loose lyric generator.

Each packet should include:

- job folder
- working title
- artist
- current stage status
- latest stage source files
- request context
- brief summary
- critique summary when present
- continuity status when present
- exact Codex task
- files allowed
- files not allowed
- acceptance checks

Use the job detail page's `Export Codex Packet` link, or visit:

```text
/jobs/<job_id>/codex-packet
```

Optional query parameters can prefill the task:

```text
/jobs/<job_id>/codex-packet?stage=critique&task=Create%20a%20revision%20brief%20from%20the%20latest%20critique.
```

## App Improvement Tickets

Reusable tickets for improving Song Foundry itself belong in `codex_tasks/`, not inside song job folders. Song jobs should stay focused on songs. App tickets should name the code or documentation change, files allowed, files not allowed, validation commands, and acceptance checks.

## Guardrails

- Preserve role separation. Only the lyric stage writes lyrics unless a revision brief explicitly assigns lyric revision.
- Do not let arrangement notes become lyric rewrites by stealth.
- Preserve salvageable titles, images, lines, and openings when rejecting a draft.
- Prefer compression over explanation.
- Keep final prompts concise and performant.
