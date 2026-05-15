from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from textwrap import dedent

from foundry.fileio import (
    JOB_INBOX_ROOT,
    list_job_paths,
    list_job_templates,
    load_job_template,
    read_activity_log,
    read_text,
    relative_to_repo,
    resolve_job_path,
    save_job_template,
    slugify,
    write_text,
)
from foundry.models.critique_summary import CritiqueSummary
from foundry.models.job_summary import JobSummary
from foundry.parser import extract_bullet_pairs, extract_lines_from_section, excerpt, first_heading, markdown_to_html
from foundry.services.bakeoff import bakeoff_summary
from foundry.services.orchestration import (
    candidate_label_for_score,
    rerun_continuity,
    rerun_critique,
    revise_lyric_from_critique,
    run_foundry_pass,
    run_revision_cycle,
    suggest_producer_archetype,
)
from foundry.services.packaging import compile_job_package
from foundry.services.validation import STAGE_REQUIREMENTS, stage_status as compute_stage_status, validate_job
from foundry.services.vault import salvage_job_to_vault


STAGE_FILE_ORDER = [
    "request.md",
    "brief.md",
    "titles.md",
    "chorus_lab.md",
    "chorus_gate.md",
    "drift_check_v1.md",
    "revision_brief_v2.md",
    "draft_a.md",
    "draft_b.md",
    "draft_c.md",
    "judge_hook_power.md",
    "judge_artist_identity.md",
    "judge_producer_truth.md",
    "winner.md",
    "lyric_draft_v1.md",
    "lyric_draft_v2.md",
    "producer_notes_v1.md",
    "producer_notes_v2.md",
    "critique_v1.md",
    "critique_v2.md",
    "continuity_check_v1.md",
    "continuity_check_v2.md",
    "final_prompt.md",
    "generation_review_v1.md",
    "final_prompt_v2.md",
    "generation_review_v2.md",
    "final_prompt_v3.md",
    "final_package.md",
]


def build_request_content(
    job_date: str,
    artist: str,
    title: str,
    lane: str,
    note: str,
    song_type: str = "",
    emotional_target: str = "",
    posture: str = "",
) -> str:
    seed_note = note.strip() if note else "Describe the emotional target, room details, and any non-negotiables here."
    return dedent(
        f"""\
        # Song Request

        - Date: {job_date}
        - Artist: {artist}
        - Working Title: {title}
        - Requested Lane: {lane}
        - Song Type: {song_type or "unspecified"}
        - Emotional Target: {emotional_target or "unspecified"}
        - Posture: {posture or "unspecified"}

        ## Raw Idea

        {seed_note}

        ## Non-Negotiables

        - Keep the artist lane intact.
        - Keep the chorus simpler than the verses.
        - Avoid generic language and decorative clutter.

        ## Handoff Notes

        - Replace this section with any title, hook, or arrangement instincts worth protecting.
        """
    )


def build_stub(title: str, file_label: str, template_hint: str) -> str:
    return dedent(
        f"""\
        # {file_label}

        - Working Title: {title}
        - Status: pending
        - Template Reference: {template_hint}

        Replace this stub with the stage output.
        """
    )


