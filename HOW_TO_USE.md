# How To Use Song Foundry

Song Foundry is a local-first songwriting workflow. The files are the source of truth. The app is the control surface.

## What This Tool Is For

Use Song Foundry to:

- create song jobs
- run a structured foundry pass
- inspect briefs, hooks, lyrics, producer notes, critiques, and continuity checks
- salvage good fragments into artist vaults
- compare jobs
- package final prompts

Do not treat it like a one-prompt song slot machine. The value is in the pipeline, not the single click.

## Install And Run

Install dependencies:

```powershell
pip install -r requirements.txt
```

Run the local app:

```powershell
python app.py
```

Open:

```text
http://127.0.0.1:5000
```

## Demo Workflow

Use this path when you want the app to make sense quickly:

1. Create a new job.
2. Run full pass.
3. Review the lyric draft.
4. Review the critique.
5. Export or compile the final package.
6. Export the Codex packet for a focused follow-up task.

This demonstrates the intended creative loop: idea to brief, hook lab, draft, critique, drift check, producer notes, final prompt, render review, and revision or vault salvage.

## Fastest Way To Start

1. Open the app.
2. Go to `New Job`.
3. Pick an artist.
4. Enter a title seed, request text, and any lane or posture overrides.
5. Choose one of:
   `Create Job`
   `Create + Run Brief`
   `Create + Run Full Pass`
6. Open the job detail page and inspect the generated files.

## Standard Workflow

The normal flow is:

1. `request.md`
2. `brief.md`
3. `titles.md`
4. `chorus_lab.md`
5. `lyric_draft_vN.md`
6. `producer_notes_vN.md`
7. `critique_vN.md`
8. `continuity_check_vN.md`
9. `final_prompt.md`
10. `final_package.md`
11. Optional post-render review: `generation_review_vN.md`
12. Optional corrected prompt: `final_prompt_vN+1.md`

If critique or continuity is weak, rerun those stages or revise the lyric and run the pass again.

## Using Codex Packets

Use Codex for narrow tickets, not loose full-song generation. The job detail page includes `Export Codex Packet`, which downloads a markdown handoff with the job identity, current stage status, latest source files, request context, summaries, allowed files, blocked files, and acceptance checks.

Codex workflow documentation lives in `docs/CODEX_WORKFLOW.md`. Reusable app-improvement tickets belong in `codex_tasks/`; song-specific work stays in the job folder.

## Using The UI

### Dashboard

Use the dashboard to see:

- recent jobs
- critique scores
- stage completion
- salvage queue
- artist breakdown

### New Job

Use the new job form when you want to create a fresh job from scratch.

Important fields:

- `Artist`
- `Song Title Seed`
- `Song Type`
- `Emotional Target`
- `Posture`
- `Sonic Lane Override`
- `Request Text`
- `Producer Archetype`

### Job Detail

Use the job detail page to:

- read every generated markdown file
- validate the job
- compile the final package
- salvage fragments to the vault
- rerun critique
- rerun continuity
- run a full pass
- edit job files inline

Inline edits write directly back to the markdown files in the job folder.

### Artists

Use artist pages to inspect:

- manifest
- banned moves
- voice guide
- sonic lane
- reference phrases
- vault entries
- associated jobs

### Vault

Use the vault page to search recovered:

- titles
- hooks
- lines
- images
- salvage notes

### Compare

Use the compare page to put two jobs side by side and review:

- critique score
- continuity status
- strongest lines
- final prompt framing

### Producers

Use the producer page to inspect the reusable production archetypes. These are arrangement lenses, not lyric rewrites.

## Using The CLI

Create a job scaffold:

```powershell
python scripts/create_song_job.py --artist rob_flo --title "Where Mercy Was"
```

Create a job and run the full pass:

```powershell
python scripts/create_song_job.py --artist harland_reed --title "Station Light Confession" --run full --producer-archetype haunted_country
```

Validate a job:

```powershell
python scripts/validate_outputs.py jobs/inbox/2026-03-29_rob_flo_where_mercy_was
```

Compile the final package:

```powershell
python scripts/compile_final_package.py jobs/inbox/2026-03-29_rob_flo_where_mercy_was
```

After an external Suno/Udio render, write `generation_review_v1.md`. If its `overall_render_status` is `revise_prompt`, create the corrected prompt shell:

```powershell
python scripts/create_prompt_revision.py jobs/inbox/2026-03-29_rob_flo_where_mercy_was
```

Salvage a job into the artist vault:

```powershell
python scripts/salvage_to_vault.py jobs/inbox/2026-03-29_rob_flo_where_mercy_was
```

Run a foundry pass:

```powershell
python scripts/run_foundry_pass.py jobs/inbox/2026-03-29_harland_reed_station_light_confession --from-stage brief --to-stage package
```

Rank job candidates:

```powershell
python scripts/rank_job_candidates.py
```

Run a 3-draft lyric bakeoff from a brief:

```powershell
python scripts/run_song_bakeoff.py jobs/inbox/2026-03-29_harland_reed_my_name --force
```

## What Gets Written Where

Artists live in:

```text
artists/<artist_id>/
```

Jobs live in:

```text
jobs/inbox/<date>_<artist>_<title>/
```

Producer archetypes live in:

```text
producers/
```

Vault material lives in:

```text
artists/<artist_id>/vault/
```

## How To Think About Scores

The current labels are:

- `flagship`: strong candidate
- `filler`: alive, but not top tier
- `salvage`: mine it and rewrite
- `dead`: pull fragments and move on

The point is not to protect your feelings. The point is to sort the ore.

## Recommended Working Loop

1. Create a job.
2. Run the full pass.
3. Read the critique before touching anything.
4. Read the continuity check second.
5. Edit only the file that actually needs the change.
6. Rerun critique and continuity.
7. Compile the final package once the draft is truly ready.
8. Salvage anything worth keeping if the job stalls or fails.

## Current Sample Jobs

You can inspect these immediately:

- `jobs/inbox/2026-03-29_rob_flo_where_mercy_was`
- `jobs/inbox/2026-03-29_harland_reed_station_light_confession`

## If Something Breaks

Check these first:

1. Did the job folder actually contain the required markdown files?
2. Did a file still contain scaffold placeholder text?
3. Did a stage rerun create a newer `vN` file than you expected?
4. Did critique or continuity block packaging for a valid reason?

If you want the system to stay trustworthy, fix the markdown or rerun the right stage. Do not paper over the failure in the UI.
