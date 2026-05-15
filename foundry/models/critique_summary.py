from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class CritiqueSummary:
    score: int | None = None
    decision: str | None = None
    strongest_lines: list[str] = field(default_factory=list)
    weakest_lines: list[str] = field(default_factory=list)
    source_file: str | None = None
