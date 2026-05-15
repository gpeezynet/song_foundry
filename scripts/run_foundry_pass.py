from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from foundry.services.orchestration import STAGE_ORDER, run_foundry_pass


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a Song Foundry pass across one or more stages.")
    parser.add_argument("job_path", help="Path to a job directory")
    parser.add_argument("--from-stage", choices=tuple(STAGE_ORDER), default="brief")
    parser.add_argument("--to-stage", choices=tuple(STAGE_ORDER), default="package")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--producer-archetype", default="", help="Optional producer archetype id")
    args = parser.parse_args()

    actions = run_foundry_pass(
        Path(args.job_path).resolve(),
        from_stage=args.from_stage,
        to_stage=args.to_stage,
        dry_run=args.dry_run,
        force=args.force,
        producer_archetype=args.producer_archetype or None,
    )
    for action in actions:
        path = action.path.name if action.path else "(none)"
        print(f"{action.stage}: {action.status}: {path}: {action.detail}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
