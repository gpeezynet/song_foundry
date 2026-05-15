from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from foundry.fileio import is_meaningful, read_text, write_text
from foundry.parser import extract_bullet_pairs


GENERATION_REVIEW_REQUIRED_FIELDS = {
    "song title",
    "reviewed prompt source",
    "reviewed lyric source",
    "render source or description",
    "generation tool",
    "overall render status",
    "vocal lane fit",
    "vocal drift notes",
    "tempo groove fit",
    "tempo groove notes",
    "hook landing",
    "hook landing notes",
    "lyric clarity",
    "lyric clarity notes",
    "production drift",
    "production drift notes",
    "emotional target hit",
    "emotional target notes",
    "best render traits",
    "failed render traits",
    "prompt adjustment needed",
    "next prompt strategy",
}

GENERATION_TOOLS = {"suno", "udio", "other", "unknown"}
OVERALL_RENDER_STATUSES = {"keep", "revise_prompt", "reject"}
FIT_STATUSES = {"pass", "revise", "fail"}


@dataclass(frozen=True, slots=True)
class GenerationReview:
    path: Path
    version: int
    pairs: dict[str, str]

    @property
    def status(self) -> str:
        return self.pairs.get("overall render status", "").strip().lower()

    @property
    def generation_tool(self) -> str:
        return self.pairs.get("generation tool", "").strip().lower()

    @property
    def summary(self) -> str:
        best = self.pairs.get("best render traits", "").strip()
        failed = self.pairs.get("failed render traits", "").strip()
        strategy = self.pairs.get("next prompt strategy", "").strip()
        parts = []
        if best:
            parts.append(f"Best: {best}")
        if failed:
            parts.append(f"Failed: {failed}")
        if strategy:
            parts.append(f"Next: {strategy}")
        return " ".join(parts)


def version_number(path: Path | None) -> int:
    if not path:
        return 0
    if path.name.lower() == "final_prompt.md":
        return 1
    match = re.search(r"_v(\d+)\.md$", path.name, re.IGNORECASE)
    return int(match.group(1)) if match else 0


def latest_final_prompt_path(job_path: Path) -> Path | None:
    matches: list[tuple[int, Path]] = []
    base = job_path / "final_prompt.md"
    if base.exists():
        matches.append((1, base))
    pattern = re.compile(r"^final_prompt_v(\d+)\.md$", re.IGNORECASE)
    for path in job_path.glob("final_prompt_v*.md"):
        match = pattern.match(path.name)
        if match:
            matches.append((int(match.group(1)), path))
    if not matches:
        return None
    meaningful = [(version, path) for version, path in matches if is_meaningful(read_text(path))]
    selected = meaningful if meaningful else matches
    return max(selected, key=lambda item: item[0])[1]


def latest_generation_review_path(job_path: Path) -> Path | None:
    pattern = re.compile(r"^generation_review_v(\d+)\.md$", re.IGNORECASE)
    matches: list[tuple[int, Path]] = []
    for path in job_path.glob("generation_review_v*.md"):
        match = pattern.match(path.name)
        if match:
            matches.append((int(match.group(1)), path))
    if not matches:
        return None
    meaningful = [(version, path) for version, path in matches if is_meaningful(read_text(path))]
    selected = meaningful if meaningful else matches
    return max(selected, key=lambda item: item[0])[1]


def latest_generation_review(job_path: Path) -> GenerationReview | None:
    path = latest_generation_review_path(job_path)
    if not path:
        return None
    return GenerationReview(path=path, version=version_number(path), pairs=extract_bullet_pairs(read_text(path)))


