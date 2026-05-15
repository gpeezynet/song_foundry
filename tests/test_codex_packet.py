from __future__ import annotations

from pathlib import Path

from foundry.services.codex_packet import build_codex_packet


def test_build_codex_packet_includes_required_sections(tmp_path: Path) -> None:
    job_path = _write_job(tmp_path)

    packet = build_codex_packet(job_path, task_goal="Revise the chorus gate.", stage="chorus_gate")

    assert "# Codex Task Packet:" in packet
    assert "## Job Identity" in packet
    assert "Working title: Neon Mercy" in packet
    assert "Artist: rob_flo" in packet
    assert "Latest lyric draft source: lyric_draft_v1.md" in packet
    assert "Latest critique source: critique_v1.md" in packet
    assert "Latest continuity source: continuity_check_v1.md" in packet
    assert "Latest producer notes source: producer_notes_v1.md" in packet
    assert "Latest final prompt source: final_prompt.md" in packet
    assert "## Exact Codex Task" in packet
    assert "Revise the chorus gate." in packet
    assert "## Files Allowed" in packet
    assert "## Files Not Allowed" in packet
    assert "## Acceptance Checks" in packet


def test_codex_packet_route_downloads_markdown(tmp_path: Path, monkeypatch) -> None:
    import foundry.services.codex_packet as codex_packet
    from app import app

    job_path = _write_job(tmp_path)
    monkeypatch.setattr(codex_packet, "resolve_job_path", lambda job_id: job_path)

    response = app.test_client().get("/jobs/example_job/codex-packet?task=Check%20the%20packet")

    assert response.status_code == 200
    assert response.headers["Content-Type"].startswith("text/markdown")
    assert response.headers["Content-Disposition"] == "attachment; filename=example_job_codex_packet.md"
    assert "## Current Stage Sources" in response.get_data(as_text=True)
    assert "Check the packet" in response.get_data(as_text=True)


def _write_job(tmp_path: Path) -> Path:
    job_path = tmp_path / "example_job"
    job_path.mkdir()
    (job_path / "request.md").write_text(
        """# Song Request

- Date: 2026-05-14
- Artist: rob_flo
- Working Title: Neon Mercy
- Requested Lane: late-night synth soul

## Raw Idea

A city confession with a clean hook.

## Non-Negotiables

- Keep the chorus simple.

## Handoff Notes

- Protect the title.
""",
        encoding="utf-8",
    )
    (job_path / "brief.md").write_text(
        """# Brief

## Song Intent

Make the listener feel like the apology finally arrived.

## Posture

Direct, contrite, unsentimental.

## Sonic Lane

Late-night synth soul.

## Hook Center

Neon Mercy.

## Constraints

- No decorative clutter.

## Handoff

Hold back until the chorus.
""",
        encoding="utf-8",
    )
    (job_path / "lyric_draft_v1.md").write_text("# Lyric Draft V1\n\n## Lyrics\n\n[Verse]\nEnough real words to be meaningful for packet tests.\n", encoding="utf-8")
    (job_path / "producer_notes_v1.md").write_text("# Producer Notes V1\n\n## Sonic Frame\n\nSparse drums, warm keys, and a vocal-forward mix.\n", encoding="utf-8")
    (job_path / "critique_v1.md").write_text(
        """# Critique V1

## Summary

Strong identity but the chorus needs compression.

- Total Score: 28/35
- Decision: keep alive

## Weakest 3 Lines

- A line that explains too much.

## Revision Priorities

- Compress the chorus.
""",
        encoding="utf-8",
    )
    (job_path / "continuity_check_v1.md").write_text(
        """# Continuity Check V1

- Status: pass

## Verdict

The draft stays in lane.

## Drift Warnings

- Do not brighten the vocal posture.
""",
        encoding="utf-8",
    )
    (job_path / "final_prompt.md").write_text("# Final Prompt\n\n## Short Prompt\n\nLate-night synth soul with a direct lead vocal.\n", encoding="utf-8")
    return job_path
