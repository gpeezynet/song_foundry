from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from foundry.services.bakeoff import run_song_bakeoff


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a 3-draft lyric bakeoff from a Song Foundry brief.")
    parser.add_argument("target", help="Job directory or brief.md path")
    parser.add_argument("--force", action="store_true", help="Overwrite existing bakeoff files")
    args = parser.parse_args()

    result = run_song_bakeoff(Path(args.target), force=args.force)
    print(f"Bakeoff job: {result['job_path']}")
    for candidate_id, path in result["candidate_paths"].items():
        print(f"candidate draft_{candidate_id}: {path.name}")
    for judge_name, path in result["judge_paths"].items():
        print(f"judge {judge_name}: {path.name}")
    print(f"winner: draft_{result['winner']}.md")
    print(f"winner file: {result['winner_path'].name}")
    for candidate_id in ("a", "b", "c"):
        print(f"total draft_{candidate_id}: {result['totals'][candidate_id]} / 135")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
