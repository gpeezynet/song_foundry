from __future__ import annotations

import re
from pathlib import Path
from textwrap import dedent

from foundry.fileio import read_text, write_text
from foundry.parser import (
    extract_bullet_pairs,
    extract_list_items,
    extract_scalar,
    find_section,
    first_heading,
    markdown_to_html,
    non_heading_lines,
)
from foundry.services.orchestration import artist_context, request_context


CANDIDATE_IDS = ("a", "b", "c")
JUDGE_FILES = {
    "hook_power": "judge_hook_power.md",
    "artist_identity": "judge_artist_identity.md",
    "producer_truth": "judge_producer_truth.md",
}
SCORE_WEIGHTS = {
    "title_hook_power": 2,
    "chorus_inevitability": 1,
    "verse_strength": 1,
    "emotional_truth": 2,
    "artist_fit": 2,
    "performability": 1,
}
SCORE_LABELS = {
    "title_hook_power": "Title/Hook Power",
    "chorus_inevitability": "Chorus Inevitability",
    "verse_strength": "Verse Strength",
    "emotional_truth": "Emotional Truth",
    "artist_fit": "Artist Fit",
    "performability": "Performability",
}
CLICHE_MARKERS = {
    "stronger now",
    "rise again",
    "move on",
    "clean enough to hurt",
    "found myself",
    "late-night noir",
}


def build_cliche_set(artist: dict[str, object]) -> set[str]:
    """Merge global cliche markers with artist-specific banned moves."""
    markers = set(CLICHE_MARKERS)
    for move in artist.get("banned_moves", []):
        cleaned = move.strip().lower()
        if cleaned:
            markers.add(cleaned)
    return markers


def run_song_bakeoff(target: Path, force: bool = False) -> dict[str, object]:
    job_path = _resolve_job_path(target)
    ctx = request_context(job_path)
    artist = artist_context(ctx["artist_id"])
    brief_text = read_text(job_path / "brief.md")
    producer_text = read_text(job_path / "producer_notes_v1.md")

    candidates = _generate_candidates(ctx, artist, brief_text)
    candidate_paths: dict[str, Path] = {}
    for candidate_id, content in candidates.items():
        path = job_path / f"draft_{candidate_id}.md"
        if force or not path.exists():
            write_text(path, content)
        candidate_paths[candidate_id] = path

    judge_payloads = _judge_candidates(ctx, artist, producer_text, candidate_paths)
    judge_paths: dict[str, Path] = {}
    for judge_name, judge_content in judge_payloads["files"].items():
        path = job_path / JUDGE_FILES[judge_name]
        if force or not path.exists():
            write_text(path, judge_content)
        judge_paths[judge_name] = path

    winner_content = _render_winner_file(ctx["title"], judge_payloads["totals"], judge_payloads["notes"], candidate_paths)
    winner_path = job_path / "winner.md"
    if force or not winner_path.exists():
        write_text(winner_path, winner_content)

    return {
        "job_path": job_path,
        "candidate_paths": candidate_paths,
        "judge_paths": judge_paths,
        "winner_path": winner_path,
        "winner": judge_payloads["winner"],
        "totals": judge_payloads["totals"],
    }


