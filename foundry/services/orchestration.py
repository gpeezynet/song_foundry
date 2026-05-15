from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from textwrap import dedent

from foundry.fileio import (
    ARTISTS_ROOT,
    PRODUCERS_ROOT,
    is_meaningful,
    latest_meaningful_version_file,
    latest_version_file,
    log_activity,
    next_version_path,
    read_text,
    write_text,
)
from foundry.parser import (
    excerpt,
    extract_bullet_pairs,
    extract_list_items,
    extract_scalar,
    find_section,
    non_heading_lines,
    unique_preserve_order,
)
from foundry.services.packaging import compile_job_package
from foundry.services.validation import validate_semantic_file


STOPWORDS = {
    "the",
    "and",
    "that",
    "with",
    "from",
    "into",
    "there",
    "where",
    "what",
    "this",
    "your",
    "have",
    "keep",
    "song",
    "should",
    "feel",
    "write",
    "artist",
    "lane",
    "will",
    "been",
    "just",
    "like",
    "some",
    "more",
    "than",
    "used",
    "only",
    "still",
    "room",
}

CLICHE_MARKERS = {
    "move on",
    "ashes",
    "stronger now",
    "rise again",
    "found my way",
    "clean desire",
    "healed",
    "letting go",
}

ARTIST_ARCHETYPE_DEFAULTS = {
    "rob_flo": "motel_noir_restraint",
    "harland_reed": "haunted_country",
    "custom_alt_rnb_female": "late_night_confession",
}

STAGE_ORDER = ["brief", "hooks", "chorus_gate", "lyrics", "drift_check", "producer", "critique", "continuity", "revision_brief", "package"]
STAGE_INPUTS = {
    "brief": ["request"],
    "hooks": ["brief"],
    "chorus_gate": ["brief", "titles", "chorus_lab"],
    "lyrics": ["brief", "titles", "chorus_lab", "chorus_gate"],
    "drift_check": ["brief", "lyric_draft"],
    "producer": ["brief", "lyric_draft"],
    "critique": ["brief", "lyric_draft", "producer_notes"],
    "continuity": ["brief", "lyric_draft", "producer_notes"],
    "revision_brief": ["brief", "lyric_draft", "drift_check", "critique", "continuity_check"],
    "package": ["brief", "chorus_gate", "lyric_draft", "drift_check", "producer_notes", "critique", "continuity_check"],
}


@dataclass(slots=True)
class StageAction:
    stage: str
    status: str
    path: Path | None
    detail: str


def candidate_label_for_score(score: int | None) -> str:
    if score is None:
        return "unscored"
    if score >= 32:
        return "flagship"
    if score >= 28:
        return "filler"
    if score >= 22:
        return "salvage"
    return "dead"


def request_context(job_path: Path) -> dict[str, object]:
    request_text = read_text(job_path / "request.md")
    pairs = extract_bullet_pairs(request_text)
    raw_idea = find_section(request_text, "Raw Idea")
    non_negotiables = find_section(request_text, "Non-Negotiables")
    handoff = find_section(request_text, "Handoff Notes")
    title = pairs.get("working title", job_path.name.replace("_", " ").title())
    requested_lane = pairs.get("requested lane", "")
    song_type = pairs.get("song type", "foundry draft")
    emotional_target = pairs.get("emotional target", "")
    posture = pairs.get("posture", "")
    raw_idea_text = raw_idea.body.strip() if raw_idea else ""
    artist_id = _resolve_artist_id(pairs.get("artist", ""), requested_lane, raw_idea_text, job_path)
    keywords = _extract_keywords(" ".join([title, requested_lane, raw_idea_text]), limit=8)
    return {
        "title": title,
        "artist_id": artist_id,
        "requested_lane": requested_lane,
        "song_type": song_type,
        "emotional_target": emotional_target or _emotion_from_text(raw_idea_text),
        "posture": posture,
        "raw_idea": raw_idea_text,
        "non_negotiables": extract_list_items(non_negotiables.body) if non_negotiables else [],
        "handoff_notes": extract_list_items(handoff.body) if handoff else [],
        "keywords": keywords,
    }


def artist_context(artist_id: str) -> dict[str, object]:
    artist_root = ARTISTS_ROOT / artist_id
    return {
        "manifest": read_text(artist_root / "artist_manifest.md"),
        "banned_moves": extract_list_items(read_text(artist_root / "banned_moves.md")),
        "voice_guide": read_text(artist_root / "voice_guide.md"),
        "sonic_lane": read_text(artist_root / "sonic_lane.md"),
        "reference_phrases": extract_list_items(read_text(artist_root / "reference_phrases.md")),
        "hook_preferences": read_text(artist_root / "hook_preferences.md"),
        "continuity_rubric": read_text(artist_root / "continuity_rubric.md"),
    }


def producer_archetype_context(archetype_id: str | None) -> dict[str, object]:
    archetype_id = archetype_id or "raw_room"
    path = PRODUCERS_ROOT / f"{archetype_id}.md"
    text = read_text(path)
    return {
        "id": archetype_id,
        "path": path,
        "text": text,
        "sonic_behavior": _section_items_or_lines(text, "Sonic Behavior"),
        "restraint_rules": _section_items_or_lines(text, "Restraint Rules"),
        "release_behavior": _section_items_or_lines(text, "Release Behavior"),
        "production_bias": _section_items_or_lines(text, "Production Bias"),
    }


def _assert_stage_inputs(job_path: Path, stage: str) -> None:
    failures = []
    for semantic in STAGE_INPUTS[stage]:
        result = validate_semantic_file(job_path, semantic)
        if not result.ok:
            failures.append(f"{semantic}: {result.message}")
    if failures:
        raise RuntimeError(f"Cannot run stage '{stage}': " + "; ".join(failures))


def _artist_id_from_job_name(job_path: Path) -> str:
    parts = job_path.name.split("_")
    if len(parts) >= 4:
        return "_".join(parts[1:3])
    return "rob_flo"


def _resolve_artist_id(raw_artist: str, requested_lane: str, raw_idea: str, job_path: Path) -> str:
    artist_id = raw_artist.strip()
    if artist_id and artist_id.lower() not in {"none", "no_artist", "unassigned", "unspecified", "custom"}:
        return artist_id

    lane_text = f"{requested_lane} {raw_idea}".lower()
    if any(marker in lane_text for marker in ["alt-r&b", "alt r&b", "alt-rnb", "rnb", "female vocal", "bass-pop", "bass pop"]):
        return "custom_alt_rnb_female"

    inferred = _artist_id_from_job_name(job_path)
    if (ARTISTS_ROOT / inferred).exists():
        return inferred

    return "custom_alt_rnb_female" if (ARTISTS_ROOT / "custom_alt_rnb_female").exists() else "rob_flo"


def _extract_keywords(text: str, limit: int = 8) -> list[str]:
    words = re.findall(r"[a-zA-Z']+", text.lower())
    filtered = [word for word in words if len(word) > 3 and word not in STOPWORDS]
    return unique_preserve_order(filtered)[:limit]


def _emotion_from_text(text: str) -> str:
    if not text.strip():
        return "pressure, memory, and the cost of staying inside the scene"
    lowered = text.lower()
    if "mercy" in lowered or "faith" in lowered:
        return "spiritual abrasion, guilt, and unresolved desire"
    if "road" in lowered or "highway" in lowered:
        return "distance, withheld grief, and late-night clarity"
    return excerpt(text, 90)


def _target_version_path(job_path: Path, prefix: str, new_version: bool = False) -> Path:
    if new_version:
        return next_version_path(job_path, prefix)
    meaningful = latest_meaningful_version_file(job_path, prefix)
    if meaningful:
        return meaningful
    existing = latest_version_file(job_path, prefix)
    if existing:
        return existing
    return job_path / f"{prefix}_v1.md"


def _build_title_candidates(base_title: str, keywords: list[str]) -> list[str]:
    first = keywords[0].title() if keywords else "Night"
    second = keywords[1].title() if len(keywords) > 1 else "Weather"
    third = keywords[2].title() if len(keywords) > 2 else "Wire"
    patterns = [
        base_title,
        f"{first} After {second}",
        f"{first} In The {second}",
        f"{second} Keeps The Score",
        f"{third} Under The Light",
        f"The Last {first}",
        f"When The {second} Broke",
        f"{first} At Closing Time",
        f"{third} In My Hands",
        f"Before The {second}",
    ]
    return unique_preserve_order(patterns)[:10]


def _build_repeated_phrases(title: str, keywords: list[str]) -> list[str]:
    lowered = title.lower()
    extras = [
        lowered,
        f"{lowered} tonight",
        f"{keywords[0]} in the dark" if keywords else "night in the dark",
        f"{keywords[1]} on the line" if len(keywords) > 1 else "weather on the line",
        f"{keywords[2]} in my hands" if len(keywords) > 2 else "wire in my hands",
        f"nothing but {lowered}",
        f"back where {lowered}",
        f"still hearing {lowered}",
        f"{lowered} in the wires" if "wire" in " ".join(keywords) else f"{lowered} in the wind",
        f"just {lowered}",
    ]
    return unique_preserve_order(extras)[:10]


def _selected_title(job_path: Path, fallback: str) -> str:
    chorus_text = read_text(job_path / "chorus_lab.md")
    section = find_section(chorus_text, "Selected Center")
    if section:
        for item in extract_list_items(section.body):
            if item.lower().startswith("selected hook:"):
                return item.split(":", 1)[1].strip().rstrip(".")
    return fallback


def _section_items_or_lines(text: str, heading: str) -> list[str]:
    section = find_section(text, heading)
    if not section:
        return []
    items = extract_list_items(section.body)
    return items or [line.strip() for line in section.body.splitlines() if line.strip()]


