"""Decide specimen QC status from library samples on runs marked pass.

One passing library sample is enough. Two or more, on two or more runs, are
pooled with score_pooled_specimen(). repool and reprep libraries are left
out. Controls are not specimens for this calculation. A failed or still
pending run does not contribute.
"""

from __future__ import annotations

from ampseq_terra.names import text

PASSING_STATUS = "pass"
CONTROL_TYPES = {"positive", "negative"}


def _flag(row: dict[str, str], column: str) -> str:
    return text(row.get(column)).lower()


def libraries_for_specimen(
    specimen_id: str,
    library_samples: list[dict[str, str]],
    runs: dict[str, dict[str, str]],
) -> list[dict[str, str]]:
    chosen: list[dict[str, str]] = []
    for row in library_samples:
        if text(row.get("specimen_id")) != specimen_id:
            continue
        if text(row.get("sample_type")) in CONTROL_TYPES:
            continue
        run = runs.get(text(row.get("sequencing_run_id")))
        if run is None or text(run.get("run_decision")) != "pass":
            continue
        if text(row.get("Library_sample_qc_status")) != PASSING_STATUS:
            continue
        chosen.append(row)
    return chosen


def plan_specimen_status(
    specimens: list[dict[str, str]],
    library_samples: list[dict[str, str]],
    runs: dict[str, dict[str, str]],
) -> list[dict[str, object]]:
    """One decision per specimen that is not excluded.

    ``action`` is ``single``, ``pool``, ``pending``, or ``blocked``.
    ``pending`` clears a previous pass when no library sample still qualifies.
    ``blocked`` means the passing libraries cannot be scored yet; the specimen
    row is left unchanged.
    """
    decisions: list[dict[str, object]] = []
    for specimen in specimens:
        specimen_id = text(specimen.get("specimen_id") or specimen.get("id"))
        if not specimen_id:
            continue
        if _flag(specimen, "exclude_from_analysis") == "true":
            continue
        if text(specimen.get("sample_type")) in CONTROL_TYPES:
            continue
        qualifying = libraries_for_specimen(specimen_id, library_samples, runs)
        if len(qualifying) == 0:
            decisions.append(
                {
                    "specimen_id": specimen_id,
                    "action": "pending",
                    "library_samples": [],
                    "detail": "No passing library sample on a run marked pass.",
                }
            )
            continue
        if len(qualifying) == 1:
            row = qualifying[0]
            decisions.append(
                {
                    "specimen_id": specimen_id,
                    "action": "single",
                    "library_samples": [row],
                    "call_source": text(row.get("library_sample_id") or row.get("id")),
                    "detail": "One passing library sample.",
                }
            )
            continue
        run_ids = {text(row.get("sequencing_run_id")) for row in qualifying}
        if len(run_ids) < 2:
            decisions.append(
                {
                    "specimen_id": specimen_id,
                    "action": "blocked",
                    "library_samples": qualifying,
                    "detail": (
                        "Passing library samples are on one sequencing run. "
                        "score_pooled_specimen() needs two results directories."
                    ),
                }
            )
            continue
        missing = [
            text(row.get("library_sample_id") or row.get("id"))
            for row in qualifying
            if _run_missing_results(runs.get(text(row.get("sequencing_run_id")), {}))
        ]
        if missing:
            decisions.append(
                {
                    "specimen_id": specimen_id,
                    "action": "blocked",
                    "library_samples": qualifying,
                    "detail": "Results files are missing for " + ", ".join(missing) + ".",
                }
            )
            continue
        decisions.append(
            {
                "specimen_id": specimen_id,
                "action": "pool",
                "library_samples": qualifying,
                "call_source": f"pool_{specimen_id}",
                "detail": f"{len(qualifying)} passing library samples across {len(run_ids)} runs.",
            }
        )
    return decisions


def _run_missing_results(run: dict[str, str]) -> bool:
    required = ("allele_data", "amplicon_coverage", "sample_coverage", "amplicon_info")
    return any(not text(run.get(column)) for column in required)


def pool_manifest(decision: dict[str, object], runs: dict[str, dict[str, str]]) -> dict[str, object]:
    """JSON the scoring task uses to rebuild one results directory per run."""
    libraries = []
    for row in decision["library_samples"]:  # type: ignore[index]
        run_id = text(row.get("sequencing_run_id"))
        run = runs[run_id]
        libraries.append(
            {
                "results_name": run_id,
                "sample_name": text(row.get("library_sample_name")),
                "allele_data": text(run.get("allele_data")),
                "amplicon_coverage": text(run.get("amplicon_coverage")),
                "sample_coverage": text(run.get("sample_coverage")),
                "amplicon_info": text(run.get("amplicon_info")),
            }
        )
    return {"specimen_id": decision["specimen_id"], "libraries": libraries}


def status_row(
    specimen_id: str,
    *,
    status: str,
    call_source: str = "",
    call_source_kind: str = "",
    call_table: str = "",
) -> dict[str, str]:
    return {
        "specimen_id": specimen_id,
        "specimen_qc_status": status,
        "call_source": call_source,
        "call_source_kind": call_source_kind,
        "call_table": call_table,
    }
