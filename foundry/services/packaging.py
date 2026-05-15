from __future__ import annotations

from pathlib import Path

from foundry.fileio import latest_meaningful_version_file, latest_version_file, read_text, write_text
from foundry.parser import extract_scalar, first_heading
from foundry.services.generation_review import latest_final_prompt_path, latest_generation_review, version_number


def render_section(title: str, source_path: Path, body: str) -> str:
    return "\n".join(
        [
            f"## {title}",
            "",
            f"- Source: {source_path.name}",
            "",
            body.strip(),
            "",
        ]
    )


def compile_job_package(job_path: Path, output_path: Path | None = None) -> Path:
    brief_path = job_path / "brief.md"
    prompt_path = latest_final_prompt_path(job_path) or job_path / "final_prompt.md"
    chorus_gate_path = job_path / "chorus_gate.md"
    drift_path = latest_meaningful_version_file(job_path, "drift_check") or latest_version_file(job_path, "drift_check")
    revision_brief_path = latest_meaningful_version_file(job_path, "revision_brief") or latest_version_file(job_path, "revision_brief")
    lyric_path = latest_meaningful_version_file(job_path, "lyric_draft") or latest_version_file(job_path, "lyric_draft")
    producer_path = latest_meaningful_version_file(job_path, "producer_notes") or latest_version_file(job_path, "producer_notes")
    critique_path = latest_meaningful_version_file(job_path, "critique") or latest_version_file(job_path, "critique")
    continuity_path = latest_meaningful_version_file(job_path, "continuity_check") or latest_version_file(job_path, "continuity_check")

    if not lyric_path or not drift_path or not producer_path or not critique_path or not continuity_path:
        raise FileNotFoundError("Missing one or more versioned stage files required for packaging.")
    missing = [path.name for path in [brief_path, chorus_gate_path, prompt_path] if not path.exists()]
    if missing:
        raise FileNotFoundError(f"Missing required files: {', '.join(missing)}")

    lyric_text = read_text(lyric_path).strip()
    brief_text = read_text(brief_path)
    gate_text = read_text(chorus_gate_path)
    drift_text = read_text(drift_path)
    critique_text = read_text(critique_path).strip()
    continuity_text = read_text(continuity_path).strip()
    title = first_heading(lyric_text)

    selected_lane = extract_scalar(brief_text, r"-\s+Artist:\s*(.+)")
    gate_verdict = extract_scalar(gate_text, r"-\s+verdict:\s*(.+)")
    gate_hook = extract_scalar(gate_text, r"-\s+hook_center:\s*(.+)")
    drift_status = extract_scalar(drift_text, r"-\s+overall_drift_status:\s*(.+)")
    critique_score = extract_scalar(critique_text, r"Total Score:\s*(\d+\s*/\s*35)")
    critique_decision = extract_scalar(critique_text, r"Decision:\s*(.+)")
    continuity_status = extract_scalar(continuity_text, r"Status:\s*(.+)")
    generation_review = latest_generation_review(job_path)
    render_decision = generation_review.status if generation_review else "not_rendered"
    prompt_version = version_number(prompt_path)

    header_lines = [
        f"# Final Package: {title}",
        "",
        "## Snapshot",
        "",
        f"- Job Folder: {job_path.name}",
        f"- Selected Lane: {selected_lane or 'unknown'}",
        f"- Approved Lyric Source: {lyric_path.name}",
        f"- Producer Notes Source: {producer_path.name}",
        f"- Chorus Gate Source: {chorus_gate_path.name}",
        f"- Drift Check Source: {drift_path.name}",
        f"- Critique Source: {critique_path.name}",
        f"- Continuity Source: {continuity_path.name}",
        f"- Latest Final Prompt Source: {prompt_path.name}",
        f"- Prompt Version Used: {prompt_path.name}",
        f"- Render Decision: {render_decision}",
    ]
    if generation_review:
        header_lines.append(f"- Generation Review Source: {generation_review.path.name}")
        if generation_review.generation_tool:
            header_lines.append(f"- Generation Tool: {generation_review.generation_tool}")
        if generation_review.summary:
            header_lines.append(f"- Generation Review Summary: {generation_review.summary}")
    if critique_score:
        header_lines.append(f"- Critique Score: {critique_score}")
    if critique_decision:
        header_lines.append(f"- Critique Decision: {critique_decision}")
    if continuity_status:
        header_lines.append(f"- Continuity Status: {continuity_status}")
    if gate_verdict:
        header_lines.append(f"- Chorus Gate Verdict: {gate_verdict}")
    if gate_hook:
        header_lines.append(f"- Chorus Gate Hook Center: {gate_hook}")
    if drift_status:
        header_lines.append(f"- Drift Check Status: {drift_status}")
    if revision_brief_path:
        header_lines.append(f"- Revision Brief Source: {revision_brief_path.name}")
    if render_decision == "keep":
        header_lines.append("- Package Decision: render-approved")
    elif render_decision == "reject":
        header_lines.append("- Package Decision: render rejected")
    elif render_decision == "revise_prompt" and prompt_version > (generation_review.version if generation_review else 0):
        header_lines.append("- Package Decision: revised prompt ready for next render")
    elif render_decision == "revise_prompt":
        header_lines.append("- Package Decision: prompt revision required")
    else:
        header_lines.append("- Package Decision: approved for generation")
    header_lines.append("")

    sections = [
        render_section("Brief", brief_path, read_text(brief_path)),
        render_section("Chorus Gate", chorus_gate_path, read_text(chorus_gate_path)),
        render_section("Drift Check", drift_path, drift_text),
        render_section("Revision Brief", revision_brief_path, read_text(revision_brief_path)) if revision_brief_path else "",
        render_section("Approved Lyric", lyric_path, lyric_text),
        render_section("Producer Notes", producer_path, read_text(producer_path)),
        render_section("Critique", critique_path, critique_text),
        render_section("Continuity Check", continuity_path, continuity_text),
    ]
    if generation_review:
        sections.append(render_section("Generation Review", generation_review.path, read_text(generation_review.path)))
    sections.append(render_section("Final Prompt", prompt_path, read_text(prompt_path)))

    compiled = "\n".join(header_lines + sections).rstrip() + "\n"
    output_path = output_path or job_path / "final_package.md"
    return write_text(output_path, compiled)


