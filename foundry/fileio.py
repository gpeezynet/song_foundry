from __future__ import annotations

import re
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
ARTISTS_ROOT = REPO_ROOT / "artists"
JOBS_ROOT = REPO_ROOT / "jobs"
JOB_INBOX_ROOT = JOBS_ROOT / "inbox"
PRODUCERS_ROOT = REPO_ROOT / "producers"
TEMPLATES_ROOT = REPO_ROOT / "templates"
RUBRICS_ROOT = REPO_ROOT / "rubrics"
SKILLS_ROOT = REPO_ROOT / "skills"

PLACEHOLDER_MARKERS = {
    "status: pending",
    "replace this stub with the stage output",
    "template reference:",
}


def slugify(value: str) -> str:
    value = value.strip().lower()
    value = re.sub(r"[^a-z0-9]+", "_", value)
    return value.strip("_")


def ensure_directory(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def read_text(path: Path, default: str = "") -> str:
    if not path.exists():
        return default
    return path.read_text(encoding="utf-8")


def write_text(path: Path, content: str) -> Path:
    ensure_directory(path.parent)
    path.write_text(content.rstrip() + "\n", encoding="utf-8")
    return path


def append_text(path: Path, content: str) -> Path:
    ensure_directory(path.parent)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(content)
        if not content.endswith("\n"):
            handle.write("\n")
    return path


def is_placeholder(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in PLACEHOLDER_MARKERS)


def is_meaningful(text: str) -> bool:
    return len(text.strip()) >= 40 and not is_placeholder(text)


def relative_to_repo(path: Path) -> str:
    return path.resolve().relative_to(REPO_ROOT).as_posix()


def list_artist_paths() -> list[Path]:
    if not ARTISTS_ROOT.exists():
        return []
    return sorted(path for path in ARTISTS_ROOT.iterdir() if path.is_dir())


def list_job_paths() -> list[Path]:
    if not JOBS_ROOT.exists():
        return []
    return sorted(path for path in JOBS_ROOT.rglob("*") if path.is_dir() and (path / "request.md").exists())


def resolve_job_path(job_id: str) -> Path:
    for path in list_job_paths():
        if path.name == job_id:
            return path
    raise FileNotFoundError(f"Unknown job id: {job_id}")


def latest_version_file(job_path: Path, prefix: str) -> Path | None:
    pattern = re.compile(rf"^{re.escape(prefix)}_v(\d+)\.md$", re.IGNORECASE)
    matches: list[tuple[int, Path]] = []
    for path in job_path.glob(f"{prefix}_v*.md"):
        match = pattern.match(path.name)
        if match:
            matches.append((int(match.group(1)), path))
    if not matches:
        return None
    return max(matches, key=lambda item: item[0])[1]


def latest_meaningful_version_file(job_path: Path, prefix: str) -> Path | None:
    candidates = []
    for path in job_path.glob(f"{prefix}_v*.md"):
        text = read_text(path)
        match = re.search(r"_v(\d+)\.md$", path.name, re.IGNORECASE)
        version = int(match.group(1)) if match else 0
        candidates.append((version, is_meaningful(text), path))
    if not candidates:
        return None
    meaningful = [item for item in candidates if item[1]]
    selected = meaningful if meaningful else candidates
    return max(selected, key=lambda item: item[0])[2]


def next_version_path(job_path: Path, prefix: str) -> Path:
    latest = latest_version_file(job_path, prefix)
    next_version = 1
    if latest:
        match = re.search(r"_v(\d+)\.md$", latest.name, re.IGNORECASE)
        if match:
            next_version = int(match.group(1)) + 1
    return job_path / f"{prefix}_v{next_version}.md"


def list_markdown_files(path: Path) -> list[Path]:
    if not path.exists():
        return []
    return sorted(file for file in path.iterdir() if file.is_file() and file.suffix.lower() == ".md")


def vault_root(artist_id: str) -> Path:
    return ARTISTS_ROOT / artist_id / "vault"


JOB_TEMPLATES_ROOT = REPO_ROOT / "job_templates"


def save_job_template(job_path: Path, template_name: str) -> Path:
    """Save a job's request config as a reusable template."""
    import json
    request_text = read_text(job_path / "request.md")
    from foundry.parser import extract_bullet_pairs
    pairs = extract_bullet_pairs(request_text)

    # Extract raw idea section
    raw_idea = ""
    in_raw = False
    for line in request_text.splitlines():
        if line.strip().startswith("## Raw Idea"):
            in_raw = True
            continue
        if in_raw and line.strip().startswith("## "):
            break
        if in_raw:
            raw_idea += line + "\n"

    template = {
        "name": template_name,
        "artist": pairs.get("artist", ""),
        "title_seed": pairs.get("working title", ""),
        "song_type": pairs.get("song type", ""),
        "emotional_target": pairs.get("emotional target", ""),
        "posture": pairs.get("posture", ""),
        "sonic_lane": pairs.get("requested lane", ""),
        "request_text": raw_idea.strip(),
    }
    ensure_directory(JOB_TEMPLATES_ROOT)
    out_path = JOB_TEMPLATES_ROOT / f"{slugify(template_name)}.json"
    out_path.write_text(json.dumps(template, indent=2), encoding="utf-8")
    return out_path


def list_job_templates() -> list[dict]:
    """Return all saved job templates."""
    import json
    if not JOB_TEMPLATES_ROOT.exists():
        return []
    templates = []
    for path in sorted(JOB_TEMPLATES_ROOT.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            data["id"] = path.stem
            templates.append(data)
        except (json.JSONDecodeError, KeyError):
            continue
    return templates


def load_job_template(template_id: str) -> dict:
    """Load a single job template by ID."""
    import json
    path = JOB_TEMPLATES_ROOT / f"{template_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"Template not found: {template_id}")
    return json.loads(path.read_text(encoding="utf-8"))


def log_activity(job_path: Path, stage: str, action: str, detail: str = "") -> Path:
    """Append a timestamped entry to the job's activity log."""
    from datetime import datetime
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"- [{timestamp}] **{stage}** — {action}"
    if detail:
        line += f": {detail}"
    log_path = job_path / "activity_log.md"
    if not log_path.exists():
        write_text(log_path, "# Activity Log\n")
    return append_text(log_path, line)


def read_activity_log(job_path: Path) -> list[dict[str, str]]:
    """Parse the activity log into a list of entries."""
    import re as _re
    log_path = job_path / "activity_log.md"
    if not log_path.exists():
        return []
    entries = []
    pattern = _re.compile(r"^- \[(.+?)\] \*\*(.+?)\*\* — (.+)$")
    for line in read_text(log_path).splitlines():
        match = pattern.match(line.strip())
        if match:
            entries.append({
                "time": match.group(1),
                "stage": match.group(2),
                "action": match.group(3),
            })
    return list(reversed(entries))
