from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from foundry.services.packaging import compile_job_package


def main() -> int:
    parser = argparse.ArgumentParser(description="Compile a Song Foundry final package from job artifacts.")
    parser.add_argument("job_path", help="Path to a job directory")
    parser.add_argument("--output", default="final_package.md", help="Output filename or absolute path")
    args = parser.parse_args()

    job_path = Path(args.job_path).resolve()
    output = Path(args.output)
    if not output.is_absolute():
        output = job_path / output
    path = compile_job_package(job_path, output)
    print(f"Wrote final package: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
