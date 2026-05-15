from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from foundry.services.jobs import rank_jobs


def main() -> int:
    parser = argparse.ArgumentParser(description="Rank Song Foundry jobs by latest critique score.")
    parser.add_argument("--artist", default="", help="Optional artist filter")
    args = parser.parse_args()

    jobs = rank_jobs(args.artist or None)
    current_artist = None
    for job in jobs:
        if job.artist_id != current_artist:
            current_artist = job.artist_id
            print(f"\n[{current_artist}]")
        score = job.critique.score if job.critique and job.critique.score is not None else "n/a"
        print(f"- {job.job_id}: {job.title} | score={score} | label={job.candidate_label} | continuity={job.continuity_status or 'pending'}")
    if not jobs:
        print("No jobs found.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
