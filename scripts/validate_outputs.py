from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from foundry.services.validation import STAGE_REQUIREMENTS, validate_job


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Song Foundry outputs by stage and required headings.")
    parser.add_argument("job_path", help="Path to a job directory")
    parser.add_argument("--target-stage", choices=tuple(STAGE_REQUIREMENTS.keys()), default="package")
    args = parser.parse_args()

    report = validate_job(Path(args.job_path).resolve(), target_stage=args.target_stage)
    print(f"Validating: {report.job_path}")
    print(f"Target stage: {report.target_stage}")
    for item in report.files:
        label = item.path.name if item.path else item.semantic_name
        status = "ok" if item.ok else "fail"
        print(f"[{status}] {label}: {item.message}")
    if report.latest_critique_score is not None:
        print(f"Critique score detected: {report.latest_critique_score}/35")
    print("Validation passed." if report.passed else "Validation failed.")
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
