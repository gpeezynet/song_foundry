from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from foundry.fileio import REPO_ROOT
from foundry.services.jobs import create_job


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a Song Foundry job scaffold.")
    parser.add_argument("--artist", required=True, help="Artist slug, for example rob_flo")
    parser.add_argument("--title", required=True, help="Working title")
    parser.add_argument("--date", default=date.today().isoformat(), help="Job date in YYYY-MM-DD format")
    parser.add_argument("--lane", default="unspecified", help="Requested sonic lane")
    parser.add_argument("--note", default="", help="Optional raw idea seed for request.md")
    parser.add_argument("--song-type", default="", help="Optional song type")
    parser.add_argument("--emotional-target", default="", help="Optional emotional target")
    parser.add_argument("--posture", default="", help="Optional artist posture guidance")
    parser.add_argument("--root", default="jobs/inbox", help="Job root relative to repo or absolute path")
    parser.add_argument("--run", choices=("none", "brief", "full"), default="none", help="Optional pass to run after scaffolding")
    parser.add_argument("--producer-archetype", default="", help="Optional producer archetype id")
    parser.add_argument("--force", action="store_true", help="Overwrite existing scaffold files")
    args = parser.parse_args()

    root = Path(args.root)
    if not root.is_absolute():
        root = REPO_ROOT / root

    job_path, actions = create_job(
        artist=args.artist,
        title=args.title,
        job_date=args.date,
        lane=args.lane,
        note=args.note,
        song_type=args.song_type,
        emotional_target=args.emotional_target,
        posture=args.posture,
        root=root,
        auto_run=None if args.run == "none" else args.run,
        producer_archetype=args.producer_archetype or None,
        force=args.force,
    )

    print(f"Created job: {job_path}")
    for path in sorted(job_path.glob("*.md"), key=lambda item: item.name):
        print(f" - {path.name}")
    if actions:
        print("Actions:")
        for action in actions:
            print(f" - {action.stage}: {action.detail}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