def bakeoff_summary(job_path: Path) -> dict[str, object] | None:
    winner_path = job_path / "winner.md"
    if not winner_path.exists():
        return None

    candidate_totals: dict[str, int] = {}
    for candidate_id in CANDIDATE_IDS:
        total = extract_scalar(read_text(winner_path), rf"- draft_{candidate_id}\.md:\s*(\d+)\s*/\s*135")
        if total is not None:
            candidate_totals[candidate_id] = int(total)

    winner_text = read_text(winner_path)
    winner_file = extract_scalar(winner_text, r"- Winner:\s*(draft_[abc]\.md)")
    why = extract_scalar(winner_text, r"- Why:\s*(.+)")
    salvage = extract_list_items(find_section(winner_text, "Salvage Lines From Losing Drafts").body) if find_section(winner_text, "Salvage Lines From Losing Drafts") else []
    revisions = extract_list_items(find_section(winner_text, "Exact Revision Instructions For The Winner").body) if find_section(winner_text, "Exact Revision Instructions For The Winner") else []

    judges = []
    for judge_name, filename in JUDGE_FILES.items():
        path = job_path / filename
        if not path.exists():
            continue
        judge_text = read_text(path)
        judges.append(
            {
                "name": judge_name,
                "path": path,
                "html": markdown_to_html(judge_text),
            }
        )

    return {
        "winner_file": winner_file,
        "winner_label": winner_file.replace(".md", "") if winner_file else None,
        "why": why,
        "candidate_totals": candidate_totals,
        "salvage_lines": salvage,
        "revision_instructions": revisions,
        "judges": judges,
        "winner_html": markdown_to_html(winner_text),
    }


def _resolve_job_path(target: Path) -> Path:
    target = target.resolve()
    if target.is_dir():
        return target
    if target.is_file() and target.name == "brief.md":
        return target.parent
    raise FileNotFoundError("Bakeoff target must be a job directory or a brief.md file.")


# ────────────────────────────────────────────────────────────────
# Dynamic candidate generation
# ────────────────────────────────────────────────────────────────

# Three structural strategies — each varies verse approach, chorus angle, AND bridge.
STRATEGIES = [
    {
        "id": "a",
        "label": "narrative arc",
        "desc": "setup-complication-release — opens with setting, builds through action, bridge strips to confession",
        "verse_angle": "setting_first",
        "chorus_angle": "quiet_recognition",
        "bridge_angle": "confession",
        "image_priority": [0, 1, 2],
    },
    {
        "id": "b",
        "label": "image-first pressure",
        "desc": "each verse opens with a concrete sensory detail — chorus lands as verdict, bridge deepens one image",
        "verse_angle": "image_first",
        "chorus_angle": "verdict",
        "bridge_angle": "single_image_deepened",
        "image_priority": [1, 2, 0],
    },
    {
        "id": "c",
        "label": "internal second-person",
        "desc": "introspective, addressing the absent other — chorus as compulsion, bridge as counter-argument",
        "verse_angle": "address",
        "chorus_angle": "compulsion",
        "bridge_angle": "counter_argument",
        "image_priority": [2, 0, 1],
    },
]


def _generate_candidates(ctx: dict[str, object], artist: dict[str, object], brief_text: str) -> dict[str, str]:
    title = str(ctx["title"])
    artist_id = str(ctx["artist_id"])
    images = _brief_image_bank(brief_text)
    emotional_target = str(ctx.get("emotional_target", ""))
    posture = str(ctx.get("posture", ""))

    diction = _artist_diction(artist_id, artist)
    candidates = {}
    for strategy in STRATEGIES:
        img_order = strategy["image_priority"]
        ordered_images = [
            images[i] if i < len(images) else diction["fallback_images"][i % len(diction["fallback_images"])]
            for i in img_order
        ]
        content = _build_candidate(
            title=title,
            strategy=strategy,
            images=ordered_images,
            diction=diction,
            emotional_target=emotional_target,
            posture=posture,
        )
        candidates[strategy["id"]] = content
    return candidates


def _brief_image_bank(brief_text: str) -> list[str]:
    section = find_section(brief_text, "Image Bank")
    if not section:
        return ["doorway", "road", "light", "dust"]
    pairs = extract_bullet_pairs(section.body)
    output = []
    for key in ("anchor image 1", "anchor image 2", "anchor image 3", "physical detail", "setting weather"):
        value = pairs.get(key)
        if value:
            output.append(value)
    return output or ["doorway", "road", "light", "dust"]