def create_job(
    *,
    artist: str,
    title: str,
    job_date: str,
    lane: str = "unspecified",
    note: str = "",
    song_type: str = "",
    emotional_target: str = "",
    posture: str = "",
    root: Path | None = None,
    auto_run: str | None = None,
    producer_archetype: str | None = None,
    force: bool = False,
) -> tuple[Path, list]:
    artist_slug = slugify(artist)
    title_slug = slugify(title)
    root = root or JOB_INBOX_ROOT
    job_dir = root / f"{job_date}_{artist_slug}_{title_slug}"
    job_dir.mkdir(parents=True, exist_ok=True)

    files = {
        "request.md": build_request_content(job_date, artist_slug, title.strip(), lane.strip(), note, song_type, emotional_target, posture),
        "brief.md": build_stub(title, "Song Brief", "templates/song_brief_template.md"),
        "titles.md": build_stub(title, "Title Pass", "jobs/<job>/brief.md"),
        "chorus_lab.md": build_stub(title, "Chorus Lab", "rubrics/chorus_strength_check.md"),
        "chorus_gate.md": build_stub(title, "Chorus Gate", "jobs/<job>/chorus_lab.md"),
        "lyric_draft_v1.md": build_stub(title, "Lyric Draft V1", "jobs/<job>/chorus_gate.md"),
        "drift_check_v1.md": build_stub(title, "Drift Check V1", "jobs/<job>/lyric_draft_v1.md"),
        "producer_notes_v1.md": build_stub(title, "Producer Notes V1", "templates/producer_template.md"),
        "critique_v1.md": build_stub(title, "Critique V1", "templates/critique_template.md"),
        "continuity_check_v1.md": build_stub(title, "Continuity Check V1", "rubrics/artist_identity_check.md"),
        "final_prompt.md": build_stub(title, "Final Prompt", "templates/suno_prompt_template.md"),
        "final_package.md": build_stub(title, "Final Package", "scripts/compile_final_package.py"),
    }

    for name, content in files.items():
        path = job_dir / name
        if path.exists() and not force:
            continue
        write_text(path, content)

    actions = []
    if auto_run == "brief":
        actions = run_foundry_pass(job_dir, from_stage="brief", to_stage="brief", force=True, producer_archetype=producer_archetype)
    elif auto_run == "full":
        actions = run_foundry_pass(job_dir, from_stage="brief", to_stage="package", force=True, producer_archetype=producer_archetype)
    return job_dir, actions


def list_jobs() -> list[JobSummary]:
    jobs: list[JobSummary] = []
    for job_path in list_job_paths():
        stage_state = compute_stage_status(job_path)
        latest_files = _latest_stage_files(job_path)
        critique = _latest_critique_summary(job_path)
        continuity_status = _latest_continuity_status(job_path)
        title = _job_title(job_path)
        request_pairs = extract_bullet_pairs(read_text(job_path / "request.md"))
        updated_at = datetime.fromtimestamp(max(file.stat().st_mtime for file in job_path.iterdir() if file.is_file()))
        jobs.append(
            JobSummary(
                job_id=job_path.name,
                title=title,
                artist_id=request_pairs.get("artist", "unknown_artist"),
                path=relative_to_repo(job_path),
                updated_at=updated_at,
                stage_status=stage_state,
                latest_files=latest_files,
                critique=critique,
                continuity_status=continuity_status,
                candidate_label=candidate_label_for_score(critique.score if critique else None),
                missing_stages=[stage for stage, ok in stage_state.items() if not ok],
            )
        )
    return sorted(jobs, key=lambda job: job.updated_at, reverse=True)


def rank_jobs(artist_id: str | None = None) -> list[JobSummary]:
    jobs = [job for job in list_jobs() if artist_id is None or job.artist_id == artist_id]
    return sorted(
        jobs,
        key=lambda job: ((job.critique.score if job.critique and job.critique.score is not None else -1), job.updated_at.timestamp()),
        reverse=True,
    )


def get_job_detail(job_id: str) -> dict[str, object]:
    job_path = resolve_job_path(job_id)
    summary = next(job for job in list_jobs() if job.job_id == job_id)
    files = []
    for path in _ordered_files(job_path):
        files.append(
            {
                "name": path.name,
                "path": path,
                "content": read_text(path),
                "html": markdown_to_html(read_text(path)),
                "editable": True,
            }
        )
    return {
        "summary": summary,
        "path": job_path,
        "folder_uri": job_path.resolve().as_uri(),
        "files": files,
        "validation": validate_job(job_path, target_stage="package"),
        "bakeoff": bakeoff_summary(job_path),
        "activity_log": read_activity_log(job_path),
    }


def save_job_file(job_id: str, filename: str, content: str) -> Path:
    job_path = resolve_job_path(job_id)
    target = (job_path / filename).resolve()
    if target.parent != job_path.resolve():
        raise ValueError("Refusing to write outside the job directory.")
    return write_text(target, content)


def validate_job_action(job_id: str):
    return validate_job(resolve_job_path(job_id), target_stage="package")


