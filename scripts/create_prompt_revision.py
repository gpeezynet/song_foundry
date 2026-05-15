from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from foundry.services.generation_review import write_prompt_revision_from_review


def main() -> int:
    parser = argparse.ArgumentParser(description="Create final_prompt_vN+1.md from the latest generation_review_vN.md.")
    parser.add_argument("job_path", help="Path to a job directory")
    parser.add_argument("--force", action="store_true", help="Overwrite the target revision prompt if it already exists")
    args = parser.parse_args()

    path = write_prompt_revision_from_review(Path(args.job_path).resolve(), force=args.force)
    print(f"Wrote prompt revision: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