def run_foundry_pass(
    job_path: Path,
    from_stage: str = "brief",
    to_stage: str = "package",
    dry_run: bool = False,
    force: bool = False,
    producer_archetype: str | None = None,
) -> list[StageAction]:
    if from_stage not in STAGE_ORDER or to_stage not in STAGE_ORDER:
        raise ValueError("Unknown stage range.")
    start_index = STAGE_ORDER.index(from_stage)
    end_index = STAGE_ORDER.index(to_stage)
    if start_index > end_index:
        raise ValueError("from_stage must come before to_stage.")

    actions: list[StageAction] = []
    for stage in STAGE_ORDER[start_index : end_index + 1]:
        _assert_stage_inputs(job_path, stage)
        if stage == "brief":
            actions.append(write_brief(job_path, force=force, dry_run=dry_run))
        elif stage == "hooks":
            actions.extend(write_hooks(job_path, force=force, dry_run=dry_run))
        elif stage == "chorus_gate":
            actions.append(write_chorus_gate(job_path, force=force, dry_run=dry_run))
        elif stage == "lyrics":
            actions.append(write_lyric_draft(job_path, force=force, dry_run=dry_run))
        elif stage == "drift_check":
            actions.append(write_drift_check(job_path, force=force, dry_run=dry_run))
        elif stage == "producer":
            actions.append(write_producer_notes(job_path, force=force, dry_run=dry_run, producer_archetype=producer_archetype))
        elif stage == "critique":
            actions.append(write_critique(job_path, force=force, dry_run=dry_run))
        elif stage == "continuity":
            actions.append(write_continuity_check(job_path, force=force, dry_run=dry_run))
        elif stage == "revision_brief":
            actions.append(write_revision_brief(job_path, force=force, dry_run=dry_run))
        elif stage == "package":
            actions.extend(write_final_prompt_and_package(job_path, force=force, dry_run=dry_run, producer_archetype=producer_archetype))
        # Log each stage action
        if not dry_run:
            for action in actions:
                if action.status not in ("skipped", "dry-run"):
                    log_activity(job_path, action.stage, action.status, action.detail)
        # Auto-escalation gate after each stage
        if not dry_run and _maybe_escalate(job_path, stage, actions):
            break  # halt the pass if escalation says so
    return actions


def rerun_critique(job_path: Path) -> StageAction:
    return write_critique(job_path, force=True, dry_run=False, new_version=True)


def rerun_continuity(job_path: Path) -> StageAction:
    return write_continuity_check(job_path, force=True, dry_run=False, new_version=True)


def write_brief(job_path: Path, force: bool = False, dry_run: bool = False) -> StageAction:
    output = job_path / "brief.md"
    if output.exists() and is_meaningful(read_text(output)) and not force:
        return StageAction("brief", "skipped", output, "brief already exists")
    ctx = request_context(job_path)
    artist = artist_context(ctx["artist_id"])
    keywords = ctx["keywords"] or ["night", "weather", "memory"]
    banned_moves = "; ".join(artist["banned_moves"][:4]) or "generic uplift, therapy-speak, and off-lane language"
    is_custom_lane = str(ctx["artist_id"]).startswith("custom_")
    narrative_person = "third person or close observation" if is_custom_lane else "first person"
    tempo_weight = "86-92 BPM, moving pocket under a slow-glide vocal" if ctx["artist_id"] == "custom_alt_rnb_female" else ('medium-slow, heavy pocket' if ctx["artist_id"] == 'rob_flo' else 'medium pace, restrained pocket')
    vocal_bias = "female lead, sung, long vowels, smooth endings, no rap cadence" if ctx["artist_id"] == "custom_alt_rnb_female" else ('close-mic, worn, and intimate' if ctx["artist_id"] == 'rob_flo' else 'steady, believable, and controlled')
    chorus_behavior = "simple, melodic, sensual, and inevitable; title lands as a reveal rather than a chant" if ctx["artist_id"] == "custom_alt_rnb_female" else ('muttered, inevitable, and heavier than the verses' if ctx["artist_id"] == 'rob_flo' else 'open, clean, and memorable without gloss')
    content = dedent(
        f"""\
        # Song Brief

        ## Job Metadata

        - Working Title: {ctx["title"]}
        - Artist: {ctx["artist_id"]}
        - Selected Custom Lane: {"yes" if is_custom_lane else "no"}
        - Date: {job_path.name.split('_')[0]}
        - Source Request: {excerpt(ctx["raw_idea"], 110)}

        ## Song Intent

        - Song Type: {ctx["song_type"]}
        - Emotional Target: {ctx["emotional_target"]}
        - Listener Destination: move the listener from pressure toward a cleaner recognition of what the song cannot fix
        - Core Wound / Pressure: {excerpt(ctx["raw_idea"], 120)}
        - Core Release / Relief: a sharper line of recognition without fake uplift

        ## Posture

        - Narrative Person: {narrative_person}
        - Artist Posture: {ctx["posture"] or "stay inside the scene and let the details carry the feeling"}
        - What The Singer Knows: the setting reveals what the singer still cannot say cleanly
        - What The Singer Refuses To Say: any version of easy closure or generic empowerment

        ## Sonic Lane

        - Primary Lane: {ctx["requested_lane"] or excerpt(artist["sonic_lane"], 80)}
        - Tempo / Weight: {tempo_weight}
        - Arrangement Bias: {excerpt(artist["sonic_lane"], 120)}
        - Vocal Delivery Bias: {vocal_bias}

        ## Hook Center

        - Chorus Behavior: {chorus_behavior}
        - Repeated Phrase Target: {ctx["title"].lower()}
        - Title Candidates To Protect: {ctx["title"]}
        - Title Candidates To Avoid: Rise Again, Broken Halo, Stronger Now

        ## Image Bank

        - Anchor Image 1: {keywords[0].title()} against the weather
        - Anchor Image 2: {keywords[1].title()} holding the memory
        - Anchor Image 3: {keywords[2].title()} as the room or road detail that won’t let go
        - Physical Detail: hands, glass, dust, gravel, or whatever the singer can still physically touch
        - Setting / Weather: let the environment carry emotional temperature

        ## Constraints

        - Banned Moves: {banned_moves}
        - Cliche Risks: generic recovery language, empty uplift, over-decorated imagery
        - Continuity Risks: drifting away from {ctx["artist_id"]} into a different artist lane
        - Must-Keep Language: {", ".join(keywords[:5])}

        ## Handoff

        - What The Hook Agent Must Solve: turn the title into an inevitable repeated phrase
        - What The Lyric Agent Must Protect: concrete detail, artist diction, and a chorus that lands cleaner than the verses
        - What The Producer Agent Must Not Overplay: arrangement tricks that overpower the lyric identity
        """
    )
    # Append contradiction warnings if any
    contradictions = detect_brief_contradictions(job_path)
    if contradictions:
        warning_lines = "\n".join(f"        - {w}" for w in contradictions)
        content += dedent(f"""\

        ## Contradiction Warnings

{warning_lines}
        """)
    if dry_run:
        return StageAction("brief", "dry-run", output, "would write brief.md")
    return StageAction("brief", "updated", write_text(output, content), "wrote brief.md")


def write_hooks(job_path: Path, force: bool = False, dry_run: bool = False) -> list[StageAction]:
    title_path = job_path / "titles.md"
    chorus_path = job_path / "chorus_lab.md"
    ctx = request_context(job_path)
    titles = _build_title_candidates(ctx["title"], ctx["keywords"])
    selected_title = titles[0]
    title_lines = ["# Title Pass", "", "## 10 Title Candidates", ""]
    title_notes = [
        "Lives. Strongest fit for the current brief.",
        "Lives. Useful alternate angle with lane integrity.",
        "Lives. Good reserve option if the front-runner stalls.",
        "Maybe. Has shape but not enough inevitability yet.",
        "Maybe. Strong image, weaker chorus mouth-feel.",
        "Maybe. Serviceable but narrower than the leaders.",
        "Dies. Too generic for the artist lane.",
        "Dies. More concept than song.",
        "Dies. Strong phrase, weak title slot.",
        "Dies. Sounds borrowed instead of earned.",
    ]
    for index, candidate in enumerate(titles, start=1):
        title_lines.append(f"{index}. {candidate}")
        title_lines.append(f"   {title_notes[index - 1]}")
    title_lines.extend(["", "## Front-Runner", "", f"- Recommended Title: {selected_title}", "- Why It Wins: strongest repeated-phrase potential and the cleanest fit to the brief"])

    repeated_phrases = _build_repeated_phrases(selected_title, ctx["keywords"])
    chorus_lines = ["# Chorus Lab", "", "## Repeated Phrase Ideas", ""]
    for index, phrase in enumerate(repeated_phrases, start=1):
        chorus_lines.append(f"{index}. {phrase}")
    chorus_lines.extend(
        [
            "",
            "## Chorus Concepts",
            "",
            "1. Land the title immediately, then let one concrete image widen the line.",
            "2. Use the chorus as the cleanest sentence in the song, not the densest one.",
            "3. Keep the repeated phrase in the mouth long enough to feel inevitable.",
            "4. Let the chorus answer the verse with release, not explanation.",
            "5. Leave one image unresolved so the chorus haunts the next verse.",
            "",
            "## Selected Center",
            "",
            f"- Selected Hook: {selected_title}",
            f"- Why: it carries the emotional center without over-explaining the scene.",
            f"- Secondary Support Phrases: {', '.join(repeated_phrases[1:4])}",
            "",
            "## Chorus Strength Warnings",
            "",
            "- Keep the chorus simpler than the verses.",
            "- Avoid generic uplift or summary language.",
            "- Let one image do the work instead of stacking details.",
        ]
    )

    actions: list[StageAction] = []
    if title_path.exists() and is_meaningful(read_text(title_path)) and not force:
        actions.append(StageAction("hooks", "skipped", title_path, "titles.md already exists"))
    elif dry_run:
        actions.append(StageAction("hooks", "dry-run", title_path, "would write titles.md"))
    else:
        actions.append(StageAction("hooks", "updated", write_text(title_path, "\n".join(title_lines)), "wrote titles.md"))

    if chorus_path.exists() and is_meaningful(read_text(chorus_path)) and not force:
        actions.append(StageAction("hooks", "skipped", chorus_path, "chorus_lab.md already exists"))
    elif dry_run:
        actions.append(StageAction("hooks", "dry-run", chorus_path, "would write chorus_lab.md"))
    else:
        actions.append(StageAction("hooks", "updated", write_text(chorus_path, "\n".join(chorus_lines)), "wrote chorus_lab.md"))
    return actions


