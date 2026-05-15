from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from foundry.services.vault import salvage_job_to_vault


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract salvageable fragments from a job into artist vault files.")
    parser.add_argument("job_path", help="Path to a job directory")
    parser.add_argument("--artist", default="", help="Optional artist override")
    args = parser.parse_args()

    payload = salvage_job_to_vault(Path(args.job_path).resolve(), artist_override=args.artist or None)
    for vault_type, items in payload.items():
        print(f"{vault_type}: {len(items)}")
        for item in items:
            print(f" - {item}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