def export_plain_text(job_path: Path) -> str:
    """Export lyrics + producer notes as plain text for DAW/Suno pasting."""
    import re
    lyric_path = latest_meaningful_version_file(job_path, "lyric_draft") or latest_version_file(job_path, "lyric_draft")
    producer_path = latest_meaningful_version_file(job_path, "producer_notes") or latest_version_file(job_path, "producer_notes")
    prompt_path = latest_final_prompt_path(job_path) or job_path / "final_prompt.md"

    parts = []
    if lyric_path:
        lyric_text = read_text(lyric_path)
        # Strip markdown headers and bullet metadata, keep section tags and lyrics
        lines = []
        for line in lyric_text.splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if stripped.startswith("- ") and ":" in stripped[:30]:
                continue
            lines.append(stripped)
        parts.append("\n".join(line for line in lines if line or (lines and lines[-1])).strip())

    if producer_path:
        producer_text = read_text(producer_path)
        parts.append("\n--- PRODUCER NOTES ---\n")
        lines = []
        for line in producer_text.splitlines():
            stripped = line.strip()
            if stripped.startswith("# "):
                continue
            lines.append(stripped)
        parts.append("\n".join(lines).strip())

    if prompt_path.exists():
        prompt_text = read_text(prompt_path)
        short_prompt = extract_scalar(prompt_text, r"## (?:Short Prompt|Corrected Short Prompt)\s*\n\s*(.+)")
        if short_prompt:
            parts.append(f"\n--- GENERATION PROMPT ---\n\n{short_prompt}")

    return "\n\n".join(parts)


def export_standalone_html(job_path: Path) -> str:
    """Export as self-contained HTML with inline dark theme styling."""
    from foundry.parser import markdown_to_html

    lyric_path = latest_meaningful_version_file(job_path, "lyric_draft") or latest_version_file(job_path, "lyric_draft")
    producer_path = latest_meaningful_version_file(job_path, "producer_notes") or latest_version_file(job_path, "producer_notes")
    prompt_path = latest_final_prompt_path(job_path) or job_path / "final_prompt.md"
    critique_path = latest_meaningful_version_file(job_path, "critique") or latest_version_file(job_path, "critique")

    sections_html = []
    if lyric_path:
        sections_html.append(f"<section><h2>Lyrics</h2>{markdown_to_html(read_text(lyric_path))}</section>")
    if producer_path:
        sections_html.append(f"<section><h2>Producer Notes</h2>{markdown_to_html(read_text(producer_path))}</section>")
    if critique_path:
        sections_html.append(f"<section><h2>Critique</h2>{markdown_to_html(read_text(critique_path))}</section>")
    if prompt_path.exists():
        sections_html.append(f"<section><h2>Final Prompt</h2>{markdown_to_html(read_text(prompt_path))}</section>")

    title = first_heading(read_text(lyric_path)) if lyric_path else job_path.name

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} — Song Foundry Export</title>
<style>
:root {{ --bg: #171412; --panel: #211d1a; --ink: #ece3d8; --muted: #b9aa98; --accent: #d2a66b; --line: #3b342e; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; padding: 2rem; background: var(--bg); color: var(--ink); font-family: Georgia, serif; line-height: 1.55; max-width: 800px; margin: 0 auto; }}
h1 {{ color: var(--accent); border-bottom: 1px solid var(--line); padding-bottom: 0.5rem; }}
h2 {{ color: var(--accent); margin-top: 2rem; }}
section {{ background: var(--panel); border: 1px solid var(--line); border-radius: 12px; padding: 1.5rem; margin: 1rem 0; }}
code {{ font-family: 'IBM Plex Mono', monospace; }}
.meta {{ color: var(--muted); font-family: 'IBM Plex Mono', monospace; font-size: 0.85rem; }}
</style>
</head>
<body>
<h1>{title}</h1>
<p class="meta">Exported from Song Foundry — {job_path.name}</p>
{"".join(sections_html)}
</body>
</html>"""