def _chorus_gate_verdict(job_path: Path) -> str | None:
    gate_path = job_path / "chorus_gate.md"
    if not gate_path.exists():
        return None
    pairs = extract_bullet_pairs(read_text(gate_path))
    verdict = pairs.get("verdict", "").strip().lower()
    if verdict in {"draft", "relab", "kill"}:
        return verdict
    return None


def _score_gate_value(value: int) -> str:
    return f"{max(1, min(5, value))}/5"


def write_chorus_gate(job_path: Path, force: bool = False, dry_run: bool = False) -> StageAction:
    output = job_path / "chorus_gate.md"
    if output.exists() and is_meaningful(read_text(output)) and not force:
        return StageAction("chorus_gate", "skipped", output, "chorus_gate.md already exists")

    ctx = request_context(job_path)
    artist = artist_context(ctx["artist_id"])
    hook_center = _selected_title(job_path, fallback=ctx["title"])
    chorus_text = read_text(job_path / "chorus_lab.md")
    title_text = read_text(job_path / "titles.md")
    hook_words = hook_center.split()
    hook_hits = chorus_text.lower().count(hook_center.lower()) + title_text.lower().count(hook_center.lower())
    title_inevitability = 5 if hook_hits >= 3 and len(hook_words) <= 4 else 4 if hook_hits >= 2 else 3
    singability = 5 if len(hook_words) <= 3 else 4 if len(hook_words) <= 5 else 3
    first_listen_memory = 5 if len(hook_words) <= 3 and any(ch.lower() in hook_center.lower() for ch in "aeiou") else 4
    repeat_risk = "low" if hook_center.lower() == str(ctx["title"]).lower() and len(hook_words) <= 3 else "medium"
    chorus_simplicity = "pass" if "Keep the chorus simpler" in chorus_text or "simpler than the verses" in chorus_text else "needs pressure"
    lane_fit = "pass" if ctx["artist_id"] in {"rob_flo", "harland_reed", "custom_alt_rnb_female"} and artist["manifest"] else "needs review"

    if "Selected Center" not in chorus_text or "Replace this stub" in chorus_text:
        verdict = "relab"
        required_fix = "Regenerate chorus_lab.md with a selected center and usable support phrases."
    elif min(title_inevitability, singability, first_listen_memory) < 3 or lane_fit != "pass":
        verdict = "kill"
        required_fix = "Retire this hook center and restart the title/hook pass before drafting."
    elif min(title_inevitability, singability, first_listen_memory) < 4 or chorus_simplicity != "pass":
        verdict = "relab"
        required_fix = "Generate stronger hook alternatives and simplify the chorus behavior before drafting."
    else:
        verdict = "draft"
        required_fix = "none"

    content = dedent(
        f"""\
        # Chorus Gate

        ## Gate Fields

        - working_title: {ctx["title"]}
        - hook_center: {hook_center}
        - title_inevitability_score: {_score_gate_value(title_inevitability)}
        - singability_score: {_score_gate_value(singability)}
        - first_listen_memory_score: {_score_gate_value(first_listen_memory)}
        - repeat_risk: {repeat_risk}
        - chorus_simplicity: {chorus_simplicity}
        - lane_fit: {lane_fit}
        - verdict: {verdict}
        - required_fix_if_not_draft: {required_fix}

        ## Verdict

        - Status: {verdict}
        - Reason: {"Hook center is strong enough to support a full lyric draft." if verdict == "draft" else required_fix}

        ## Required Fix If Not Draft

        {required_fix}

        ## Hook Alternatives If Not Draft

        - {ctx["title"]}
        - {hook_center}
        - {ctx["keywords"][0].title() if ctx["keywords"] else "Night"} Before The Fever
        """
    )
    if dry_run:
        return StageAction("chorus_gate", "dry-run", output, "would write chorus_gate.md")
    return StageAction("chorus_gate", "updated", write_text(output, content), f"wrote chorus_gate.md with verdict {verdict}")


def write_lyric_draft(job_path: Path, force: bool = False, dry_run: bool = False, new_version: bool = False) -> StageAction:
    verdict = _chorus_gate_verdict(job_path)
    if verdict != "draft":
        raise RuntimeError(f"Cannot run stage 'lyrics': chorus_gate verdict is {verdict or 'missing'}, expected draft.")

    target = _target_version_path(job_path, "lyric_draft", new_version=new_version)
    target_version = _version_number_from_path(target)
    if target_version >= 2:
        revision_brief = job_path / f"revision_brief_v{target_version}.md"
        if not is_meaningful(read_text(revision_brief)):
            raise RuntimeError(f"Cannot write {target.name}: {revision_brief.name} is required first.")
    if target.exists() and is_meaningful(read_text(target)) and not force:
        return StageAction("lyrics", "skipped", target, f"{target.name} already exists")

    ctx = request_context(job_path)
    title = _selected_title(job_path, fallback=ctx["title"])
    repeated = _build_repeated_phrases(title, ctx["keywords"])
    if ctx["artist_id"] == "rob_flo":
        lyric = _rob_flo_lyric(title, repeated, ctx["keywords"])
    elif ctx["artist_id"] == "harland_reed":
        lyric = _harland_reed_lyric(title, repeated, ctx["keywords"])
    elif ctx["artist_id"] == "custom_alt_rnb_female":
        lyric = _custom_alt_rnb_female_lyric(title, repeated, ctx["keywords"])
    else:
        lyric = _generic_lyric(title, repeated, ctx["keywords"])
    if dry_run:
        return StageAction("lyrics", "dry-run", target, f"would write {target.name}")
    return StageAction("lyrics", "updated", write_text(target, lyric), f"wrote {target.name}")


def _version_number_from_path(path: Path | None) -> int:
    if not path:
        return 0
    match = re.search(r"_v(\d+)\.md$", path.name, re.IGNORECASE)
    return int(match.group(1)) if match else 0


def _risk_level(score: int) -> str:
    if score >= 3:
        return "high"
    if score >= 1:
        return "medium"
    return "low"


def _yes_no(value: bool) -> str:
    return "yes" if value else "no"


def _strip_template_indent(text: str) -> str:
    return "\n".join(line[8:] if line.startswith("        ") else line for line in text.splitlines())


def _latest_lyric_path(job_path: Path) -> Path | None:
    return latest_meaningful_version_file(job_path, "lyric_draft") or latest_version_file(job_path, "lyric_draft")


def _drift_status(job_path: Path) -> str | None:
    drift_path = latest_meaningful_version_file(job_path, "drift_check") or latest_version_file(job_path, "drift_check")
    if not drift_path:
        return None
    return extract_bullet_pairs(read_text(drift_path)).get("overall drift status", "").strip().lower() or None


