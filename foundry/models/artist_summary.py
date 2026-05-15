from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class ArtistSummary:
    artist_id: str
    display_name: str
    manifest_excerpt: str
    job_count: int = 0
    average_score: float | None = None
    vault_counts: dict[str, int] = field(default_factory=dict)
    path: str | None = None
