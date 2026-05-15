from __future__ import annotations

from pathlib import Path

from foundry.fileio import is_meaningful, read_text, relative_to_repo, resolve_job_path
from foundry.parser import excerpt, extract_bullet_pairs, extract_lines_from_section, extract_scalar, find_section
from foundry.services.validation import resolve_semantic_path, stage_status


CODEX_WORKFLOW = (
    "idea -> request.md -> brief.md -> titles.md -> chorus_lab.md -> "
    "chorus_gate.md -> lyric_draft_vN.md -> drift_check_vN.md -> "
    "producer_notes_vN.md -> critique_vN.md -> continuity_check_vN.md -> "
    "revision_brief_vN.md -> final_prompt.md -> final_package.md -> "
    "generation_review_vN.md -> final_prompt_vN+1.md"
)


def build_codex_packet(job_id_or_path, task_goal: str = "", stage: str = "") -> str:
    """Build a read-only markdown handoff packet for a narrow Codex task."""
    job_path = _resolve_job(job_id_or_path)
    request_text = read_text(job_path / "request.md")
    request_pairs = extract_bullet_pairs(request_text)
    title = request_pairs.get("working title", job_path.name)
    artist = request_pairs.get("artist", "unknown_artist")
    status = stage_status(job_path)

    lyric_source = _semantic_source(job_path, "lyric_draft")
    critique_source = _semantic_source(job_path, "critique")
    continuity_source = _semantic_source(job_path, "continuity_check")
    producer_source = _semantic_source(job_path, "producer_notes")
    final_prompt_source = _semantic_source(job_path, "final_prompt")

    task = task_goal.strip() or "Define the exact Codex task before editing. Keep the task narrow and stage-specific."
    stage_label = stage.strip() or _current_stage_label(status)

    lines = [
        f"# Codex Task Packet: {job_path.name}",
        "",
        "## Job Identity",
        f"- Job folder: {_display_path(job_path)}",
        f"- Working title: {title}",
        f"- Artist: {artist}",
        f"- Requested stage: {stage_label}",
        "",
        "## Current Stage Status",
        *_stage_status_lines(status),
        "",
        "## Current Stage Sources",
        f"- Latest lyric draft source: {_source_label(lyric_source)}",
        f"- Latest critique source: {_source_label(critique_source)}",
        f"- Latest continuity source: {_source_label(continuity_source)}",
        f"- Latest producer notes source: {_source_label(producer_source)}",
        f"- Latest final prompt source: {_source_label(final_prompt_source)}",
        "",
        "## Relevant Request",
        _fenced("markdown", request_text.strip() or "_No request.md content found._"),
        "",
        "## Brief Summary",
        _brief_summary(job_path),
        "",
        "## Current Critique Summary",
        _critique_summary(critique_source),
        "",
        "## Continuity Status",
        _continuity_summary(continuity_source),
        "",
        "## Exact Codex Task",
        task,
        "",
        "## Files Allowed",
        "- Read any file required to understand the assigned job and artist lane.",
        "- Edit only files needed for the exact task.",
        "- Prefer creating the next versioned job file when changing creative stage output.",
        f"- For this job, job-local edits should stay under `{_display_path(job_path)}`.",
        "",
        "## Files Not Allowed",
        "- Do not overwrite prior drafts, critiques, continuity checks, producer notes, final prompts, or packages.",
        "- Do not change lyric generation, critique scoring, validation, package compilation, or unrelated app behavior.",
        "- Do not modify artist identity files unless the task explicitly assigns that work.",
        "- Do not use arrangement or producer notes as hidden lyric rewrites.",
        "",
        "## Acceptance Checks",
        "- The change answers only the exact task above.",
        "- Existing versioned files remain preserved.",
        "- Any new creative output uses the correct stage filename and version.",
        "- The summary names files changed and any follow-up validation needed.",
        "- If code changed, run the relevant compile or test command before reporting back.",
        "",
        "## Reference Workflow",
        CODEX_WORKFLOW,
        "",
    ]
    return "\n".join(lines)


