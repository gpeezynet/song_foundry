from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from foundry.models.critique_summary import CritiqueSummary


@dataclass(slots=True)
class JobSummary:
    job_id: str
    title: str
    artist_id: str
    path: str
    updated_at: datetime
    stage_status: dict[str, bool] = field(default_factory=dict)
    latest_files: dict[str, str] = field(default_factory=dict)
    critique: CritiqueSummary | None = None
    continuity_status: str | None = None
    candidate_label: str | None = None
    missing_stages: list[str] = field(default_factory=list)
