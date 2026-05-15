from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from foundry.fileio import is_meaningful, latest_meaningful_version_file, latest_version_file, read_text
from foundry.parser import extract_bullet_pairs, extract_scalar, normalize_heading, section_map
from foundry.services.generation_review import (
    latest_final_prompt_path,
    latest_generation_review,
    latest_generation_review_path,
    validate_generation_review_text,
    version_number,
)


SEMANTIC_FILES = {
    "request": "request.md",
    "brief": "brief.md",
    "titles": "titles.md",
    "chorus_lab": "chorus_lab.md",
    "chorus_gate": "chorus_gate.md",
    "drift_check": "drift_check",
    "revision_brief": "revision_brief",
    "lyric_draft": "lyric_draft",
    "producer_notes": "producer_notes",
    "critique": "critique",
    "continuity_check": "continuity_check",
    "final_prompt": "final_prompt.md",
    "generation_review": "generation_review",
    "final_package": "final_package.md",
}

STAGE_REQUIREMENTS = {
    "brief": ["request", "brief"],
    "hooks": ["request", "brief", "titles", "chorus_lab"],
    "chorus_gate": ["request", "brief", "titles", "chorus_lab", "chorus_gate"],
    "draft": ["request", "brief", "titles", "chorus_lab", "chorus_gate", "lyric_draft", "drift_check"],
    "review": ["request", "brief", "titles", "chorus_lab", "chorus_gate", "lyric_draft", "drift_check", "producer_notes", "critique", "continuity_check"],
    "package": [
        "request",
        "brief",
        "titles",
        "chorus_lab",
        "chorus_gate",
        "lyric_draft",
        "drift_check",
        "producer_notes",
        "critique",
        "continuity_check",
        "final_prompt",
        "final_package",
    ],
}

FILE_HEADING_RULES = {
    "request.md": ["Raw Idea", "Non-Negotiables", "Handoff Notes"],
    "brief.md": ["Job Metadata", "Song Intent", "Posture", "Sonic Lane", "Hook Center", "Image Bank", "Constraints", "Handoff"],
    "titles.md": ["10 Title Candidates", "Front-Runner"],
    "chorus_lab.md": ["Repeated Phrase Ideas", "Chorus Concepts", "Selected Center"],
    "chorus_gate.md": ["Gate Fields", "Verdict", "Required Fix If Not Draft"],
    "drift_check": ["Drift Fields", "Lines Causing Drift", "Keep Lines", "Required Corrections"],
    "revision_brief": ["Revision Fields", "Line Level Surgery", "Revision Success Conditions"],
    "lyric_draft": ["Draft Notes", "Lyrics"],
    "producer_notes": ["Session Metadata", "Sonic Frame", "Instrument Lane", "Section Energy Map", "Vocal Direction", "Tension / Release", "Anti-Bloat Rules"],
    "critique": ["Summary", "Category Scores", "Strongest 3 Lines", "Weakest 3 Lines", "Failures To Address", "Revision Priorities", "Salvage Notes"],
    "continuity_check": ["Verdict", "Identity Questions", "Drift Warnings", "Lines Causing Drift", "Return-To-Lane Instructions"],
    "final_prompt.md": ["Short Prompt", "Extended Production Prompt", "Vocal Direction", "Negative Instructions", "Alt Mix Variants"],
    "final_prompt_revision": [
        "Original Prompt Source",
        "Generation Failure Summary",
        "Corrected Short Prompt",
        "Corrected Extended Prompt",
        "Stronger Negative Instructions",
        "Specific Mix / Vocal Fixes",
        "Do-Not-Change",
    ],
    "generation_review": ["Review Fields"],
    "final_package.md": ["Snapshot", "Brief", "Chorus Gate", "Drift Check", "Approved Lyric", "Producer Notes", "Critique", "Continuity Check", "Final Prompt"],
}

CHORUS_GATE_REQUIRED_FIELDS = {
    "working title",
    "hook center",
    "title inevitability score",
    "singability score",
    "first listen memory score",
    "repeat risk",
    "chorus simplicity",
    "lane fit",
    "verdict",
    "required fix if not draft",
}

DRIFT_CHECK_REQUIRED_FIELDS = {
    "song title",
    "selected lane",
    "draft source",
    "overall drift status",
    "rap cadence risk",
    "genre drift risk",
    "sleepy ballad risk",
    "vague wallpaper risk",
    "cliche risk",
    "prompt language risk",
    "title overuse risk",
    "internal rhyme density",
    "clipped phrase endings",
    "flex language detected",
    "production words inside lyrics",
}

REVISION_BRIEF_REQUIRED_FIELDS = {
    "source draft",
    "revision reason",
    "keep exactly",
    "cut exactly",
    "replace with direction",
    "hook protection",
    "lane protection",
    "line level surgery",
    "do not change",
    "revision success conditions",
}