def validate_generation_review_text(text: str) -> list[str]:
    failures: list[str] = []
    pairs = extract_bullet_pairs(text)
    for field in sorted(GENERATION_REVIEW_REQUIRED_FIELDS):
        if field not in pairs:
            failures.append(field)
        elif not pairs[field].strip():
            failures.append(f"{field} cannot be empty")

    tool = pairs.get("generation tool", "").lower()
    if tool and tool not in GENERATION_TOOLS:
        failures.append("generation_tool must be suno / udio / other / unknown")

    status = pairs.get("overall render status", "").lower()
    if status and status not in OVERALL_RENDER_STATUSES:
        failures.append("overall_render_status must be keep / revise_prompt / reject")

    for field in [
        "vocal lane fit",
        "tempo groove fit",
        "hook landing",
        "lyric clarity",
        "production drift",
        "emotional target hit",
    ]:
        value = pairs.get(field, "").lower()
        if value and value not in FIT_STATUSES:
            failures.append(f"{field.replace(' ', '_')} must be pass / revise / fail")
    return failures


def next_prompt_revision_path(job_path: Path, review: GenerationReview | None = None) -> Path:
    review = review or latest_generation_review(job_path)
    if review:
        return job_path / f"final_prompt_v{review.version + 1}.md"
    latest_prompt = latest_final_prompt_path(job_path)
    next_version = max(2, version_number(latest_prompt) + 1)
    return job_path / f"final_prompt_v{next_version}.md"


def write_prompt_revision_from_review(job_path: Path, force: bool = False) -> Path:
    review = latest_generation_review(job_path)
    if not review:
        raise FileNotFoundError("No generation_review_vN.md file found.")
    if review.status != "revise_prompt":
        raise RuntimeError(f"Latest generation review status is {review.status or 'missing'}, expected revise_prompt.")

    original_prompt_source = review.pairs.get("reviewed prompt source", "final_prompt.md").strip() or "final_prompt.md"
    original_prompt_path = job_path / original_prompt_source
    if not original_prompt_path.exists():
        original_prompt_path = latest_final_prompt_path(job_path) or job_path / "final_prompt.md"

    target = next_prompt_revision_path(job_path, review)
    if target.exists() and is_meaningful(read_text(target)) and not force:
        raise FileExistsError(f"{target.name} already exists. Use --force to overwrite.")

    original_prompt = read_text(original_prompt_path).strip()
    failed = review.pairs.get("failed render traits", "")
    strategy = review.pairs.get("next prompt strategy", "")
    adjustment = review.pairs.get("prompt adjustment needed", "")
    vocal = review.pairs.get("vocal drift notes", "")
    groove = review.pairs.get("tempo groove notes", "")
    hook = review.pairs.get("hook landing notes", "")
    production = review.pairs.get("production drift notes", "")
    emotional = review.pairs.get("emotional target notes", "")

    content = f"""# Final Prompt V{review.version + 1}

## Original Prompt Source

- Source: {original_prompt_path.name}
- Review Source: {review.path.name}

```markdown
{original_prompt}
```

## Generation Failure Summary

{failed or adjustment or "Summarize the render failure before re-running generation."}

## Corrected Short Prompt

{strategy or "Rewrite as a compact generation prompt that fixes the reviewed render failure."}

## Corrected Extended Prompt

Use the original song identity, lyric source, and emotional target, but correct the render behavior named in {review.path.name}. {adjustment}

## Stronger Negative Instructions

- No rap or spoken cadence unless the reviewed prompt explicitly calls for it.
- No over-repeated title chanting.
- No whispered intro, genre clutter, EDM/drop behavior, or decorative effects that weaken the hook.
- Do not let the beat rush the vocal or flatten the chorus reveal.

## Specific Mix / Vocal Fixes

- Vocal: {vocal or "Keep the lead vocal in the selected lane and clearly sung."}
- Tempo / groove: {groove or "Keep the groove moving without rushing the lead."}
- Hook: {hook or "Leave space before the title so the hook lands as a reveal."}
- Production: {production or "Remove off-lane effects and keep the arrangement accountable to the song."}
- Emotional target: {emotional or "Protect the original emotional target."}

## Do-Not-Change

- Keep the approved lyric source named in the review.
- Keep the title and hook center unless the review explicitly says they failed.
- Keep the selected artist lane and core emotional posture.
"""
    return write_text(target, content)
