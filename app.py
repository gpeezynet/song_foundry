from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from flask import flash, make_response, redirect, render_template, request, url_for

from foundry import create_app
from foundry.fileio import PRODUCERS_ROOT, read_text
from foundry.parser import markdown_to_html, title_case_slug
from foundry.services.artists import get_artist_detail, list_artists
from foundry.services.codex_packet import build_codex_packet
from foundry.services.jobs import (
    compare_jobs,
    compile_job_action,
    create_job,
    get_job_detail,
    list_jobs,
    rank_jobs,
    rerun_continuity_action,
    rerun_critique_action,
    revise_job_action,
    revision_cycle_action,
    run_pass_action,
    save_job_file,
    save_template_action,
    salvage_job_action,
    suggest_producer_action,
    validate_job_action,
)
from foundry.fileio import list_job_templates, load_job_template
from foundry.services.vault import VAULT_FILES, search_vault_entries


app = create_app()


@app.template_filter("markdown")
def markdown_filter(value: str) -> str:
    return markdown_to_html(value)


@app.template_filter("safe_id")
def safe_id_filter(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-")


@app.context_processor
def inject_globals():
    return {
        "title_case_slug": title_case_slug,
        "producer_archetypes": producer_archetypes(),
    }


@app.get("/")
def dashboard():
    all_jobs = list_jobs()
    ranked = rank_jobs()
    artists = list_artists(all_jobs)
    rejected = [job for job in all_jobs if job.candidate_label in {"salvage", "dead"}]
    return render_template(
        "dashboard.html",
        all_jobs=all_jobs,
        jobs=all_jobs[:8],
        ranked=ranked[:5],
        artists=artists,
        rejected=rejected,
    )


@app.get("/jobs/new")
def new_job():
    return render_template("jobs/new.html", artists=list_artists(list_jobs()), templates=list_job_templates())


@app.post("/jobs")
def create_job_route():
    try:
        action_mode = request.form.get("action_mode", "create")
        auto_run = None if action_mode == "create" else "brief" if action_mode == "brief" else "full"
        job_path, actions = create_job(
            artist=request.form.get("artist", "rob_flo"),
            title=request.form.get("title_seed", "Untitled Draft"),
            job_date=date.today().isoformat(),
            lane=request.form.get("sonic_lane_override", "unspecified"),
            note=request.form.get("request_text", ""),
            song_type=request.form.get("song_type", ""),
            emotional_target=request.form.get("emotional_target", ""),
            posture=request.form.get("posture", ""),
            auto_run=auto_run,
            producer_archetype=request.form.get("producer_archetype") or None,
        )
    except Exception as exc:  # pragma: no cover - exercised through Flask routing
        flash(f"Create job failed: {exc}", "error")
        return redirect(url_for("new_job"))
    flash(f"Created job and ran {len(actions)} stage action(s)." if actions else "Created job scaffold.", "success")
    return redirect(url_for("job_detail", job_id=job_path.name))


@app.get("/jobs/<job_id>")
def job_detail(job_id: str):
    return render_template("jobs/detail.html", job=get_job_detail(job_id))


@app.get("/jobs/<job_id>/codex-packet")
def job_codex_packet(job_id: str):
    content = build_codex_packet(
        job_id,
        task_goal=request.args.get("task", ""),
        stage=request.args.get("stage", ""),
    )
    resp = make_response(content)
    resp.headers["Content-Type"] = "text/markdown; charset=utf-8"
    resp.headers["Content-Disposition"] = f"attachment; filename={job_id}_codex_packet.md"
    return resp


@app.post("/jobs/<job_id>/validate")
def job_validate(job_id: str):
    try:
        report = validate_job_action(job_id)
        return _action_response(
            job_id,
            "Validation complete." if report.passed else "Validation failed.",
            [f"{item.semantic_name}: {item.message}" for item in report.files],
            error=not report.passed,
        )
    except Exception as exc:
        return _action_response(job_id, f"Validation failed: {exc}", [], error=True)


@app.post("/jobs/<job_id>/compile")
def job_compile(job_id: str):
    try:
        path = compile_job_action(job_id)
        return _action_response(job_id, f"Compiled {path.name}.", [str(path)])
    except Exception as exc:
        return _action_response(job_id, f"Compile failed: {exc}", [], error=True)


@app.post("/jobs/<job_id>/salvage")
def job_salvage(job_id: str):
    try:
        payload = salvage_job_action(job_id)
        details = [f"{vault_type}: {len(items)} item(s)" for vault_type, items in payload.items() if items]
        return _action_response(job_id, "Salvage written to artist vault.", details or ["No salvageable material found."])
    except Exception as exc:
        return _action_response(job_id, f"Salvage failed: {exc}", [], error=True)


@app.post("/jobs/<job_id>/run-pass")
def job_run_pass(job_id: str):
    try:
        actions = run_pass_action(
            job_id,
            from_stage=request.form.get("from_stage", "brief"),
            to_stage=request.form.get("to_stage", "package"),
            producer_archetype=request.form.get("producer_archetype") or None,
        )
        return _action_response(job_id, "Foundry pass finished.", [f"{action.stage}: {action.detail}" for action in actions])
    except Exception as exc:
        return _action_response(job_id, f"Run pass failed: {exc}", [], error=True)


@app.post("/jobs/<job_id>/rerun-critique")
def job_rerun_critique(job_id: str):
    try:
        action = rerun_critique_action(job_id)
        return _action_response(job_id, "Critique rerun complete.", [action.detail])
    except Exception as exc:
        return _action_response(job_id, f"Critique rerun failed: {exc}", [], error=True)


@app.post("/jobs/<job_id>/rerun-continuity")
def job_rerun_continuity(job_id: str):
    try:
        action = rerun_continuity_action(job_id)
        return _action_response(job_id, "Continuity rerun complete.", [action.detail])
    except Exception as exc:
        return _action_response(job_id, f"Continuity rerun failed: {exc}", [], error=True)


@app.post("/jobs/<job_id>/revise")
def job_revise(job_id: str):
    try:
        action = revise_job_action(job_id)
        return _action_response(job_id, "Revision complete.", [action.detail])
    except Exception as exc:
        return _action_response(job_id, f"Revision failed: {exc}", [], error=True)


@app.post("/jobs/<job_id>/revision-cycle")
def job_revision_cycle(job_id: str):
    try:
        actions = revision_cycle_action(job_id)
        return _action_response(job_id, "Revision cycle complete.", [a.detail for a in actions])
    except Exception as exc:
        return _action_response(job_id, f"Revision cycle failed: {exc}", [], error=True)


@app.get("/api/suggest-producer")
def api_suggest_producer():
    import json
    keywords = request.args.get("keywords", "").split(",")
    emotional_target = request.args.get("emotional_target", "")
    suggestions = suggest_producer_action([k.strip() for k in keywords if k.strip()], emotional_target)
    return json.dumps([{"id": s[0], "score": s[1]} for s in suggestions[:3]])


@app.get("/jobs/<job_id>/sidebar")
def job_sidebar(job_id: str):
    return render_template("partials/job_sidebar.html", job=get_job_detail(job_id))


@app.post("/jobs/<job_id>/files/<path:filename>/save")
def save_job_file_route(job_id: str, filename: str):
    try:
        save_job_file(job_id, filename, request.form.get("content", ""))
        job = get_job_detail(job_id)
        file_panel = next(panel for panel in job["files"] if panel["name"] == filename)
        return render_template("partials/file_editor.html", file=file_panel, job_id=job_id)
    except Exception as exc:
        return _action_response(job_id, f"Save failed: {exc}", [], error=True)


@app.get("/artists")
def artists():
    jobs = list_jobs()
    return render_template("artists/list.html", artists=list_artists(jobs))


@app.get("/artists/<artist_id>")
def artist_detail(artist_id: str):
    jobs = list_jobs()
    return render_template("artists/detail.html", artist=get_artist_detail(artist_id, jobs))


@app.get("/vault")
def vault():
    artist_filter = request.args.get("artist") or None
    type_filter = request.args.get("type") or None
    query = request.args.get("q") or None
    return render_template(
        "vault/index.html",
        entries=search_vault_entries(artist_filter, type_filter, query),
        artist_filter=artist_filter,
        type_filter=type_filter,
        query=query or "",
        artists=list_artists(list_jobs()),
        vault_types=VAULT_FILES.keys(),
    )


@app.get("/compare")
def compare():
    jobs = list_jobs()
    left_id = request.args.get("left")
    right_id = request.args.get("right")
    comparison = compare_jobs(left_id, right_id) if left_id and right_id else None
    return render_template("jobs/compare.html", jobs=jobs, comparison=comparison, left_id=left_id, right_id=right_id)


@app.get("/analytics")
def analytics():
    return render_template("analytics.html", stats=_compute_analytics())


@app.get("/producers")
def producers():
    return render_template("producers/index.html", producers=producer_archetypes())


def producer_archetypes() -> list[dict[str, str]]:
    items = []
    for path in sorted(PRODUCERS_ROOT.glob("*.md")):
        items.append({"id": path.stem, "name": title_case_slug(path.stem), "content": read_text(path)})
    return items


@app.get("/jobs/<job_id>/export/<fmt>")
def job_export(job_id: str, fmt: str):
    from foundry.services.packaging import export_plain_text, export_standalone_html
    job_path = get_job_detail(job_id)["path"]
    if fmt == "txt":
        content = export_plain_text(job_path)
        resp = make_response(content)
        resp.headers["Content-Type"] = "text/plain; charset=utf-8"
        resp.headers["Content-Disposition"] = f"attachment; filename={job_id}.txt"
        return resp
    elif fmt == "html":
        content = export_standalone_html(job_path)
        resp = make_response(content)
        resp.headers["Content-Type"] = "text/html; charset=utf-8"
        resp.headers["Content-Disposition"] = f"attachment; filename={job_id}.html"
        return resp
    return "Unknown format", 400


@app.post("/jobs/batch")
def job_batch():
    job_ids = request.form.getlist("job_ids")
    action = request.form.get("batch_action", "validate")
    results = []
    for job_id in job_ids:
        try:
            if action == "validate":
                report = validate_job_action(job_id)
                results.append(f"{job_id}: {'passed' if report.passed else 'failed'}")
            elif action == "run_pass":
                actions = run_pass_action(job_id)
                results.append(f"{job_id}: {len(actions)} stage(s) run")
            elif action == "salvage":
                payload = salvage_job_action(job_id)
                count = sum(len(items) for items in payload.values())
                results.append(f"{job_id}: {count} item(s) salvaged")
        except Exception as exc:
            results.append(f"{job_id}: error — {exc}")
    flash(f"Batch {action} complete for {len(job_ids)} job(s).", "success")
    return render_template("dashboard.html",
        all_jobs=list_jobs(),
        jobs=list_jobs()[:8],
        ranked=rank_jobs()[:5],
        artists=list_artists(list_jobs()),
        rejected=[j for j in list_jobs() if j.candidate_label in {"salvage", "dead"}],
    )


@app.post("/jobs/<job_id>/save-template")
def job_save_template(job_id: str):
    name = request.form.get("template_name", "").strip()
    if not name:
        return _action_response(job_id, "Template name is required.", [], error=True)
    try:
        path = save_template_action(job_id, name)
        return _action_response(job_id, f"Saved template: {path.stem}", [str(path)])
    except Exception as exc:
        return _action_response(job_id, f"Save template failed: {exc}", [], error=True)


@app.get("/api/templates")
def api_templates():
    import json
    return json.dumps(list_job_templates())


@app.get("/api/templates/<template_id>")
def api_template_detail(template_id: str):
    import json
    try:
        return json.dumps(load_job_template(template_id))
    except FileNotFoundError:
        return json.dumps({"error": "not found"}), 404


@app.get("/api/vault-suggestions")
def api_vault_suggestions():
    query = request.args.get("q", "")
    if len(query) < 3:
        return ""
    entries = search_vault_entries(None, None, query)
    if not entries:
        return ""
    return render_template("partials/vault_suggestions.html", entries=entries[:6])


def _compute_analytics() -> dict[str, object]:
    all_jobs = list_jobs()
    scored = [j for j in all_jobs if j.critique and j.critique.score is not None]
    scores = [j.critique.score for j in scored]

    # Score distribution buckets
    buckets = {"0-21 (dead)": 0, "22-27 (salvage)": 0, "28-31 (filler)": 0, "32-35 (flagship)": 0}
    for s in scores:
        if s >= 32: buckets["32-35 (flagship)"] += 1
        elif s >= 28: buckets["28-31 (filler)"] += 1
        elif s >= 22: buckets["22-27 (salvage)"] += 1
        else: buckets["0-21 (dead)"] += 1

    # Score by artist
    from collections import defaultdict
    artist_scores = defaultdict(list)
    for j in scored:
        artist_scores[j.artist_id].append(j.critique.score)
    score_by_artist = {aid: sum(ss) / len(ss) for aid, ss in artist_scores.items()}

    # Producer archetype effectiveness
    producer_scores = defaultdict(list)
    for j in scored:
        from foundry.fileio import resolve_job_path
        job_path = resolve_job_path(j.job_id)
        for pn in job_path.glob("producer_notes_v*.md"):
            text = read_text(pn)
            match = re.search(r"Producer Archetype:\s*(\S+)", text)
            if match:
                producer_scores[match.group(1)].append(j.critique.score)
                break
    producer_effectiveness = {aid: sum(ss) / len(ss) for aid, ss in producer_scores.items()}

    # Failure stages (first missing stage per incomplete job)
    failure_counts = defaultdict(int)
    for j in all_jobs:
        if j.missing_stages:
            failure_counts[j.missing_stages[0]] += 1

    # Label counts
    label_counts = defaultdict(int)
    for j in all_jobs:
        label_counts[j.candidate_label] += 1

    total = len(all_jobs) or 1
    completed = sum(1 for j in all_jobs if not j.missing_stages)

    return {
        "total_jobs": len(all_jobs),
        "avg_score": sum(scores) / len(scores) if scores else None,
        "completion_rate": completed / total * 100,
        "flagship_rate": label_counts.get("flagship", 0) / total * 100,
        "score_distribution": buckets,
        "max_bucket": max(buckets.values()) if buckets else 1,
        "score_by_artist": score_by_artist,
        "producer_effectiveness": producer_effectiveness,
        "failure_stages": dict(failure_counts),
        "max_failure": max(failure_counts.values()) if failure_counts else 1,
        "label_counts": dict(label_counts),
        "max_label": max(label_counts.values()) if label_counts else 1,
    }


def _action_response(job_id: str, message: str, details: list[str], error: bool = False):
    if request.headers.get("HX-Request") == "true":
        html = render_template("partials/action_result.html", job=get_job_detail(job_id), message=message, details=details, tone="error" if error else "success")
        resp = make_response(html, 400 if error else 200)
        if not error:
            resp.headers["HX-Trigger"] = "jobUpdated"
        return resp
    flash(message, "error" if error else "success")
    return redirect(url_for("job_detail", job_id=job_id))


if __name__ == "__main__":
    app.run(debug=True)