def _artist_diction(artist_id: str, artist: dict[str, object]) -> dict[str, object]:
    """Build a diction toolkit from the artist's voice profile."""
    if artist_id == "rob_flo":
        return {
            "grit_words": ["rust", "smoke", "wire", "glass", "dust", "ash", "mud", "nail", "stain", "heat"],
            "sacred_words": ["mercy", "altar", "prayer", "gospel", "saint", "hymn", "grace"],
            "fallback_images": ["smoke in the studs", "hands black with the dust", "wires and rust"],
            "verse_openers": {
                "setting_first": [
                    "Came back through the pines with {image} in my teeth",
                    "One bad bulb burning where the lock gave way",
                    "Your name still hanging in the smoke and sheetrock",
                    "Like a prayer that split its jaw and stayed",
                ],
                "image_first": [
                    "{image} still hanging in the air",
                    "Black water twitching where the window quit",
                    "Your name written in the nicotine plaster",
                    "Like evidence of something that won't sit",
                ],
                "address": [
                    "You left {image} on the counter like a dare",
                    "Past the shut-down fair and the fellowship hall",
                    "Your voice still breathing in the motel plaster",
                    "Like the room wanted one more fall",
                ],
            },
            "pre_chorus_pairs": [
                ("Every promise in this room still hums", "Every saint I knew had mud on both cuffs"),
                ("Something in the plaster knows my name", "Something in the dark keeps keeping score"),
                ("I've been the kind of clean that doesn't take", "The kind of mercy that leaves glass behind"),
            ],
            "bridge_shapes": {
                "confession": (
                    "I worked that dead switch like it owed me a sign\n"
                    "Let the dark talk first and the drywall decide\n"
                    "If grace ever slept here it left in a flood\n"
                    "Took the clean part with it, left me {image}"
                ),
                "single_image_deepened": (
                    "There's a shape in {image} that won't unstick\n"
                    "I press it like a bruise to check if I still feel\n"
                    "The room remembers more than I agreed to\n"
                    "And the dust keeps settling on the only thing that's real"
                ),
                "counter_argument": (
                    "Maybe mercy wasn't mine to keep\n"
                    "Maybe {image} was the only honest thing\n"
                    "But I stood here long enough to earn the echo\n"
                    "And the echo sounds like everything"
                ),
            },
            "chorus_shapes": {
                "quiet_recognition": (
                    "{title}\nwith {image_a}\n{title}\nand {image_b}\n"
                    "nothing but the hum\nin the {image_c}"
                ),
                "verdict": (
                    "{title}\nand the room went dumb\n{title}\n"
                    "and I stayed too long\nlike a hand on a wire\nI knew was live"
                ),
                "compulsion": (
                    "{title}\nsounded wrong in here\n{title}\n"
                    "like it wasn't mine\nnothing left but the hum\nand the rust"
                ),
            },
            "v2_shapes": {
                "setting_first": (
                    "Sink full of weather where the window quit\n"
                    "Black water twitching in the motel glass\n"
                    "I kept one match and the taste of your mercy\n"
                    "And the room kept score like it wanted me back"
                ),
                "image_first": (
                    "{image} spread across the motel bed\n"
                    "Like evidence of something almost said\n"
                    "I kept one match between my teeth for proof\n"
                    "That fire still answers when you raise the roof"
                ),
                "address": (
                    "You left the window cracked like an alibi\n"
                    "{image} still breathing in the curtain hem\n"
                    "I kept one match and the smell of your mercy\n"
                    "And the room kept score like it wanted me condemned"
                ),
            },
        }
    if artist_id == "harland_reed":
        return {
            "grit_words": ["road", "gravel", "wire", "field", "frost", "river", "creek", "night"],
            "sacred_words": ["quiet", "distance", "radio", "station", "coffee", "dawn"],
            "fallback_images": ["sodium spill", "station light", "cold window"],
            "verse_openers": {
                "setting_first": [
                    "County line glowing in the {image}",
                    "Coffee gone cold on the dash by my hand",
                    "I heard your name once through the empty speaker",
                    "Then the static took it back across the land",
                ],
                "image_first": [
                    "{image} catching in the rearview glass",
                    "The radio cut out where the blacktop bends",
                    "I pulled over once to let the quiet settle",
                    "But the quiet only made it start again",
                ],
                "address": [
                    "I heard your name once through the {image}",
                    "Like it belonged to the boy I never outran",
                    "You were always better at the leaving part",
                    "I was just the road you drove back from",
                ],
            },
            "pre_chorus_pairs": [
                ("Some nights get quiet like they mean it", "Some roads hold more than they should"),
                ("I've been driving long enough to know", "The radio won't fill what the road dug out"),
                ("There's a weight that doesn't ride the brake", "It just sits there in the passenger seat"),
            ],
            "bridge_shapes": {
                "confession": (
                    "I don't need thunder to know what broke\n"
                    "Just the frost on the truck step, the smell of smoke\n"
                    "And one clean silence taking your shape\n"
                    "Where the river cut black through the edge of the day"
                ),
                "single_image_deepened": (
                    "The {image} hasn't changed since I drove through last\n"
                    "But the man who saw it then is somebody else\n"
                    "I keep coming back to prove the place was real\n"
                    "And leaving with the proof I can't outrun myself"
                ),
                "counter_argument": (
                    "Maybe distance was the honest thing\n"
                    "Maybe {image} was the only truth between us\n"
                    "But I keep the radio low for a reason\n"
                    "And the reason sounds a lot like your voice"
                ),
            },
            "chorus_shapes": {
                "quiet_recognition": (
                    "{title}\nwhen you said it low\nI felt the whole place lean\n"
                    "{title}\nand I stayed there\nlike a porch light left on\nfor somebody gone"
                ),
                "verdict": (
                    "{title}\nwhen you said it plain\nI felt the years turn back\n"
                    "{title}\nand I went still\nlike a hand on a door\nI should have left shut"
                ),
                "compulsion": (
                    "{title}\nout in the dark\nsounded older than my own mouth\n"
                    "{title}\nand I knew then\nsome things come back\njust to wear you out"
                ),
            },
            "v2_shapes": {
                "setting_first": (
                    "Wind worked the fence wire flat as a hymn\n"
                    "Fairgrounds shuttered up beyond the creek\n"
                    "I kept driving circles round the same old answer\n"
                    "Till the dawn went silver in the passenger seat"
                ),
                "image_first": (
                    "{image} strung across the county dark\n"
                    "Like a fact that no one wanted to confirm\n"
                    "I kept my window down to let the cold decide\n"
                    "If this was grief or just another turn"
                ),
                "address": (
                    "You'd have called this beautiful, the frost, the field\n"
                    "The {image} turning everything to glass\n"
                    "I kept driving past the place we used to stop\n"
                    "Because the stopping was the thing I couldn't last"
                ),
            },
        }
    # Generic fallback for unknown artists
    return {
        "grit_words": ["road", "dust", "light", "door", "wind"],
        "sacred_words": ["quiet", "truth", "dark", "name"],
        "fallback_images": ["the room", "the road", "the light"],
        "verse_openers": {
            "setting_first": [
                "I came back through {image}",
                "Carrying more than I meant to say",
                "The air still held one mark of us",
                "And the road would not turn away",
            ],
            "image_first": [
                "{image} still in the air between us",
                "The air still held one mark of it",
                "I kept one hard detail in my mouth",
                "So the chorus would have something left to reveal",
            ],
            "address": [
                "You left {image} like it was nothing",
                "Like a word that splits the frame",
                "I can still feel it in the doorway",
                "Where the quiet learned your name",
            ],
        },
        "pre_chorus_pairs": [
            ("I let the silence raise its hand", "Before I asked it what remained"),
            ("There was weather in the hall again", "Enough to prove the scene was real"),
            ("Some things settle when you leave them", "Some things settle into bone"),
        ],
        "bridge_shapes": {
            "confession": (
                "If the truth comes plain then let it come slow\n"
                "I don't need more thunder than I already know\n"
                "Just one good line that the dark won't shake\n"
                "And one more reason not to turn away"
            ),
            "single_image_deepened": (
                "The {image} hasn't moved since I was here\n"
                "But everything around it rearranged\n"
                "I keep one hand against the frame for proof\n"
                "That something in this place has not been changed"
            ),
            "counter_argument": (
                "Maybe going was the honest call\n"
                "Maybe {image} was the only truth between us\n"
                "But I came back to check if it was real\n"
                "And the answer is the same one I keep leaving"
            ),
        },
        "chorus_shapes": {
            "quiet_recognition": (
                "{title}\nwhen it came back round\n{title}\n"
                "and I went still\nwith {image_a}\nin the frame"
            ),
            "verdict": (
                "{title}\nand the room went quiet\n{title}\n"
                "and I stayed too long\nlike a hand on a door\nI should have left alone"
            ),
            "compulsion": (
                "{title}\nsounded different now\n{title}\n"
                "like it wasn't mine\nnothing left but the weight\nof the asking"
            ),
        },
        "v2_shapes": {
            "setting_first": (
                "There was dust in the frame and weather in the hall\n"
                "Enough to prove the scene was real\n"
                "I kept one hard detail in my mouth\n"
                "So the chorus would have something left to reveal"
            ),
            "image_first": (
                "{image} pressed against the window glass\n"
                "Like a detail someone saved on purpose\n"
                "I kept one word between my teeth for proof\n"
                "That the scene was more than just the surface"
            ),
            "address": (
                "You'd have called this quiet, the dust, the frame\n"
                "{image} turning amber in the light\n"
                "I kept walking past the spot we used to stop\n"
                "Because the standing was the harder fight"
            ),
        },
    }