def _scan_drift(lyric_text: str, ctx: dict[str, object]) -> dict[str, object]:
    lyric_lines = _lyric_lines(lyric_text)
    lowered = lyric_text.lower()
    title = str(ctx["title"]).lower()
    title_hits = lowered.count(title) if title else 0
    avg_words = sum(len(line.split()) for line in lyric_lines) / max(len(lyric_lines), 1)

    production_words = {
        "808", "ad-lib", "bassline", "beat", "bpm", "drop", "groove", "hats", "kick",
        "mix", "percussion", "snare", "sub", "synth", "topline",
    }
    flex_words = {"rich", "money", "cash", "bottle", "vip", "diamond", "drip", "flex", "boss", "expensive"}
    prompt_words = {"chorus", "hook", "verse", "prompt", "producer", "melody", "vocal"}
    sleepy_words = {"piano", "sleep", "still", "quiet", "slow", "empty"}
    vague_words = {"beautiful", "dangerous", "sensual", "magnetic", "desire", "feeling", "trouble"}
    strip_cliche = {"strip", "pole", "clapping", "make it rain", "rich man", "low lights burn"}

    def has_term(line: str, terms: set[str]) -> bool:
        lowered_line = line.lower()
        for term in terms:
            if " " in term or "-" in term:
                if term in lowered_line:
                    return True
            elif re.search(rf"\b{re.escape(term)}\b", lowered_line):
                return True
        return False

    production_hits = [line for line in lyric_lines if has_term(line, production_words)]
    flex_hits = [line for line in lyric_lines if has_term(line, flex_words)]
    prompt_hits = [line for line in lyric_lines if has_term(line, prompt_words)]
    vague_hits = [line for line in lyric_lines if has_term(line, vague_words) and _imagery_score(line) == 0]
    cliche_hits = [line for line in lyric_lines if has_term(line, CLICHE_MARKERS | strip_cliche)]

    dense_rhyme_lines = [
        line for line in lyric_lines
        if len(line.split()) >= 9 and (line.count(",") >= 2 or line.count("/") >= 1)
    ]
    internal_rhyme_score = len(dense_rhyme_lines)
    clipped_score = sum(
        1
        for line in lyric_lines
        if 3 <= len(line.split()) <= 4 and line.strip().lower() != title and re.search(r"[tdkgpb]$", line.strip().lower())
    ) // 5

    rap_score = 0
    if avg_words > 9:
        rap_score += 1
    if internal_rhyme_score >= 2:
        rap_score += 1
    if clipped_score >= 1:
        rap_score += 1
    if ctx["artist_id"] == "custom_alt_rnb_female" and any(word in lowered for word in ["trap", "808", "clap", "drip", "flex"]):
        rap_score += 1

    genre_score = 0
    if production_hits:
        genre_score += 1
    if flex_hits:
        genre_score += 1
    if any(marker in lowered for marker in strip_cliche):
        genre_score += 2

    sleepy_score = 1 if len([line for line in lyric_lines if any(word in line.lower() for word in sleepy_words)]) > 8 else 0
    wallpaper_score = 2 if len(vague_hits) >= 3 else 1 if vague_hits else 0
    cliche_score = 2 if len(cliche_hits) >= 2 else 1 if cliche_hits else 0
    prompt_score = 2 if len(prompt_hits) >= 2 else 1 if prompt_hits else 0
    title_score = 2 if title_hits > 5 else 1 if title_hits > 3 else 0

    high_risks = [
        _risk_level(rap_score),
        _risk_level(genre_score),
        _risk_level(wallpaper_score),
        _risk_level(cliche_score),
        _risk_level(prompt_score),
    ].count("high")
    medium_or_high = sum(1 for risk in [
        _risk_level(rap_score),
        _risk_level(genre_score),
        _risk_level(sleepy_score),
        _risk_level(wallpaper_score),
        _risk_level(cliche_score),
        _risk_level(prompt_score),
        _risk_level(title_score),
        _risk_level(internal_rhyme_score),
        _risk_level(clipped_score),
    ] if risk != "low")

    if high_risks >= 2 or (ctx["artist_id"] == "custom_alt_rnb_female" and (flex_hits or production_hits) and rap_score >= 2):
        status = "fail"
    elif high_risks or medium_or_high >= 3:
        status = "revise"
    else:
        status = "pass"

    drift_lines = unique_preserve_order((production_hits + flex_hits + prompt_hits + vague_hits + cliche_hits)[:6])
    if not drift_lines:
        drift_lines = ["No material drift lines detected."]
    keep_lines = sorted(lyric_lines, key=_imagery_score, reverse=True)[:3] or ["No clear keep lines detected."]
    corrections = []
    if _risk_level(rap_score) != "low":
        corrections.append("Reduce clipped or over-dense phrasing; restore sung line shape.")
    if production_hits:
        corrections.append("Remove production words from lyric lines.")
    if flex_hits:
        corrections.append("Replace flex language with atmosphere and physical consequence.")
    if vague_hits:
        corrections.append("Replace vague sensual claims with concrete room behavior.")
    if title_score:
        corrections.append("Reduce title repetition and keep the hook as a reveal.")
    if not corrections:
        corrections.append("No required corrections; protect current lane fit.")

    return {
        "status": status,
        "rap_cadence_risk": _risk_level(rap_score),
        "genre_drift_risk": _risk_level(genre_score),
        "sleepy_ballad_risk": _risk_level(sleepy_score),
        "vague_wallpaper_risk": _risk_level(wallpaper_score),
        "cliche_risk": _risk_level(cliche_score),
        "prompt_language_risk": _risk_level(prompt_score),
        "title_overuse_risk": _risk_level(title_score),
        "internal_rhyme_density": _risk_level(internal_rhyme_score),
        "clipped_phrase_endings": _risk_level(clipped_score),
        "flex_language_detected": _yes_no(bool(flex_hits)),
        "production_words_inside_lyrics": _yes_no(bool(production_hits)),
        "lines_causing_drift": drift_lines,
        "keep_lines": keep_lines,
        "required_corrections": corrections,
    }


def write_drift_check(job_path: Path, force: bool = False, dry_run: bool = False, new_version: bool = False) -> StageAction:
    target = _target_version_path(job_path, "drift_check", new_version=new_version)
    if target.exists() and is_meaningful(read_text(target)) and not force:
        return StageAction("drift_check", "skipped", target, f"{target.name} already exists")

    ctx = request_context(job_path)
    lyric_path = _latest_lyric_path(job_path)
    if not lyric_path:
        raise RuntimeError("Cannot run drift_check: missing lyric draft.")
    drift = _scan_drift(read_text(lyric_path), ctx)
    drift_lines = "\n".join(f"{index}. {line}" for index, line in enumerate(drift["lines_causing_drift"], start=1))
    keep_lines = "\n".join(f"{index}. {line}" for index, line in enumerate(drift["keep_lines"], start=1))
    corrections = "\n".join(f"- {line}" for line in drift["required_corrections"])
    content = dedent(
        f"""\
        # Drift Check {target.stem.split('_')[-1].upper()}

        ## Drift Fields

        - song_title: {ctx["title"]}
        - selected_lane: {ctx["artist_id"]}
        - draft_source: {lyric_path.name}
        - overall_drift_status: {drift["status"]}
        - rap_cadence_risk: {drift["rap_cadence_risk"]}
        - genre_drift_risk: {drift["genre_drift_risk"]}
        - sleepy_ballad_risk: {drift["sleepy_ballad_risk"]}
        - vague_wallpaper_risk: {drift["vague_wallpaper_risk"]}
        - cliche_risk: {drift["cliche_risk"]}
        - prompt_language_risk: {drift["prompt_language_risk"]}
        - title_overuse_risk: {drift["title_overuse_risk"]}
        - internal_rhyme_density: {drift["internal_rhyme_density"]}
        - clipped_phrase_endings: {drift["clipped_phrase_endings"]}
        - flex_language_detected: {drift["flex_language_detected"]}
        - production_words_inside_lyrics: {drift["production_words_inside_lyrics"]}

        ## Lines Causing Drift

        {drift_lines}

        ## Keep Lines

        {keep_lines}

        ## Required Corrections

        {corrections}
        """
    )
    content = _strip_template_indent(content)
    if dry_run:
        return StageAction("drift_check", "dry-run", target, f"would write {target.name}")
    return StageAction("drift_check", "updated", write_text(target, content), f"wrote {target.name} with status {drift['status']}")


def write_producer_notes(
    job_path: Path,
    force: bool = False,
    dry_run: bool = False,
    new_version: bool = False,
    producer_archetype: str | None = None,
) -> StageAction:
    target = _target_version_path(job_path, "producer_notes", new_version=new_version)
    if target.exists() and is_meaningful(read_text(target)) and not force:
        return StageAction("producer", "skipped", target, f"{target.name} already exists")

    ctx = request_context(job_path)
    artist = artist_context(ctx["artist_id"])
    if producer_archetype:
        archetype_id = producer_archetype
    else:
        # Smart suggestion based on brief keywords, falling back to artist default
        suggestions = suggest_producer_archetype(ctx["keywords"], str(ctx.get("emotional_target", "")))
        if suggestions and suggestions[0][1] > 0:
            archetype_id = suggestions[0][0]
        else:
            archetype_id = ARTIST_ARCHETYPE_DEFAULTS.get(ctx["artist_id"], "raw_room")
    archetype = producer_archetype_context(archetype_id)
    lyric_path = latest_meaningful_version_file(job_path, "lyric_draft") or latest_version_file(job_path, "lyric_draft")
    lyric_name = lyric_path.name if lyric_path else "lyric_draft_v1.md"
    content = dedent(
        f"""\
        # Producer Notes {target.stem.split('_')[-1].upper()}

        ## Session Metadata

        - Song: {ctx["title"]}
        - Artist: {ctx["artist_id"]}
        - Draft: {lyric_name}
        - Producer Notes Version: {target.stem.split('_')[-1]}
        - Producer Archetype: {archetype["id"]}

        ## Sonic Frame

        - Tempo Range: {('86-92 BPM' if ctx['artist_id'] == 'custom_alt_rnb_female' else '88-96 BPM' if ctx['artist_id'] == 'rob_flo' else '90-102 BPM')}
        - Groove Feel: {archetype['sonic_behavior'][0] if archetype['sonic_behavior'] else 'steady and song-serving'}
        - Key / Tuning Bias: follow the singer’s natural low-to-mid range
        - Mix Character: {excerpt(artist["sonic_lane"], 120)}

        ## Instrument Lane

        - Core Instruments: {archetype['sonic_behavior'][1] if len(archetype['sonic_behavior']) > 1 else 'guitar, bass, drums, and one focused color layer'}
        - Texture Layers: keep one atmosphere move accountable
        - Low-End Strategy: simple, supportive, and pressure-building
        - What To Keep Sparse: {archetype['restraint_rules'][0] if archetype['restraint_rules'] else 'harmony stacks and decorative layers'}

        ## Section Energy Map

        - Intro: establish the room or road before the first line lands
        - Verse: leave space for lyric detail and persona
        - Pre-Chorus: tighten pressure without stealing the chorus
        - Chorus: widen in the specific way this artist can carry believably
        - Bridge: strip the arrangement enough that the confession lands
        - Outro: leave residue rather than tidy closure

        ## Vocal Direction

        - Verse Behavior: believable, controlled, and intimate
        - Pre-Chorus Behavior: increase tension without overselling
        - Chorus Behavior: memorable, open enough to repeat, still human-sized
        - Ad-Lib Strategy: minimal and only where it deepens the identity

        ## Tension / Release

        - Where Tension Builds: transitions into the chorus and bridge
        - Where Release Lands: {archetype['release_behavior'][0] if archetype['release_behavior'] else 'when the chorus simplifies and finally lands'}
        - Where To Restrain: {archetype['restraint_rules'][1] if len(archetype['restraint_rules']) > 1 else 'the top end and any filler overdubs'}
        - Where To Explode: final chorus or last third only if the lyric earns it

        ## Anti-Bloat Rules

        - Do Not Overdo: {archetype['restraint_rules'][2] if len(archetype['restraint_rules']) > 2 else 'shine, stacking, and arrangement tricks'}
        - Avoid Genre Clutter: never let production archetype override lyric identity
        - Preserve Lyric Focus: the singer and the scene stay in front
        """
    )
    if dry_run:
        return StageAction("producer", "dry-run", target, f"would write {target.name}")
    return StageAction("producer", "updated", write_text(target, content), f"wrote {target.name}")


