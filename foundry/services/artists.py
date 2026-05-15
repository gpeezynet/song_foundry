from __future__ import annotations

from pathlib import Path

from foundry.fileio import ARTISTS_ROOT, list_artist_paths, list_markdown_files, read_text, relative_to_repo
from foundry.models.artist_summary import ArtistSummary
from foundry.parser import excerpt, title_case_slug
from foundry.services.vault import ensure_vault_files, vault_entries


ARTIST_DOC_ORDER = [
    "artist_manifest.md",
    "banned_moves.md",
    "voice_guide.md",
    "sonic_lane.md",
    "reference_phrases.md",
    "hook_preferences.md",
    "continuity_rubric.md",
]


def list_artists(job_summaries: list | None = None) -> list[ArtistSummary]:
    summaries: list[ArtistSummary] = []
    job_summaries = job_summaries or []
    for artist_path in list_artist_paths():
        artist_id = artist_path.name
        ensure_vault_files(artist_id)
        manifest_text = read_text(artist_path / "artist_manifest.md")
        relevant_jobs = [job for job in job_summaries if job.artist_id == artist_id]
        scores = [job.critique.score for job in relevant_jobs if job.critique and job.critique.score is not None]
        vault_counts = _vault_counts(artist_id)
        summaries.append(
            ArtistSummary(
                artist_id=artist_id,
                display_name=title_case_slug(artist_id),
                manifest_excerpt=excerpt(manifest_text, 200),
                job_count=len(relevant_jobs),
                average_score=(sum(scores) / len(scores)) if scores else None,
                vault_counts=vault_counts,
                path=relative_to_repo(artist_path),
            )
        )
    return summaries


def get_artist_detail(artist_id: str, job_summaries: list | None = None) -> dict[str, object]:
    artist_path = ARTISTS_ROOT / artist_id
    if not artist_path.exists():
        raise FileNotFoundError(f"Unknown artist: {artist_id}")

    docs = []
    for filename in ARTIST_DOC_ORDER:
        path = artist_path / filename
        docs.append({"name": filename, "path": path, "content": read_text(path)})
    return {
        "artist_id": artist_id,
        "display_name": title_case_slug(artist_id),
        "docs": docs,
        "jobs": [job for job in (job_summaries or []) if job.artist_id == artist_id],
        "vault_entries": vault_entries(artist_id),
    }


def _vault_counts(artist_id: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for entry in vault_entries(artist_id):
        counts[entry["type"]] = counts.get(entry["type"], 0) + len(entry["items"])
    return counts
