"""Cross-run view of control hits and runs still waiting on a person."""

from __future__ import annotations

import html

from ampseq_terra.names import text


def recurring_negative_targets(control_hits: list[dict[str, str]]) -> list[dict[str, str]]:
    """Targets flagged as contamination on more than one sequencing run."""
    runs_by_target: dict[str, set[str]] = {}
    for row in control_hits:
        if text(row.get("hit_type")) != "contamination":
            continue
        target = text(row.get("target"))
        run_id = text(row.get("sequencing_run") or row.get("sequencing_run_id"))
        if not target or not run_id:
            continue
        runs_by_target.setdefault(target, set()).add(run_id)
    recurring = []
    for target, run_ids in sorted(runs_by_target.items()):
        if len(run_ids) < 2:
            continue
        recurring.append(
            {
                "target": target,
                "runs": ", ".join(sorted(run_ids)),
                "n_runs": str(len(run_ids)),
            }
        )
    return recurring


def runs_awaiting_review(runs: list[dict[str, str]]) -> list[dict[str, str]]:
    waiting = []
    for run in runs:
        run_id = text(run.get("sequencing_run_id") or run.get("id"))
        decision = text(run.get("run_decision"))
        summary = text(run.get("batch_summary"))
        reasons = []
        if decision == "pending":
            reasons.append("run_decision=pending")
        if "CheckManually" in summary:
            reasons.append("batch CheckManually")
        if reasons:
            waiting.append({"sequencing_run_id": run_id, "reason": "; ".join(reasons), "batch_summary": summary})
    return waiting


def render_control_page(control_hits: list[dict[str, str]], runs: list[dict[str, str]]) -> str:
    recurring = recurring_negative_targets(control_hits)
    waiting = runs_awaiting_review(runs)
    return "\n".join(
        [
            "<!DOCTYPE html>",
            "<html lang=\"en\">",
            "<head><meta charset=\"utf-8\"><title>Cross-run controls</title>",
            "<style>body{font-family:sans-serif;margin:2rem} table{border-collapse:collapse} td,th{border:1px solid #ccc;padding:0.4rem 0.6rem;text-align:left}</style>",
            "</head><body>",
            "<h1>Cross-run controls</h1>",
            "<p>Targets in this list were flagged in a negative control on more than one run. This is a review list. It does not fail a run.</p>",
            _table(["target", "n_runs", "runs"], recurring, "No target has recurred in negatives."),
            "<h2>Runs still waiting</h2>",
            "<p>Runs marked pending, and runs whose batch summary contains CheckManually.</p>",
            _table(["sequencing_run_id", "reason", "batch_summary"], waiting, "No run is waiting."),
            "</body></html>",
            "",
        ]
    )


def _table(columns: list[str], rows: list[dict[str, str]], empty: str) -> str:
    if not rows:
        return f"<p>{html.escape(empty)}</p>"
    head = "".join(f"<th>{html.escape(column)}</th>" for column in columns)
    body = []
    for row in rows:
        cells = "".join(f"<td>{html.escape(row.get(column, ''))}</td>" for column in columns)
        body.append(f"<tr>{cells}</tr>")
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"