def compile_job_action(job_id: str) -> Path:
    job_path = resolve_job_path(job_id)
    return compile_job_package(job_path, job_path / "final_package.md")


def salvage_job_action(job_id: str, artist_override: str | None = None) -> dict[str, list[str]]:
    return salvage_job_to_vault(resolve_job_path(job_id), artist_override=artist_override)


def run_pass_action(job_id: str, from_stage: str = "brief", to_stage: str = "package", producer_archetype: str | None = None) -> list:
    return run_foundry_pass(resolve_job_path(job_id), from_stage=from_stage, to_stage=to_stage, force=True, producer_archetype=producer_archetype)


def rerun_critique_action(job_id: str):
    return rerun_critique(resolve_job_path(job_id))


def rerun_continuity_action(job_id: str):
    return rerun_continuity(resolve_job_path(job_id))


def revise_job_action(job_id: str):
    return revise_lyric_from_critique(resolve_job_path(job_id))


def revision_cycle_action(job_id: str):
    return run_revision_cycle(resolve_job_path(job_id))


def suggest_producer_action(keywords: list[str], emotional_target: str) -> list[tuple[str, int]]:
    return suggest_producer_archetype(keywords, emotional_target)


def save_template_action(job_id: str, template_name: str) -> Path:
    job_path = resolve_job_path(job_id)
    return save_job_template(job_path, template_name)


def compare_jobs(left_id: str, right_id: str) -> dict[str, object]:
    left = get_job_detail(left_id)
    right = get_job_detail(right_id)
    return {
        "left": left,
        "right": right,
        "score_delta": (left["summary"].critique.score if left["summary"].critique else 0) - (right["summary"].critique.score if right["summary"].critique else 0),
    }


def _job_title(job_path: Path) -> str:
    lyric_files = [file for file in job_path.glob("lyric_draft_v*.md") if read_text(file).strip()]
    meaningful = [file for file in lyric_files if "Replace this stub" not in read_text(file)]
    if meaningful:
        latest = sorted(meaningful, key=lambda path: path.name)[-1]
        return first_heading(read_text(latest))
    pairs = extract_bullet_pairs(read_text(job_path / "request.md"))
    return pairs.get("working title", job_path.name)


def _latest_stage_files(job_path: Path) -> dict[str, str]:
    files = {}
    for path in job_path.glob("*.md"):
        stem = re.sub(r"_v\d+$", "", path.stem)
        if stem not in files or path.name > files[stem]:
            files[stem] = path.name
    return files


def _latest_critique_summary(job_path: Path) -> CritiqueSummary | None:
    critique_files = sorted(job_path.glob("critique_v*.md"))
    meaningful = [file for file in critique_files if "Replace this stub" not in read_text(file)]
    if not meaningful:
        return None
    latest = meaningful[-1]
    text = read_text(latest)
    match = re.search(r"Total Score:\s*(\d+)\s*/\s*35", text, re.IGNORECASE)
    decision = re.search(r"Decision:\s*(.+)", text, re.IGNORECASE)
    return CritiqueSummary(
        score=int(match.group(1)) if match else None,
        decision=decision.group(1).strip() if decision else None,
        strongest_lines=extract_lines_from_section(text, "Strongest 3 Lines"),
        weakest_lines=extract_lines_from_section(text, "Weakest 3 Lines"),
        source_file=latest.name,
    )


def _latest_continuity_status(job_path: Path) -> str | None:
    continuity_files = sorted(job_path.glob("continuity_check_v*.md"))
    meaningful = [file for file in continuity_files if "Replace this stub" not in read_text(file)]
    if not meaningful:
        return None
    text = read_text(meaningful[-1])
    match = re.search(r"Status:\s*(.+)", text, re.IGNORECASE)
    return match.group(1).strip() if match else None


def _ordered_files(job_path: Path) -> list[Path]:
    discovered = sorted(job_path.glob("*.md"), key=lambda path: path.name)
    order_map = {name: index for index, name in enumerate(STAGE_FILE_ORDER)}
    return sorted(discovered, key=lambda path: (order_map.get(path.name, 999), path.name))
