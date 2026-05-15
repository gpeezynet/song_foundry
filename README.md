# Song Foundry

Song Foundry is a repo-local, text-first workflow for developing songs through narrow agent roles instead of a single roulette prompt. It is built for Codex-style operation: workspace rules live in `AGENTS.md`, reusable role instructions live in `skills/`, artist identity is stored in `artists/`, and each song job moves through explicit handoff files in `jobs/`.

For Codex-native handoffs, see `docs/CODEX_WORKFLOW.md`. The job detail page can export a markdown Codex task packet that summarizes the job identity, latest stage sources, allowed files, and acceptance checks for a narrow task.

## Core Idea

- Brief Agent defines the mold.
- Hook Agent hunts titles, repeated phrases, and chorus gravity.
- Lyric Agent writes the song.
- Producer Agent shapes arrangement and performance.
- Critic Agent scores the draft harshly.
- Continuity Agent protects the artist lane.
- Packager Agent builds generation-ready prompts and the final package.

## Workflow

1. Create a job folder and drop the raw idea into `request.md`.
2. Read the artist files.
3. Write `brief.md`.
4. Write `titles.md` and `chorus_lab.md`.
5. Write `lyric_draft_v1.md`.
6. Write `producer_notes_v1.md`.
7. Write `critique_v1.md`.
8. Write `continuity_check_v1.md`.
9. Revise into `lyric_draft_v2.md` or reject and salvage.
10. Write `final_prompt.md`.
11. Compile `final_package.md`.
12. Optional after rendering in Suno/Udio/etc.: write `generation_review_v1.md`.
13. If the render needs prompt correction, write `final_prompt_v2.md` and recompile the package.

## Repository Layout

```text
song_foundry/
  AGENTS.md
  README.md
  codex_tasks/
  docs/
  artists/
  jobs/
  rubrics/
  scripts/
  skills/
  templates/
```

## Quickstart

Create a new job:

```powershell
python scripts/create_song_job.py --artist rob_flo --title "Where Mercy Was"
```

Validate a job before moving forward:

```powershell
python scripts/validate_outputs.py jobs/inbox/2026-03-29_rob_flo_where_mercy_was
```

Compile the final package artifact:

```powershell
python scripts/compile_final_package.py jobs/inbox/2026-03-29_rob_flo_where_mercy_was
```

Create a corrected generation prompt from a human render review:

```powershell
python scripts/create_prompt_revision.py jobs/inbox/2026-03-29_rob_flo_where_mercy_was
```

Run the local UI:

```powershell
python app.py
```

Then open `http://127.0.0.1:5000`.

## Demo Workflow

Use this path when showing Song Foundry to someone new:

1. Create a new job from the dashboard.
2. Run the full pass to move the idea through brief, hook lab, lyric draft, producer notes, critique, continuity/drift check, final prompt, and package.
3. Open the job detail page and review the lyric draft as a stage artifact, not a final answer.
4. Review the critique and continuity/drift check to see why the loop is structured.
5. Compile or export the final package once the song is ready.
6. Export the Codex packet when a narrow revision or review task should move into Codex.

The point of the demo is to show that Song Foundry is a structured AI songwriting loop, not a one-shot lyric generator.

## V2 Local UI

Song Foundry V2 adds a Flask + Jinja + HTMX control surface over the repo files. The UI reads artist folders, job folders, producer archetypes, and vault entries directly from disk. Markdown remains the source of truth and every action still works from the CLI.

For the full operating guide, see `HOW_TO_USE.md`.

### Included Pages

- Dashboard
- New Job Wizard
- Job Detail with validate / compile / salvage / rerun actions
- Artist List and Artist Detail
- Vault Browser
- Compare Jobs
- Producer Archetypes

### New Engine Scripts

- `python scripts/salvage_to_vault.py <job-path>`
- `python scripts/run_foundry_pass.py <job-path> --from-stage brief --to-stage package`
- `python scripts/rank_job_candidates.py`
- `python scripts/run_song_bakeoff.py <job-path-or-brief> --force`

### UI Behavior

- Job actions write back to markdown files.
- Inline editing writes directly to selected job files.
- Vault contents are stored in artist-local markdown files under `artists/<artist>/vault/`.
- Producer archetypes live in `/producers` and inform arrangement language without rewriting lyric identity.

## Operating Assumptions

- Each stage owns one job and one output surface.
- Previous versions are preserved. Do not overwrite draft history.
- Critique is supposed to be severe.
- Continuity can reject a technically competent draft if it breaks artist identity.
- The chorus is not an afterthought. If the center is weak, stop and fix it first.
- Everything stays human-editable. No database or web app is required for V1.

## Included Assets

- A repo-wide `AGENTS.md` policy file.
- Templates for briefs, scorecards, producer notes, critiques, and prompt packaging.
- Rubrics for lyric scoring, artist identity checks, and chorus strength checks.
- Repo-local skills for each foundry role.
- Artist profiles for `rob_flo` and `harland_reed`.
- Producer archetypes under `/producers`.
- Sample jobs for both artists processed through the foundry.
- Python utilities to scaffold jobs, validate stage completion, compile packages, salvage vault material, run full passes, and rank jobs.
- A local-first Flask dashboard over the repo files.