@dataclass(slots=True)
class FileValidation:
    semantic_name: str
    path: Path | None
    exists: bool
    meaningful: bool
    missing_headings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.exists and self.meaningful and not self.missing_headings

    @property
    def message(self) -> str:
        if not self.exists:
            return "missing"
        if not self.meaningful:
            return "placeholder or too short"
        if self.missing_headings:
            return "missing headings: " + ", ".join(self.missing_headings)
        return "ok"


@dataclass(slots=True)
class ValidationReport:
    job_path: Path
    target_stage: str
    files: list[FileValidation]

    @property
    def passed(self) -> bool:
        return all(item.ok for item in self.files)

    @property
    def latest_critique_score(self) -> int | None:
        critique = resolve_semantic_path(self.job_path, "critique")
        if not critique:
            return None
        text = read_text(critique)
        score = extract_scalar(text, r"Total Score:\s*(\d+)\s*/\s*35")
        return int(score) if score is not None else None


def resolve_semantic_path(job_path: Path, semantic_name: str) -> Path | None:
    target = SEMANTIC_FILES[semantic_name]
    if semantic_name in {"lyric_draft", "drift_check", "revision_brief", "producer_notes", "critique", "continuity_check"}:
        return latest_meaningful_version_file(job_path, target) or latest_version_file(job_path, target)
    if semantic_name == "final_prompt":
        return latest_final_prompt_path(job_path) or (job_path / target)
    if semantic_name == "generation_review":
        return latest_generation_review_path(job_path)
    path = job_path / target
    return path if path.exists() else path


def rule_key_for_semantic(semantic_name: str) -> str:
    target = SEMANTIC_FILES[semantic_name]
    if semantic_name in {"lyric_draft", "drift_check", "revision_brief", "producer_notes", "critique", "continuity_check"}:
        return semantic_name
    if semantic_name == "generation_review":
        return semantic_name
    return target


def validate_semantic_file(job_path: Path, semantic_name: str) -> FileValidation:
    path = resolve_semantic_path(job_path, semantic_name)
    if path is None:
        return FileValidation(semantic_name=semantic_name, path=None, exists=False, meaningful=False)

    exists = path.exists()
    text = read_text(path)
    meaningful = exists and is_meaningful(text)
    missing_headings: list[str] = []
    if exists and meaningful:
        headings = section_map(text)
        rule_key = rule_key_for_semantic(semantic_name)
        if semantic_name == "final_prompt" and path.name.lower() != "final_prompt.md":
            rule_key = "final_prompt_revision"
        for heading in FILE_HEADING_RULES[rule_key]:
            if heading.lower() == "lyrics":
                if "[verse" not in text.lower() and "[chorus" not in text.lower():
                    missing_headings.append(heading)
                continue
            if heading.lower() == "10 title candidates":
                if "10 title candidates" not in text.lower():
                    missing_headings.append(heading)
                continue
            if normalize_heading(heading) not in headings:
                missing_headings.append(heading)
        if semantic_name == "chorus_gate":
            pairs = extract_bullet_pairs(text)
            for field in sorted(CHORUS_GATE_REQUIRED_FIELDS):
                if field not in pairs:
                    missing_headings.append(field)
        if semantic_name == "drift_check":
            pairs = extract_bullet_pairs(text)
            for field in sorted(DRIFT_CHECK_REQUIRED_FIELDS):
                if field not in pairs:
                    missing_headings.append(field)
            status = pairs.get("overall drift status", "").lower()
            if status not in {"pass", "revise", "fail"}:
                missing_headings.append("overall_drift_status must be pass / revise / fail")
        if semantic_name == "revision_brief":
            pairs = extract_bullet_pairs(text)
            for field in sorted(REVISION_BRIEF_REQUIRED_FIELDS):
                if field not in pairs:
                    missing_headings.append(field)
        if semantic_name == "generation_review":
            missing_headings.extend(validate_generation_review_text(text))
        if semantic_name == "final_prompt" and path.name.lower() != "final_prompt.md":
            missing_headings.extend(_final_prompt_revision_failures(job_path, path, text))
        if semantic_name == "final_package":
            missing_headings.extend(_package_integrity_failures(job_path, text))
    return FileValidation(
        semantic_name=semantic_name,
        path=path,
        exists=exists,
        meaningful=meaningful,
        missing_headings=missing_headings,
    )


def validate_job(job_path: Path, target_stage: str = "package") -> ValidationReport:
    required = STAGE_REQUIREMENTS[target_stage]
    files = [validate_semantic_file(job_path, name) for name in required]
    return ValidationReport(job_path=job_path, target_stage=target_stage, files=files)


def stage_status(job_path: Path) -> dict[str, bool]:
    return {stage: validate_job(job_path, target_stage=stage).passed for stage in STAGE_REQUIREMENTS}


def _version_number(path: Path | None) -> int:
    if not path:
        return 0
    match = __import__("re").search(r"_v(\d+)\.md$", path.name, __import__("re").IGNORECASE)
    return int(match.group(1)) if match else 0


def _prompt_version_number(path: Path | None) -> int:
    return version_number(path)