def _build_candidate(
    title: str,
    strategy: dict[str, object],
    images: list[str],
    diction: dict[str, object],
    emotional_target: str,
    posture: str,
) -> str:
    """Build a full candidate lyric from a strategy and diction toolkit."""
    cid = strategy["id"].upper()
    verse_angle = strategy["verse_angle"]
    chorus_key = strategy["chorus_angle"]
    bridge_key = strategy["bridge_angle"]

    img_a = images[0] if images else "the room"
    img_b = images[1] if len(images) > 1 else "the road"
    img_c = images[2] if len(images) > 2 else "the light"

    # Verse 1 — use the strategy's verse opener pattern
    openers = diction["verse_openers"][verse_angle]
    v1_lines = [line.format(image=img_a) for line in openers]

    # Pre-Chorus — rotate through artist pre-chorus pairs by strategy index
    pair_idx = {"a": 0, "b": 1, "c": 2}[strategy["id"]]
    pairs = diction["pre_chorus_pairs"]
    pc = pairs[pair_idx % len(pairs)]

    # Chorus — use the strategy's chorus shape
    chorus_template = diction["chorus_shapes"][chorus_key]
    chorus_text = chorus_template.format(title=title, image_a=img_a, image_b=img_b, image_c=img_c)

    # Verse 2 — different structure per strategy
    v2_template = diction["v2_shapes"][verse_angle]
    v2_text = v2_template.format(image=img_b)

    # Bridge — different shape per strategy
    bridge_template = diction["bridge_shapes"][bridge_key]
    bridge_text = bridge_template.format(image=img_c)

    v1_block = "\n".join(v1_lines)

    return dedent(f"""\
        # {title}

        ## Bakeoff Notes

        - Candidate: {cid}
        - Strategy: {strategy['label']}
        - Angle: {strategy['desc']}

        ## Lyrics

        [Verse 1]
        {v1_block}

        [Pre-Chorus]
        {pc[0]}
        {pc[1]}

        [Chorus]
        {chorus_text}

        [Verse 2]
        {v2_text}

        [Bridge]
        {bridge_text}

        [Final Chorus]
        {chorus_text}
    """)


