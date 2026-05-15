from __future__ import annotations

import re
from pathlib import Path

from foundry.fileio import ARTISTS_ROOT, append_text, ensure_directory, latest_meaningful_version_file, latest_version_file, read_text, vault_root, write_text
from foundry.parser import extract_lines_from_section, extract_list_items, find_section, non_heading_lines, split_sections


VAULT_FILES = {
    "titles": ("titles.md", "Title Vault"),
    "hooks": ("hooks.md", "Hook Vault"),
    "lines": ("lines.md", "Line Vault"),
    "images": ("images.md", "Image Vault"),
    "salvage_notes": ("salvage_notes.md", "Salvage Notes Vault"),
}

IMAGE_HINTS = {
    "road",
    "rain",
    "dust",
    "wire",
    "smoke",
    "wall",
    "walls",
    "door",
    "window",
    "glass",
    "mirror",
    "motel",
    "light",
    "river",
    "field",
    "gravel",
    "radio",
    "coffee",
    "frost",
}


def ensure_vault_files(artist_id: str) -> None:
    root = ensure_directory(vault_root(artist_id))
    for filename, heading in VAULT_FILES.values():
        path = root / filename
        if not path.exists():
            write_text(path, f"# {heading}")


def vault_entries(artist_id: str) -> list[dict[str, object]]:
    ensure_vault_files(artist_id)
    entries: list[dict[str, object]] = []
    for vault_type, (filename, heading) in VAULT_FILES.items():
        path = vault_root(artist_id) / filename
        sections = split_sections(read_text(path))
        for section in sections:
            if section.level != 2:
                continue
            items = extract_list_items(section.body)
            entries.append(
                {
                    "artist_id": artist_id,
                    "type": vault_type,
                    "heading": heading,
                    "source_job": section.title,
                    "items": items,
                    "path": path,
                }
            )
    return entries


def search_vault_entries(artist_id: str | None = None, vault_type: str | None = None, query: str | None = None) -> list[dict[str, object]]:
    artists = [artist_id] if artist_id else [path.name for path in ARTISTS_ROOT.iterdir() if path.is_dir()]
    results: list[dict[str, object]] = []
    needle = query.lower().strip() if query else ""
    for current_artist in artists:
        for entry in vault_entries(current_artist):
            if vault_type and entry["type"] != vault_type:
                continue
            if needle:
                haystack = " ".join(entry["items"]).lower()
                if needle not in haystack and needle not in entry["source_job"].lower():
                    continue
            results.append(entry)
    return results


def _strip_quotes(value: str) -> str:
    cleaned = value.strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in {'"', "'"}:
        return cleaned[1:-1].strip()
    return cleaned


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    output: list[str] = []
    for item in items:
        cleaned = _strip_quotes(item)
        if not cleaned:
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        seen.add(key)
        output.append(cleaned)
    return output


def _image_lines_from_lyric(lyric_text: str) -> list[str]:
    candidates: list[str] = []
    for line in non_heading_lines(lyric_text):
        lowered = line.lower()
        if lowered.startswith("[") or lowered.startswith("- "):
            continue
        if any(hint in lowered for hint in IMAGE_HINTS):
            candidates.append(line)
    return _dedupe(candidates)[:6]


def _upsert_vault_section(path: Path, job_id: str, items: list[str], heading: str) -> Path:
    ensure_directory(path.parent)
    body = read_text(path)
    if not body.strip():
        body = f"# {heading}\n"
    pattern = re.compile(rf"\n## {re.escape(job_id)}\n.*?(?=\n## |\Z)", re.DOTALL)
    body = re.sub(pattern, "\n", body)
    section = "\n".join([f"## {job_id}", *[f"- {item}" for item in items], ""])
    body = body.rstrip() + "\n\n" + section
    return write_text(path, body)


def salvage_job_to_vault(job_path: Path, artist_override: str | None = None) -> dict[str, list[str]]:
    request_text = read_text(job_path / "request.md")
    artist_id = artist_override or _extract_artist_id(request_text, job_path)
    ensure_vault_files(artist_id)

    titles = extract_list_items(find_section(read_text(job_path / "titles.md"), "10 Title Candidates").body) if (job_path / "titles.md").exists() and find_section(read_text(job_path / "titles.md"), "10 Title Candidates") else []
    chorus_text = read_text(job_path / "chorus_lab.md")
    hooks = []
    repeated = find_section(chorus_text, "Repeated Phrase Ideas")
    if repeated:
        hooks.extend(extract_list_items(repeated.body))
    selected = find_section(chorus_text, "Selected Center")
    if selected:
        hooks.extend(extract_list_items(selected.body))

    critique_path = latest_meaningful_version_file(job_path, "critique") or latest_version_file(job_path, "critique")
    strongest_lines: list[str] = []
    salvage_notes: list[str] = []
    if critique_path:
        critique_text = read_text(critique_path)
        strongest_lines = extract_lines_from_section(critique_text, "Strongest 3 Lines")
        salvage_notes = extract_list_items(find_section(critique_text, "Salvage Notes").body) if find_section(critique_text, "Salvage Notes") else []

    lyric_path = latest_meaningful_version_file(job_path, "lyric_draft") or latest_version_file(job_path, "lyric_draft")
    images = _image_lines_from_lyric(read_text(lyric_path)) if lyric_path else []

    payload = {
        "titles": _dedupe(titles)[:10],
        "hooks": _dedupe(hooks)[:10],
        "lines": _dedupe(strongest_lines)[:6],
        "images": _dedupe(images)[:6],
        "salvage_notes": _dedupe(salvage_notes)[:8],
    }

    for vault_type, items in payload.items():
        if not items:
            continue
        filename, heading = VAULT_FILES[vault_type]
        _upsert_vault_section(vault_root(artist_id) / filename, job_path.name, items, heading)
    return payload


def _extract_artist_id(request_text: str, job_path: Path) -> str:
    match = re.search(r"-\s+Artist:\s*(.+)", request_text, re.IGNORECASE)
    if match:
        return match.group(1).strip()
    name_parts = job_path.name.split("_")
    return "_".join(name_parts[1:3]) if len(name_parts) >= 3 else "unknown_artist"