def _latest_continuity_status(job_path: Path) -> str:
    continuity = resolve_semantic_path(job_path, "continuity_check")
    if not continuity:
        return ""
    return (extract_scalar(read_text(continuity), r"Status:\s*(.+)") or "").strip().lower()


def _package_integrity_failures(job_path: Path, package_text: str) -> list[str]:
    failures: list[str] = []
    selected_lane = extract_scalar(package_text, r"-\s+Selected Lane:\s*(.+)")
    if not selected_lane or selected_lane.lower() == "unknown":
        failures.append("selected lane missing")
    if "Chorus Gate Verdict:" not in package_text:
        failures.append("chorus_gate summary missing")
    if "Drift Check Status:" not in package_text:
        failures.append("drift_check summary missing")
    if "Approved Lyric Source:" not in package_text:
        failures.append("approved lyric source missing")

    lyric = resolve_semantic_path(job_path, "lyric_draft")
    drift = resolve_semantic_path(job_path, "drift_check")
    critique = resolve_semantic_path(job_path, "critique")
    prompt = resolve_semantic_path(job_path, "final_prompt")
    review = latest_generation_review(job_path)
    render_decision = (extract_scalar(package_text, r"-\s+Render Decision:\s*(.+)") or "").strip().lower()
    latest_prompt_source = (extract_scalar(package_text, r"-\s+Latest Final Prompt Source:\s*(.+)") or "").strip()
    package_decision = (extract_scalar(package_text, r"-\s+Package Decision:\s*(.+)") or "").strip().lower()

    if prompt and latest_prompt_source and latest_prompt_source != prompt.name:
        failures.append(f"latest final prompt source should be {prompt.name}")

    if lyric and _version_number(lyric) >= 2:
        revision_brief = job_path / f"revision_brief_v{_version_number(lyric)}.md"
        if not is_meaningful(read_text(revision_brief)):
            failures.append(f"{lyric.name} exists without {revision_brief.name}")

    if drift:
        drift_text = read_text(drift)
        drift_pairs = extract_bullet_pairs(drift_text)
        drift_status = drift_pairs.get("overall drift status", "").lower()
        drift_source = drift_pairs.get("draft source", "")
        latest_is_later = lyric is not None and lyric.name != drift_source and _version_number(lyric) > _version_number(Path(drift_source))
        later_approved = latest_is_later and (ValidationReport(job_path, "package", []).latest_critique_score or 0) >= 28 and _latest_continuity_status(job_path) != "reject"
        if drift_status == "fail" and not later_approved:
            failures.append("failed drift_check is packaged without a later approved draft")
    else:
        failures.append("drift_check missing")

    if critique:
        score = extract_scalar(read_text(critique), r"Total Score:\s*(\d+)\s*/\s*35")
        if score is not None and int(score) < 22:
            failures.append("rejected critique score packaged")
    if _latest_continuity_status(job_path) == "reject":
        failures.append("rejected continuity verdict packaged")
    if review:
        if "Latest Final Prompt Source:" not in package_text:
            failures.append("latest final prompt source missing")
        if "Render Decision:" not in package_text:
            failures.append("render decision missing")
        if "Prompt Version Used:" not in package_text:
            failures.append("prompt version used missing")
        review_failures = validate_generation_review_text(read_text(review.path))
        if review_failures:
            failures.append("generation review invalid: " + ", ".join(review_failures))
        if "Generation Review Source:" not in package_text:
            failures.append("generation review source missing")
        if "Generation Review Summary:" not in package_text:
            failures.append("generation review summary missing")
        if "## Generation Review" not in package_text:
            failures.append("generation review section missing")
        if render_decision != review.status:
            failures.append(f"render decision should be {review.status}")
        if review.status == "reject" and package_decision == "render-approved":
            failures.append("rejected render marked render-approved")
        if review.status == "revise_prompt":
            required_prompt = job_path / f"final_prompt_v{review.version + 1}.md"
            if not is_meaningful(read_text(required_prompt)):
                failures.append(f"{review.path.name} requires {required_prompt.name}")
            elif not prompt or _prompt_version_number(prompt) < review.version + 1:
                failures.append(f"latest final prompt should be {required_prompt.name} or newer")
    elif render_decision and render_decision != "not_rendered":
        failures.append("render decision should be not_rendered without generation review")
    return failures


def _final_prompt_revision_failures(job_path: Path, prompt_path: Path, prompt_text: str) -> list[str]:
    failures: list[str] = []
    prompt_version = _prompt_version_number(prompt_path)
    review_path = job_path / f"generation_review_v{prompt_version - 1}.md"
    if prompt_version < 2:
        failures.append("revision prompt version must be v2 or later")
    if not review_path.exists():
        failures.append(f"{prompt_path.name} exists without {review_path.name}")
    if "## Original Prompt Source" in prompt_text and "```" not in prompt_text:
        failures.append("original prompt must be preserved in a fenced block")
    source = extract_scalar(prompt_text, r"-\s+Source:\s*(.+)")
    if not source:
        failures.append("original prompt source missing")
    elif source and not (job_path / source).exists():
        failures.append(f"original prompt source not found: {source}")
    return failures