# ────────────────────────────────────────────────────────────────
# Judging
# ────────────────────────────────────────────────────────────────

def _judge_candidates(ctx: dict[str, object], artist: dict[str, object], producer_text: str, candidate_paths: dict[str, Path]) -> dict[str, object]:
    judge_files: dict[str, str] = {}
    per_candidate_totals = {candidate_id: 0 for candidate_id in CANDIDATE_IDS}
    per_candidate_notes: dict[str, dict[str, object]] = {
        candidate_id: {"salvage": [], "issues": [], "strengths": []} for candidate_id in CANDIDATE_IDS
    }
    cliche_set = build_cliche_set(artist)

    for judge_name in JUDGE_FILES:
        blocks = [
            f"# {judge_name.replace('_', ' ').title()} Judge",
            "",
            "## Weighting",
            "",
            "- Title/Hook Power x2",
            "- Chorus Inevitability x1",
            "- Verse Strength x1",
            "- Emotional Truth x2",
            "- Artist Fit x2",
            "- Performability x1",
            "",
        ]
        for candidate_id, path in candidate_paths.items():
            lyric_text = read_text(path)
            scores, notes = _score_candidate(judge_name, ctx, artist, producer_text, lyric_text, cliche_set)
            weighted_total = sum(scores[key] * weight for key, weight in SCORE_WEIGHTS.items())
            per_candidate_totals[candidate_id] += weighted_total
            per_candidate_notes[candidate_id]["salvage"].extend(notes["salvage"])
            per_candidate_notes[candidate_id]["issues"].extend(notes["issues"])
            per_candidate_notes[candidate_id]["strengths"].extend(notes["strengths"])
            blocks.extend(
                [
                    f"## draft_{candidate_id}.md",
                    "",
                    f"- Title/Hook Power: {scores['title_hook_power']}",
                    f"- Chorus Inevitability: {scores['chorus_inevitability']}",
                    f"- Verse Strength: {scores['verse_strength']}",
                    f"- Emotional Truth: {scores['emotional_truth']}",
                    f"- Artist Fit: {scores['artist_fit']}",
                    f"- Performability: {scores['performability']}",
                    f"- Weighted Total: {weighted_total} / 45",
                    f"- Summary: {notes['summary']}",
                    "",
                ]
            )
            # Append banned-move violations if found
            if notes.get("banned_violations"):
                blocks.append("### Banned Move Violations")
                blocks.append("")
                for violation in notes["banned_violations"]:
                    blocks.append(f"- {violation}")
                blocks.append("")
        judge_files[judge_name] = "\n".join(blocks).rstrip() + "\n"

    winner_id = max(CANDIDATE_IDS, key=lambda candidate_id: per_candidate_totals[candidate_id])
    return {
        "files": judge_files,
        "winner": winner_id,
        "totals": per_candidate_totals,
        "notes": per_candidate_notes,
    }