def _resolve_job(job_id_or_path) -> Path:
    if isinstance(job_id_or_path, Path):
        path = job_id_or_path
    else:
        candidate = Path(str(job_id_or_path))
        path = candidate if candidate.exists() else resolve_job_path(str(job_id_or_path))
    if not path.exists():
        raise FileNotFoundError(f"Unknown job folder: {job_id_or_path}")
    if not (path / "request.md").exists():
        raise FileNotFoundError(f"Job folder is missing request.md: {path}")
    return path.resolve()


def _semantic_source(job_path: Path, semantic_name: str) -> Path | None:
    path = resolve_semantic_path(job_path, semantic_name)
    if path and path.exists():
        return path
    return None


def _display_path(path: Path) -> str:
    try:
        return relative_to_repo(path)
    except ValueError:
        return str(path)


def _source_label(path: Path | None) -> str:
    if path is None:
        return "missing"
    marker = "meaningful" if is_meaningful(read_text(path)) else "placeholder or incomplete"
    return f"{path.name} ({marker})"


def _stage_status_lines(status: dict[str, bool]) -> list[str]:
    if not status:
        return ["- No stage status available."]
    return [f"- {stage}: {'complete' if passed else 'incomplete'}" for stage, passed in status.items()]


def _current_stage_label(status: dict[str, bool]) -> str:
    incomplete = [stage for stage, passed in status.items() if not passed]
    if incomplete:
        return f"next incomplete stage: {incomplete[0]}"
    return "package complete"


def _brief_summary(job_path: Path) -> str:
    brief_path = job_path / "brief.md"
    text = read_text(brief_path)
    if not text.strip():
        return "_No brief.md content found._"

    sections = []
    for title in ["Song Intent", "Posture", "Sonic Lane", "Hook Center", "Constraints", "Handoff"]:
        section = find_section(text, title)
        if section and section.body.strip():
            sections.append(f"- {title}: {excerpt(section.body, 220)}")
    if sections:
        return "\n".join(sections)
    return excerpt(text, 700) or "_No brief summary available._"


def _critique_summary(path: Path | None) -> str:
    if path is None:
        return "_No critique file found._"
    text = read_text(path)
    if not is_meaningful(text):
        return f"_{path.name} is present but still placeholder or incomplete._"

    pairs = extract_bullet_pairs(text)
    lines = [f"- Source: {path.name}"]
    total_score = pairs.get("total score") or extract_scalar(text, r"Total Score:\s*(\d+\s*/\s*35)")
    decision = pairs.get("decision") or extract_scalar(text, r"Decision:\s*(.+)")
    if total_score:
        lines.append(f"- Total score: {total_score}")
    if decision:
        lines.append(f"- Decision: {decision}")
    weakest = extract_lines_from_section(text, "Weakest 3 Lines")
    priorities = extract_lines_from_section(text, "Revision Priorities")
    if weakest:
        lines.append("- Weakest lines: " + "; ".join(weakest[:3]))
    if priorities:
        lines.append("- Revision priorities: " + "; ".join(priorities[:3]))
    if len(lines) == 1:
        lines.append(f"- Summary: {excerpt(text, 500)}")
    return "\n".join(lines)


def _continuity_summary(path: Path | None) -> str:
    if path is None:
        return "_No continuity check file found._"
    text = read_text(path)
    if not is_meaningful(text):
        return f"_{path.name} is present but still placeholder or incomplete._"

    pairs = extract_bullet_pairs(text)
    lines = [f"- Source: {path.name}"]
    status = pairs.get("status") or extract_scalar(text, r"Status:\s*(.+)")
    if status:
        lines.append(f"- Status: {status}")
    verdict = find_section(text, "Verdict")
    warnings = extract_lines_from_section(text, "Drift Warnings")
    if verdict and verdict.body.strip():
        lines.append(f"- Verdict: {excerpt(verdict.body, 280)}")
    if warnings:
        lines.append("- Drift warnings: " + "; ".join(warnings[:3]))
    if len(lines) == 1:
        lines.append(f"- Summary: {excerpt(text, 500)}")
    return "\n".join(lines)


def _fenced(language: str, content: str) -> str:
    safe_content = content.replace("```", "'''")
    return f"```{language}\n{safe_content}\n```"