def _lyric_lines(lyric_text: str) -> list[str]:
    lines = []
    for line in non_heading_lines(lyric_text):
        if line.startswith("[") and line.endswith("]"):
            continue
        if line.startswith("- "):
            continue
        lines.append(line)
    return lines


def _imagery_score(line: str) -> int:
    lowered = line.lower()
    bonus_words = ["road", "rain", "wire", "dust", "glass", "light", "field", "gravel", "smoke", "window", "mirror", "radio", "river", "wall", "room", "rose", "curtain", "heat", "shadow", "skin"]
    return sum(1 for word in bonus_words if word in lowered) + min(len(line.split()) // 4, 3)


def _score_lyric(lyric_text: str, ctx: dict[str, object]) -> dict[str, object]:
    lines = _lyric_lines(lyric_text)
    title = str(ctx["title"]).lower()
    title_hits = lyric_text.lower().count(title)
    imagery_hits = sum(_imagery_score(line) > 0 for line in lines)
    cliches = [marker for marker in CLICHE_MARKERS if marker in lyric_text.lower()]

    identity = 5 if ctx["artist_id"] == "rob_flo" and any(word in lyric_text.lower() for word in ["dust", "wire", "smoke"]) else 4
    if ctx["artist_id"] == "harland_reed":
        identity = 5 if any(word in lyric_text.lower() for word in ["road", "radio", "gravel", "field"]) else 4
    if ctx["artist_id"] == "custom_alt_rnb_female":
        identity = 5 if any(word in lyric_text.lower() for word in ["room", "dark", "fever", "secret", "mirror"]) else 4
    hook_power = min(5, 3 + (1 if title_hits >= 3 else 0) + (1 if "[chorus]" in lyric_text.lower() else 0))
    emotional_transport = min(5, 3 + (1 if "[bridge]" in lyric_text.lower() else 0) + (1 if "[verse 2]" in lyric_text.lower() else 0))
    originality = max(1, min(5, 4 - len(cliches) + (1 if imagery_hits >= 6 else 0)))
    singability = 5 if any("[chorus]" in line.lower() for line in lyric_text.splitlines()) and sum(len(line.split()) for line in lines[:6]) / max(len(lines[:6]), 1) < 9 else 4
    imagery = min(5, 2 + min(imagery_hits, 3))
    pressure_release = min(5, 3 + (1 if "[pre-chorus]" in lyric_text.lower() else 0) + (1 if "[final chorus]" in lyric_text.lower() else 0))
    total = identity + hook_power + emotional_transport + originality + singability + imagery + pressure_release

    strongest = sorted(lines, key=_imagery_score, reverse=True)[:3]
    weakest = [line for line in lines if any(marker in line.lower() for marker in cliches)][:3]
    if len(weakest) < 3:
        shortest = sorted(lines, key=lambda line: len(line.split()))
        for line in shortest:
            if line not in weakest:
                weakest.append(line)
            if len(weakest) == 3:
                break

    decision = "vault candidate" if total >= 32 else "revise and keep" if total >= 28 else "salvage and rewrite" if total >= 22 else "reject and salvage"
    return {
        "categories": {
            "identity": identity,
            "hook_power": hook_power,
            "emotional_transport": emotional_transport,
            "originality": originality,
            "singability": singability,
            "imagery": imagery,
            "pressure_release": pressure_release,
        },
        "total": total,
        "decision": decision,
        "strongest": (strongest + lines[:3])[:3],
        "weakest": weakest[:3],
        "cliches": cliches,
        "posture_warning": "stay inside the scene and cut any line that sounds like a summary speech",
        "continuity_warning": f"protect {ctx['artist_id']} diction and do not let the bridge drift off-lane",
        "chorus_note": "the chorus should carry the cleanest language in the song",
        "priorities": [
            "tighten the weakest line-level cliches or generic turns",
            "make the bridge deepen the pressure instead of restating it",
            "protect the chorus mouth-feel and title inevitability",
        ],
        "salvage_keep": strongest[:2] + [str(ctx["title"])],
        "salvage_cut": weakest[:2] or ["generic phrases"],
        "salvage_mine": unique_preserve_order(lines[:4])[:3],
    }


def write_critique(job_path: Path, force: bool = False, dry_run: bool = False, new_version: bool = False) -> StageAction:
    target = _target_version_path(job_path, "critique", new_version=new_version)
    if target.exists() and is_meaningful(read_text(target)) and not force:
        return StageAction("critique", "skipped", target, f"{target.name} already exists")

    ctx = request_context(job_path)
    lyric_path = latest_meaningful_version_file(job_path, "lyric_draft") or latest_version_file(job_path, "lyric_draft")
    lyric_text = read_text(lyric_path)
    critique = _score_lyric(lyric_text, ctx)
    content = dedent(
        f"""\
        # Critique {target.stem.split('_')[-1].upper()}

        ## Summary

        - Song: {ctx["title"]}
        - Artist: {ctx["artist_id"]}
        - Draft: {lyric_path.name}
        - Total Score: {critique["total"]} / 35
        - Decision: {critique["decision"]}

        ## Category Scores

        - Identity: {critique["categories"]["identity"]}
        - Hook Power: {critique["categories"]["hook_power"]}
        - Emotional Transport: {critique["categories"]["emotional_transport"]}
        - Originality: {critique["categories"]["originality"]}
        - Singability: {critique["categories"]["singability"]}
        - Imagery: {critique["categories"]["imagery"]}
        - Pressure / Release: {critique["categories"]["pressure_release"]}

        ## Strongest 3 Lines

        1. {critique["strongest"][0]}
        2. {critique["strongest"][1]}
        3. {critique["strongest"][2]}

        ## Weakest 3 Lines

        1. {critique["weakest"][0]}
        2. {critique["weakest"][1]}
        3. {critique["weakest"][2]}

        ## Failures To Address

        - Cliche Warnings: {', '.join(critique["cliches"]) if critique["cliches"] else 'none worth stopping the song over'}
        - Wrong-Posture Warnings: {critique["posture_warning"]}
        - Continuity Drift Warnings: {critique["continuity_warning"]}
        - Chorus Notes: {critique["chorus_note"]}

        ## Revision Priorities

        1. {critique["priorities"][0]}
        2. {critique["priorities"][1]}
        3. {critique["priorities"][2]}

        ## Salvage Notes

        - Keep: {', '.join(critique["salvage_keep"])}
        - Cut: {', '.join(critique["salvage_cut"])}
        - Mine For Later: {', '.join(critique["salvage_mine"])}
        """
    )
    if dry_run:
        return StageAction("critique", "dry-run", target, f"would write {target.name}")
    return StageAction("critique", "updated", write_text(target, content), f"wrote {target.name}")


# ────────────────────────────────────────────────────────────────
# Revision feedback loop
# ────────────────────────────────────────────────────────────────

def revise_lyric_from_critique(job_path: Path) -> StageAction:
    """Read the latest critique, identify weak lines, and produce a revised lyric draft."""
    ctx = request_context(job_path)
    critique_path = latest_meaningful_version_file(job_path, "critique") or latest_version_file(job_path, "critique")
    critique_text = read_text(critique_path)
    lyric_path = latest_meaningful_version_file(job_path, "lyric_draft") or latest_version_file(job_path, "lyric_draft")
    lyric_text = read_text(lyric_path)

    # Parse weakest lines from critique
    weakest_section = find_section(critique_text, "Weakest 3 Lines")
    weakest_lines = []
    if weakest_section:
        for item in extract_list_items(weakest_section.body):
            cleaned = re.sub(r"^\d+\.\s*", "", item).strip()
            if cleaned:
                weakest_lines.append(cleaned)

    # Parse revision priorities
    priorities_section = find_section(critique_text, "Revision Priorities")
    priorities = extract_list_items(priorities_section.body) if priorities_section else []

    # Build replacement map: for each weak line, generate an image-grounded alternative
    artist = artist_context(ctx["artist_id"])
    keywords = ctx["keywords"] or ["night", "weather", "memory"]
    revised_text = lyric_text
    replacements_made = []

    for weak_line in weakest_lines[:3]:
        if weak_line.lower() == str(ctx["title"]).lower():
            continue
        replacement = _generate_replacement_line(weak_line, keywords, artist)
        if replacement and weak_line in revised_text:
            revised_text = revised_text.replace(weak_line, replacement, 1)
            replacements_made.append(f"{weak_line} → {replacement}")

    # Write new version
    target = next_version_path(job_path, "lyric_draft")
    target_version = _version_number_from_path(target)
    if target_version >= 2:
        revision_brief = job_path / f"revision_brief_v{target_version}.md"
        if not is_meaningful(read_text(revision_brief)):
            raise RuntimeError(f"Cannot write {target.name}: {revision_brief.name} is required first.")
    revision_notes = "\n".join(f"- {r}" for r in replacements_made) or "- No line-level replacements applied; manual review needed."
    priority_notes = "\n".join(f"- {p}" for p in priorities[:3]) or "- Tighten weakest imagery and protect chorus identity."

    # Insert revision notes after the Draft Notes section or at the top
    if "## Draft Notes" in revised_text:
        insert_point = revised_text.find("## Lyrics")
        if insert_point > 0:
            revision_block = dedent(f"""\
                ## Revision Notes

                Revised from {lyric_path.name} based on {critique_path.name}.

                ### Lines Replaced

                {revision_notes}

                ### Priorities Addressed

                {priority_notes}

                """)
            revised_text = revised_text[:insert_point] + revision_block + revised_text[insert_point:]
    else:
        revised_text = f"## Revision Notes\n\nRevised from {lyric_path.name}.\n\n{revision_notes}\n\n---\n\n" + revised_text

    write_text(target, revised_text)
    return StageAction("revision", "updated", target, f"wrote {target.name} with {len(replacements_made)} line replacement(s)")


def run_revision_cycle(job_path: Path, max_rounds: int = 2) -> list[StageAction]:
    """Loop critique → revise → re-critique until score >= 28 or max rounds exhausted."""
    actions: list[StageAction] = []
    for round_num in range(max_rounds):
        # Score the current draft
        ctx = request_context(job_path)
        lyric_path = latest_meaningful_version_file(job_path, "lyric_draft") or latest_version_file(job_path, "lyric_draft")
        lyric_text = read_text(lyric_path)
        score_data = _score_lyric(lyric_text, ctx)

        if score_data["total"] >= 28:
            actions.append(StageAction("revision", "complete", lyric_path, f"score {score_data['total']}/35 meets threshold after round {round_num}"))
            break

        # Write a fresh critique
        critique_action = write_critique(job_path, force=True, new_version=True)
        actions.append(critique_action)

        brief_action = write_revision_brief(job_path, force=True)
        actions.append(brief_action)

        # Revise from critique
        revision_action = revise_lyric_from_critique(job_path)
        actions.append(revision_action)

    return actions


def _generate_replacement_line(weak_line: str, keywords: list[str], artist: dict[str, object]) -> str | None:
    """Generate a concrete, image-grounded replacement for a weak line."""
    words = weak_line.split()
    if len(words) < 3:
        return None

    # Pick an image keyword that's not already in the weak line
    lowered = weak_line.lower()
    available = [kw for kw in keywords if kw.lower() not in lowered]
    image = available[0] if available else keywords[0] if keywords else "dust"

    # Simple pattern-based replacement that adds concrete imagery
    patterns = [
        f"The {image} kept its teeth where nothing else would stay",
        f"I felt the {image} press against the dark like proof",
        f"There was {image} in the frame and weather on the glass",
        f"The {image} settled in the place your voice had been",
    ]

    # Pick the pattern closest in syllable count to the original
    target_words = len(words)
    best = min(patterns, key=lambda p: abs(len(p.split()) - target_words))
    return best


# ────────────────────────────────────────────────────────────────
# Auto-escalation gates
# ────────────────────────────────────────────────────────────────

def _maybe_escalate(job_path: Path, stage: str, actions: list[StageAction]) -> bool:
    """Check whether a stage result requires escalation. Returns True if the pass should halt."""
    if stage == "critique":
        # Parse score from the latest critique
        critique_path = latest_meaningful_version_file(job_path, "critique") or latest_version_file(job_path, "critique")
        if not critique_path or not critique_path.exists():
            return False
        critique_text = read_text(critique_path)
        match = re.search(r"Total Score:\s*(\d+)", critique_text, re.IGNORECASE)
        if not match:
            return False
        score = int(match.group(1))

        if score < 22:
            actions.append(StageAction("escalation", "escalated", critique_path, f"score {score}/35 — auto-halting pipeline (salvage recommended)"))
            return True  # halt the pass

        if score < 28:
            actions.append(StageAction("escalation", "escalated", critique_path, f"score {score}/35 — triggering one revision cycle"))
            brief_action = write_revision_brief(job_path, force=True)
            revision_action = revise_lyric_from_critique(job_path)
            actions.extend([brief_action, revision_action])
            actions.append(write_drift_check(job_path, force=True, new_version=True))
            # Re-critique the revised draft
            actions.append(write_critique(job_path, force=True, new_version=True))
            return False

    if stage == "drift_check":
        status = _drift_status(job_path)
        drift_path = latest_meaningful_version_file(job_path, "drift_check") or latest_version_file(job_path, "drift_check")
        if status == "fail":
            actions.append(StageAction("drift_check", "escalated", drift_path, "drift_check status fail - halting before package"))
            return True

    if stage == "hooks":
        # Check if chorus_lab has a Selected Center
        chorus_path = job_path / "chorus_lab.md"
        if chorus_path.exists():
            chorus_text = read_text(chorus_path)
            if "Selected Center" not in chorus_text or "Replace this stub" in chorus_text:
                actions.append(StageAction("escalation", "escalated", chorus_path, "chorus_lab missing Selected Center — re-running hooks"))
                hook_actions = write_hooks(job_path, force=True)
                actions.extend(hook_actions)

    if stage == "chorus_gate":
        verdict = _chorus_gate_verdict(job_path)
        gate_path = job_path / "chorus_gate.md"
        if verdict == "relab":
            actions.append(StageAction("chorus_gate", "escalated", gate_path, "chorus gate verdict relab — hook alternatives generated; halting before lyrics"))
            return True
        if verdict == "kill":
            _write_chorus_gate_stop_package(job_path, "kill")
            actions.append(StageAction("chorus_gate", "escalated", gate_path, "chorus gate verdict kill — packaged stop reason; halting before lyrics"))
            return True

    return False


def _write_chorus_gate_stop_package(job_path: Path, verdict: str) -> Path:
    ctx = request_context(job_path)
    gate_path = job_path / "chorus_gate.md"
    gate_text = read_text(gate_path)
    content = dedent(
        f"""\
        # Final Package: {ctx["title"]}

        ## Snapshot

        - Job Folder: {job_path.name}
        - Selected Lane: {ctx["artist_id"]}
        - Chorus Gate Source: chorus_gate.md
        - Chorus Gate Verdict: {verdict}
        - Package Status: stopped before lyric draft

        ## Brief

        - Source: brief.md

        {read_text(job_path / "brief.md").strip()}

        ## Chorus Gate

        - Source: chorus_gate.md

        {gate_text.strip()}

        ## Stop Reason

        Full drafting did not proceed because the chorus gate verdict was `{verdict}`.
        """
    )
    return write_text(job_path / "final_package.md", content)


# ────────────────────────────────────────────────────────────────
# Brief contradiction detection
# ────────────────────────────────────────────────────────────────

def detect_brief_contradictions(job_path: Path) -> list[str]:
    """Check for contradictions between the request and artist identity."""
    ctx = request_context(job_path)
    artist = artist_context(ctx["artist_id"])
    warnings = []

    emotional_target = str(ctx.get("emotional_target", "")).lower()
    posture = str(ctx.get("posture", "")).lower()

    # Check emotional target against banned moves
    for move in artist["banned_moves"]:
        move_lower = move.strip().lower()
        if move_lower and move_lower in emotional_target:
            warnings.append(f"Emotional target contains banned move: '{move}'")

    # Check for uplift/empowerment conflicts with dark artists
    uplift_words = {"uplifting", "empowerment", "empowering", "triumphant", "victorious", "celebration", "joyful", "hopeful"}
    dark_indicators = {"worn", "bruise", "grief", "haunted", "pressure", "noir", "dark", "shame"}
    manifest_lower = artist["manifest"].lower()

    target_has_uplift = any(word in emotional_target for word in uplift_words)
    artist_is_dark = any(word in manifest_lower for word in dark_indicators)
    if target_has_uplift and artist_is_dark:
        warnings.append(f"Request asks for uplift/empowerment but {ctx['artist_id']} is a dark/worn artist — this tension may need intentional handling")

    # Check posture vs voice guide
    voice_lower = artist["voice_guide"].lower()
    if "third person" in posture and "third person should be rare" in voice_lower:
        warnings.append(f"Request uses third person but {ctx['artist_id']} voice guide says third person should be rare")

    if "summary" in posture and ("inside the scene" in voice_lower or "no summary" in voice_lower):
        warnings.append(f"Request posture includes summary but {ctx['artist_id']} voice guide prefers staying inside the scene")

    return warnings


# ────────────────────────────────────────────────────────────────
# Smart producer archetype suggestion
# ────────────────────────────────────────────────────────────────

def suggest_producer_archetype(keywords: list[str], emotional_target: str) -> list[tuple[str, int]]:
    """Score all producer archetypes against the brief context. Returns sorted (id, score) pairs."""
    search_terms = set(kw.lower() for kw in keywords)
    for word in emotional_target.lower().split():
        if len(word) > 3:
            search_terms.add(word)

    scores = []
    for path in sorted(PRODUCERS_ROOT.glob("*.md")):
        archetype_id = path.stem
        text_lower = read_text(path).lower()
        score = sum(1 for term in search_terms if term in text_lower)
        scores.append((archetype_id, score))

    return sorted(scores, key=lambda pair: pair[1], reverse=True)


def _continuity_report(lyric_text: str, producer_text: str, artist: dict[str, object], ctx: dict[str, object]) -> dict[str, object]:
    banned_hits = [move for move in artist["banned_moves"] if move and move.lower() in lyric_text.lower()]
    reference_hits = [phrase for phrase in artist["reference_phrases"] if any(word in lyric_text.lower() for word in phrase.lower().split()[:2])]
    drift_lines = [line for line in _lyric_lines(lyric_text) if any(marker in line.lower() for marker in CLICHE_MARKERS)][:3]
    status = "pass"
    if banned_hits or drift_lines:
        status = "revise" if len(banned_hits) < 2 else "reject"
    sonic_warning = "producer notes remain on-lane" if ctx["artist_id"] in producer_text else "double-check that the producer archetype did not blur the artist lane"
    return {
        "status": status,
        "overall_fit": "the lyric mostly stays in the assigned lane and reads like the same artist" if status == "pass" else "the draft has real lane value but still shows phrases that pull it off-identity",
        "identity_answer": "Yes." if status == "pass" else "Mostly yes, but it needs line-level repairs.",
        "catalog_answer": "Yes." if status == "pass" else "Not yet without revision.",
        "language_answer": "No material drift." if status == "pass" else "Yes, a few phrases feel generic or borrowed.",
        "posture_answer": "No." if status == "pass" else "Yes, some lines summarize instead of embodying.",
        "diction_warning": ", ".join(banned_hits[:3]) if banned_hits else "none worth flagging hard",
        "posture_warning": "keep the singer inside the scene" if drift_lines else "none worth flagging hard",
        "sonic_warning": sonic_warning,
        "drift_lines": drift_lines[:3] or ["No reject-level drift lines remain."],
        "instructions": [
            f"protect the {ctx['artist_id']} diction and rhythm",
            "replace generic summary language with one concrete detail",
            "let the chorus stay cleaner than the verses without sounding borrowed",
        ],
    }


def write_continuity_check(job_path: Path, force: bool = False, dry_run: bool = False, new_version: bool = False) -> StageAction:
    target = _target_version_path(job_path, "continuity_check", new_version=new_version)
    if target.exists() and is_meaningful(read_text(target)) and not force:
        return StageAction("continuity", "skipped", target, f"{target.name} already exists")

    ctx = request_context(job_path)
    artist = artist_context(ctx["artist_id"])
    lyric_path = latest_meaningful_version_file(job_path, "lyric_draft") or latest_version_file(job_path, "lyric_draft")
    lyric_text = read_text(lyric_path)
    producer_path = latest_meaningful_version_file(job_path, "producer_notes") or latest_version_file(job_path, "producer_notes")
    continuity = _continuity_report(lyric_text, read_text(producer_path), artist, ctx)
    lines_block = "\n".join(f"{index}. {line}" for index, line in enumerate(continuity["drift_lines"], start=1))
    content = dedent(
        f"""\
        # Continuity Check {target.stem.split('_')[-1].upper()}

        ## Verdict

        - Status: {continuity["status"]}
        - Overall Fit: {continuity["overall_fit"]}

        ## Identity Questions

        - Does this sound like {ctx["artist_id"]}? {continuity["identity_answer"]}
        - Would it sit beside the rest of the persona? {continuity["catalog_answer"]}
        - Did the wording drift into another artist's language? {continuity["language_answer"]}
        - Did emotional posture shift without intention? {continuity["posture_answer"]}

        ## Drift Warnings

        - Diction Drift: {continuity["diction_warning"]}
        - Posture Drift: {continuity["posture_warning"]}
        - Sonic Drift Risk: {continuity["sonic_warning"]}

        ## Lines Causing Drift

        {lines_block}

        ## Return-To-Lane Instructions

        - {continuity["instructions"][0]}
        - {continuity["instructions"][1]}
        - {continuity["instructions"][2]}
        """
    )
    if dry_run:
        return StageAction("continuity", "dry-run", target, f"would write {target.name}")
    return StageAction("continuity", "updated", write_text(target, content), f"wrote {target.name}")


def _revision_needed(job_path: Path) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    drift_path = latest_meaningful_version_file(job_path, "drift_check") or latest_version_file(job_path, "drift_check")
    if drift_path:
        drift_status = extract_bullet_pairs(read_text(drift_path)).get("overall drift status", "").lower()
        if drift_status in {"revise", "fail"}:
            reasons.append(f"drift_check status is {drift_status}")

    critique_path = latest_meaningful_version_file(job_path, "critique") or latest_version_file(job_path, "critique")
    if critique_path:
        critique_text = read_text(critique_path)
        score = extract_scalar(critique_text, r"Total Score:\s*(\d+)\s*/\s*35")
        decision = (extract_scalar(critique_text, r"Decision:\s*(.+)") or "").lower()
        if score is not None and int(score) < 32:
            reasons.append(f"critique score is {score}/35")
        if any(marker in decision for marker in ["revise", "salvage", "reject"]):
            reasons.append(f"critique decision is {decision}")

    continuity_path = latest_meaningful_version_file(job_path, "continuity_check") or latest_version_file(job_path, "continuity_check")
    if continuity_path:
        status = (extract_scalar(read_text(continuity_path), r"Status:\s*(.+)") or "").lower()
        if status in {"revise", "reject"}:
            reasons.append(f"continuity status is {status}")

    return bool(reasons), unique_preserve_order(reasons)


def _section_or_default(text: str, heading: str, default: list[str]) -> list[str]:
    section = find_section(text, heading)
    items = extract_list_items(section.body) if section else []
    return items or default


def write_revision_brief(job_path: Path, force: bool = False, dry_run: bool = False) -> StageAction:
    latest_lyric = _latest_lyric_path(job_path)
    if not latest_lyric:
        raise RuntimeError("Cannot write revision brief: missing lyric draft.")

    latest_version = _version_number_from_path(latest_lyric)
    target_version = latest_version if latest_version >= 2 else 2
    target = job_path / f"revision_brief_v{target_version}.md"
    if target.exists() and is_meaningful(read_text(target)) and not force:
        return StageAction("revision_brief", "skipped", target, f"{target.name} already exists")

    needed, reasons = _revision_needed(job_path)
    if not needed and latest_version < 2:
        return StageAction("revision_brief", "skipped", target, "no revision needed")

    source_draft = job_path / f"lyric_draft_v{target_version - 1}.md"
    if not source_draft.exists():
        source_draft = latest_lyric

    drift_path = latest_meaningful_version_file(job_path, "drift_check") or latest_version_file(job_path, "drift_check")
    critique_path = latest_meaningful_version_file(job_path, "critique") or latest_version_file(job_path, "critique")
    continuity_path = latest_meaningful_version_file(job_path, "continuity_check") or latest_version_file(job_path, "continuity_check")
    drift_text = read_text(drift_path) if drift_path else ""
    critique_text = read_text(critique_path) if critique_path else ""
    continuity_text = read_text(continuity_path) if continuity_path else ""

    keep_lines = _section_or_default(drift_text, "Keep Lines", ["Protect the strongest concrete images and the hook center."])[:5]
    cut_lines = _section_or_default(critique_text, "Weakest 3 Lines", ["Cut any line flagged by drift, critique, or continuity."])[:5]
    corrections = _section_or_default(drift_text, "Required Corrections", ["Replace weak lines with concrete, lane-safe images."])[:5]
    continuity_instructions = _section_or_default(continuity_text, "Return-To-Lane Instructions", ["Protect the selected lane and chorus behavior."])[:5]

    keep_inline = "; ".join(keep_lines)
    cut_inline = "; ".join(cut_lines)
    replace_inline = "; ".join(corrections)
    lane_inline = "; ".join(continuity_instructions)
    reason_inline = "; ".join(reasons) if reasons else "retroactive brief required because a later lyric draft exists"
    surgery_lines = "\n".join(f"- Replace `{line}` with a line that follows this direction: {replace_inline}" for line in cut_lines[:3])

    content = dedent(
        f"""\
        # Revision Brief V{target_version}

        ## Revision Fields

        - source_draft: {source_draft.name}
        - revision_reason: {reason_inline}
        - keep_exactly: {keep_inline}
        - cut_exactly: {cut_inline}
        - replace_with_direction: {replace_inline}
        - hook_protection: Keep the selected hook sparse, singable, and more inevitable than the verses.
        - lane_protection: {lane_inline}
        - line_level_surgery: Replace only the named weak lines; do not rewrite stable sections by stealth.
        - do_not_change: Preserve the title, section shape, strongest images, and chorus center.
        - revision_success_conditions: Drift status improves to pass or low-risk revise; critique score reaches 28+; continuity is pass.

        ## Line Level Surgery

        {surgery_lines}

        ## Revision Success Conditions

        - The revised lyric fixes the named drift without adding new genre drift.
        - The hook remains cleaner than the verses.
        - The selected lane remains audible in diction and posture.
        - The next critique and continuity pass do not reject the draft.
        """
    )
    content = _strip_template_indent(content)
    if dry_run:
        return StageAction("revision_brief", "dry-run", target, f"would write {target.name}")
    return StageAction("revision_brief", "updated", write_text(target, content), f"wrote {target.name}")


def _short_prompt(ctx: dict[str, object], artist: dict[str, object], archetype: dict[str, object]) -> str:
    lane = str(ctx["requested_lane"] or excerpt(artist["sonic_lane"], 60)).replace("\n", " ")
    first_behavior = archetype["sonic_behavior"][0] if archetype["sonic_behavior"] else "controlled, identity-first arrangement"
    return f"{lane}, {first_behavior.lower()}, {ctx['artist_id']} vocal posture, chorus built around \"{ctx['title']}\", clean emotional center, no generic uplift."


def write_final_prompt_and_package(
    job_path: Path,
    force: bool = False,
    dry_run: bool = False,
    producer_archetype: str | None = None,
) -> list[StageAction]:
    prompt_path = job_path / "final_prompt.md"
    if prompt_path.exists() and is_meaningful(read_text(prompt_path)) and not force:
        prompt_action = StageAction("package", "skipped", prompt_path, "final_prompt.md already exists")
    else:
        critique_path = latest_meaningful_version_file(job_path, "critique") or latest_version_file(job_path, "critique")
        continuity_path = latest_meaningful_version_file(job_path, "continuity_check") or latest_version_file(job_path, "continuity_check")
        gate_verdict = _chorus_gate_verdict(job_path)
        if gate_verdict != "draft":
            raise RuntimeError(f"Packaging blocked: chorus_gate verdict is {gate_verdict or 'missing'}, expected draft.")
        drift_status = _drift_status(job_path)
        if drift_status == "fail":
            latest_lyric = _latest_lyric_path(job_path)
            if not latest_lyric or _version_number_from_path(latest_lyric) < 2:
                raise RuntimeError("Packaging blocked: drift_check failed and no later approved draft exists.")
        latest_lyric = _latest_lyric_path(job_path)
        if latest_lyric and _version_number_from_path(latest_lyric) >= 2:
            revision_brief = job_path / f"revision_brief_v{_version_number_from_path(latest_lyric)}.md"
            if not is_meaningful(read_text(revision_brief)):
                raise RuntimeError(f"Packaging blocked: {latest_lyric.name} exists without {revision_brief.name}.")
        critique_text = read_text(critique_path)
        continuity_text = read_text(continuity_path)
        score = int(re.search(r"Total Score:\s*(\d+)", critique_text, re.IGNORECASE).group(1))
        continuity_status = re.search(r"Status:\s*(.+)", continuity_text, re.IGNORECASE).group(1).strip().lower()
        if score < 22 or continuity_status == "reject":
            raise RuntimeError("Packaging blocked: critique or continuity failed hard enough to stop the pass.")
        ctx = request_context(job_path)
        artist = artist_context(ctx["artist_id"])
        archetype_id = producer_archetype or ARTIST_ARCHETYPE_DEFAULTS.get(ctx["artist_id"], "raw_room")
        archetype = producer_archetype_context(archetype_id)
        content = dedent(
            f"""\
            # Final Prompt

            ## Short Prompt

            {_short_prompt(ctx, artist, archetype)}

            ## Extended Production Prompt

            Build this with {ctx["artist_id"]} identity intact. Keep the lyric physical, the arrangement accountable, and the chorus cleaner than the verses. Use the {archetype["id"]} production bias only to sharpen the emotional landing, never to rewrite the song into another genre or persona.

            ## Vocal Direction

            - Lead voice: believable, worn-in, and emotionally controlled
            - Harmony usage: sparse and identity-safe
            - Texture / grit: human first, polish second
            - Restraint notes: never oversell what the lyric already implies

            ## Negative Instructions

            - Avoid generic uplift, therapy-speak, and off-lane language
            - Do not let the arrangement bury the scene details
            - Do not modernize the mix into a trend-chasing finish

            ## Alt Mix Variants

            - Variant A: drier and more intimate
            - Variant B: slightly wider chorus with room bloom only where earned
            - Variant C: rougher vocal edge and leaner arrangement footprint
            """
        )
        prompt_action = StageAction("package", "dry-run" if dry_run else "updated", prompt_path, f"{'would write' if dry_run else 'wrote'} final_prompt.md")
        if not dry_run:
            write_text(prompt_path, content)

    package_path = job_path / "final_package.md"
    if dry_run:
        package_action = StageAction("package", "dry-run", package_path, "would compile final_package.md")
    else:
        package_action = StageAction("package", "updated", compile_job_package(job_path, package_path), "compiled final_package.md")
    return [prompt_action, package_action]


def _rob_flo_lyric(title: str, repeated: list[str], keywords: list[str]) -> str:
    one = keywords[0] if keywords else "dust"
    two = keywords[1] if len(keywords) > 1 else "wire"
    three = keywords[2] if len(keywords) > 2 else "rain"
    return dedent(
        f"""\
        # {title}

        ## Draft Notes

        - Approach: dark-room return song with a muttered chorus and physical residue.
        - Known Risk: bridge may need another pass if it starts explaining too much.

        ## Lyrics

        [Verse 1]
        Came back through the pines with {one} in my teeth
        One bad bulb burning where the lock gave way
        Your name still hanging in the smoke and sheetrock
        Like a prayer that split its jaw and stayed

        [Pre-Chorus]
        Every promise in this room still hums
        Every saint I knew had mud on both cuffs

        [Chorus]
        {title}
        Cold tile, low light
        Your shadow in the doorway, {two} in the wall
        {title}
        Hands black with the dust
        Listening for a voice
        In the {three} and rust

        [Verse 2]
        Sink full of weather where the window quit
        Black water twitching in the motel glass
        I kept one match and the taste of your mercy
        And the room kept score like it wanted me back

        [Pre-Chorus]
        The mirror kept its teeth, the floor kept still
        I could feel what left before it hit the chill

        [Bridge]
        I worked that dead switch like it owed me a sign
        Let the dark talk first and the drywall decide
        If grace ever slept here it left in a flood
        Took the clean part with it, left me the dust

        [Final Chorus]
        {title}
        Cold tile, low light
        Your shadow in the doorway, {two} in the wall
        {title}
        Nothing but the hum
        And my hands in the dark
        With the {three} and rust
        """
    )


def _harland_reed_lyric(title: str, repeated: list[str], keywords: list[str]) -> str:
    one = keywords[0] if keywords else "gravel"
    two = keywords[1] if len(keywords) > 1 else "radio"
    three = keywords[2] if len(keywords) > 2 else "field"
    return dedent(
        f"""\
        # {title}

        ## Draft Notes

        - Approach: prairie-noir slow-burn with clean lines and withheld grief.
        - Known Risk: keep the bridge plain and singable.

        ## Lyrics

        [Verse 1]
        County line glowing in the sodium spill
        Coffee gone cold on the dash by my hand
        I heard your name once in the late-night {two}
        Then the static took it back across the land

        [Pre-Chorus]
        Some nights get quiet like they mean it
        Some roads hold more than they should

        [Chorus]
        {title}
        Under the station light
        Headlights folding down into the {three}
        {title}
        Clean enough to hurt
        Like one true word
        You only hear when the town goes still

        [Verse 2]
        Wind worked the fence wire flat as a hymn
        Fairgrounds shuttered up beyond the creek
        I kept driving circles round the same old answer
        Till the dawn went silver in the passenger seat

        [Pre-Chorus]
        I could feel the distance getting honest
        I could feel the hour turning cold

        [Bridge]
        I don't need thunder to know what broke
        Just the frost on the truck step, the smell of smoke
        And one clean silence taking your shape
        Where the river cut black through the edge of the day

        [Final Chorus]
        {title}
        Under the station light
        Headlights folding down into the {three}
        {title}
        Clean enough to hurt
        Like one true word
        Still turning slow in the radio heat
        """
    )


def _custom_alt_rnb_female_lyric(title: str, repeated: list[str], keywords: list[str]) -> str:
    one = keywords[0] if keywords else "room"
    two = keywords[1] if len(keywords) > 1 else "dark"
    return dedent(
        f"""\
        # {title}

        ## Draft Notes

        - Approach: dark sensual bass-pop / alt-R&B with a slow-glide female vocal and sparse title reveal.
        - Known Risk: keep the vocal sung and avoid rap-cadence density.

        ## Lyrics

        [Verse 1]
        She moves like the room was waiting
        Like the dark knows where to fall
        Every eye tries not to follow
        Every heart forgets its walls

        [Pre-Chorus]
        Soft as a secret
        Sharp when you feel it
        Calm as deep water
        Too close to leave it

        [Chorus]
        She's the hush before the fever
        The heat behind the glass
        The shadow on the mirror
        That follows when you pass

        She's the line before surrender
        The yes you never said
        You don't know what to call her
        Till she's under your breath

        {title}

        [Verse 2]
        Rose light gathers on the ceiling
        Then falls back into {two}
        Every shadow edges closer
        Every exit leaves the {one}

        [Bridge]
        Nothing loud, no warning
        Just the glass beside her hand
        You reach back for the distance
        It is not there anymore

        [Final Chorus]
        She's the hush before the fever
        The heat behind the glass
        The shadow on the mirror
        That follows when you pass

        She's the line before surrender
        The yes you never said
        You don't know what to call her
        Till she's under your breath

        {title}
        """
    )


def _generic_lyric(title: str, repeated: list[str], keywords: list[str]) -> str:
    one = keywords[0] if keywords else "night"
    two = keywords[1] if len(keywords) > 1 else "weather"
    return dedent(
        f"""\
        # {title}

        ## Draft Notes

        - Approach: a scene-driven draft built to give the critic and continuity pass something real to work on.
        - Known Risk: revise any line that drifts into generic summary language.

        ## Lyrics

        [Verse 1]
        I came back through the {one}
        Carrying more than I meant to say
        The room kept one last mark of us
        And the door swung slow like it knew my name

        [Pre-Chorus]
        I let the silence raise its hand
        Before I asked it what remained

        [Chorus]
        {title}
        Right where it should not be
        One clean phrase in a crooked light
        {title}
        Still hanging over me
        Like weather on the line

        [Verse 2]
        There was dust in the frame and {two} in the hall
        Enough to prove the scene was real
        I kept one hard detail in my mouth
        So the chorus would have something left to reveal

        [Bridge]
        If the truth comes plain then let it come slow
        I don't need more thunder than I already know
        Just one good line that the dark won't shake
        And one more reason not to turn away

        [Final Chorus]
        {title}
        Right where it should not be
        One clean phrase in a crooked light
        {title}
        Still hanging over me
        Like weather on the line
        """
    )