def _score_candidate(
    judge_name: str,
    ctx: dict[str, object],
    artist: dict[str, object],
    producer_text: str,
    lyric_text: str,
    cliche_set: set[str] | None = None,
) -> tuple[dict[str, int], dict[str, object]]:
    if cliche_set is None:
        cliche_set = build_cliche_set(artist)

    lines = _lyric_lines(lyric_text)
    chorus = _chorus_lines(lyric_text)
    title = str(ctx["title"]).lower()
    lowered = lyric_text.lower()
    title_hits = lowered.count(title)
    image_count = sum(1 for line in lines if any(word in line.lower() for word in ("road", "dust", "wire", "light", "window", "river", "radio", "glass", "smoke", "frost", "field", "creek", "station")))
    cliche_hits = [marker for marker in cliche_set if marker in lowered]
    banned_violations = [move for move in artist.get("banned_moves", []) if move.strip().lower() in lowered]
    artist_keywords = _artist_keywords(ctx["artist_id"], artist)
    artist_hits = sum(1 for keyword in artist_keywords if keyword in lowered)
    chorus_avg_words = sum(len(line.split()) for line in chorus) / max(len(chorus), 1)
    strongest = sorted(lines, key=lambda l: _line_signal(l, cliche_set), reverse=True)[:3]
    weakest = [line for line in sorted(lines, key=lambda l: _line_signal(l, cliche_set)) if line.lower() != title][:3]
    salvage = _salvage_lines(title, chorus, lines, cliche_set)

    base_scores = {
        "title_hook_power": _clamp(2 + min(title_hits, 3) + (1 if chorus and chorus[0].lower() == ctx["title"].lower() else 0) - len(cliche_hits), 1, 5),
        "chorus_inevitability": _clamp(3 + (1 if title_hits >= 4 else 0) + (1 if chorus_avg_words <= 5.5 else 0) - (1 if any("like" in line.lower() and len(line.split()) > 6 for line in chorus) else 0), 1, 5),
        "verse_strength": _clamp(2 + min(image_count // 2, 3), 1, 5),
        "emotional_truth": _clamp(3 + (1 if any(word in lowered for word in ("still", "shut", "hurt", "gone", "broke", "left")) else 0) + (1 if not cliche_hits else 0), 1, 5),
        "artist_fit": _clamp(2 + min(artist_hits, 3) + (1 if not banned_violations else -1), 1, 5),
        "performability": _clamp(3 + (1 if chorus_avg_words <= 5 else 0) + (1 if any(line.lower() == ctx["title"].lower() for line in chorus) else 0), 1, 5),
    }

    if judge_name == "hook_power":
        base_scores["title_hook_power"] = _clamp(base_scores["title_hook_power"] + 1, 1, 5)
        base_scores["chorus_inevitability"] = _clamp(base_scores["chorus_inevitability"] + 1, 1, 5)
    elif judge_name == "artist_identity":
        base_scores["artist_fit"] = _clamp(base_scores["artist_fit"] + 1, 1, 5)
        base_scores["verse_strength"] = _clamp(base_scores["verse_strength"] + 1, 1, 5)
    elif judge_name == "producer_truth":
        base_scores["performability"] = _clamp(base_scores["performability"] + 1, 1, 5)
        base_scores["emotional_truth"] = _clamp(base_scores["emotional_truth"] + 1, 1, 5)

    return base_scores, {
        "summary": _judge_summary(judge_name, base_scores, strongest, weakest),
        "salvage": salvage,
        "issues": weakest,
        "strengths": strongest,
        "banned_violations": banned_violations,
    }


def _judge_summary(judge_name: str, scores: dict[str, int], strongest: list[str], weakest: list[str]) -> str:
    focus = {
        "hook_power": "Best when the title lands early and the chorus does not over-explain.",
        "artist_identity": "Best when the diction and pressure stay in the assigned lane.",
        "producer_truth": "Best when a singer can inhabit the lines without arranging around them.",
    }[judge_name]
    return f"{focus} Strongest line: \"{strongest[0]}\". Weakest pressure point: \"{weakest[0]}\"."


def _render_winner_file(title: str, totals: dict[str, int], notes: dict[str, dict[str, object]], candidate_paths: dict[str, Path]) -> str:
    winner_id = max(CANDIDATE_IDS, key=lambda candidate_id: totals[candidate_id])
    losers = [candidate_id for candidate_id in CANDIDATE_IDS if candidate_id != winner_id]
    salvage_lines = []
    for loser_id in losers:
        salvage_lines.extend(notes[loser_id]["salvage"][:2])
    salvage_lines = _unique_preserve_order(salvage_lines)[:6]
    winner_issues = _unique_preserve_order(notes[winner_id]["issues"])[:3]
    why = _winner_reason(winner_id, totals, notes)
    blocks = [
        f"# Bakeoff Winner: {title}",
        "",
        "## Outcome",
        "",
        f"- Winner: draft_{winner_id}.md",
        f"- Why: {why}",
        "",
        "## Weighted Totals",
        "",
    ]
    for candidate_id in CANDIDATE_IDS:
        blocks.append(f"- draft_{candidate_id}.md: {totals[candidate_id]} / 135")
    blocks.extend(["", "## Salvage Lines From Losing Drafts", ""])
    for line in salvage_lines:
        blocks.append(f"- {line}")
    blocks.extend(["", "## Exact Revision Instructions For The Winner", ""])
    revision_instructions = [
        "Protect the winning chorus structure and do not widen it with scenic filler.",
        f"Keep the strongest wound-opening line in play: {notes[winner_id]['strengths'][0]}",
        f"Challenge this remaining soft spot: {winner_issues[0] if winner_issues else 'no major soft spot remained in the first pass'}",
    ]
    for instruction in revision_instructions:
        blocks.append(f"- {instruction}")
    return "\n".join(blocks).rstrip() + "\n"


def _winner_reason(winner_id: str, totals: dict[str, int], notes: dict[str, dict[str, object]]) -> str:
    strengths = notes[winner_id]["strengths"]
    return f"draft_{winner_id}.md won by carrying the cleanest chorus pressure while preserving the strongest verse world. Key keeper: \"{strengths[0]}\"."


def _artist_keywords(artist_id: str, artist: dict[str, object]) -> list[str]:
    if artist_id == "harland_reed":
        return ["road", "radio", "gravel", "field", "station", "frost", "river", "coffee", "quiet", "night"]
    if artist_id == "rob_flo":
        return ["dust", "wire", "smoke", "mercy", "room", "glass", "rust", "motel", "hymn", "saint"]
    return [word.lower() for word in artist["reference_phrases"][:10]]


def _lyric_lines(lyric_text: str) -> list[str]:
    output = []
    for line in non_heading_lines(lyric_text):
        if line.startswith("[") and line.endswith("]"):
            continue
        if line.startswith("- "):
            continue
        output.append(line)
    return output


def _chorus_lines(lyric_text: str) -> list[str]:
    lines = lyric_text.splitlines()
    output: list[str] = []
    in_chorus = False
    for raw_line in lines:
        stripped = raw_line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_chorus = stripped.lower() in {"[chorus]", "[final chorus]"}
            continue
        if in_chorus and stripped:
            output.append(stripped)
    return output[:7]


def _line_signal(line: str, cliche_set: set[str] | None = None) -> int:
    if cliche_set is None:
        cliche_set = CLICHE_MARKERS
    lowered = line.lower()
    bonus = sum(1 for word in ("road", "wire", "light", "dust", "glass", "river", "frost", "smoke", "door", "quiet", "shut") if word in lowered)
    penalty = sum(1 for marker in cliche_set if marker in lowered)
    return bonus + min(len(line.split()) // 3, 3) - penalty


def _salvage_lines(title: str, chorus: list[str], lines: list[str], cliche_set: set[str] | None = None) -> list[str]:
    title_lower = title.lower()
    chorus_lines = [line for line in chorus if line.lower() != title_lower]
    if chorus_lines:
        ranked = sorted(chorus_lines, key=lambda l: _line_signal(l, cliche_set), reverse=True)
        return ranked[:3]
    ranked = [line for line in sorted(lines, key=lambda l: _line_signal(l, cliche_set), reverse=True) if line.lower() != title_lower]
    return ranked[:3]


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def _unique_preserve_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    output: list[str] = []
    for value in values:
        cleaned = value.strip()
        if not cleaned:
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        seen.add(key)
        output.append(cleaned)
    return output
