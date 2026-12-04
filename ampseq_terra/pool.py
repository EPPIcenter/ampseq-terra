"""Pool library samples a person ticked on a specimen that is still pending."""

from __future__ import annotations

from ampseq_terra.names import text
from ampseq_terra.specimens import _run_missing_results


def ticked_pools(
    specimens: dict[str, dict[str, str]],
    library_samples: list[dict[str, str]],
    runs: dict[str, dict[str, str]],
) -> list[dict[str, object]]:
    """Group use_in_pool rows by specimen. Each group is one specimen.

    A specimen that is already pass, a tick that is not repool or reprep, and
    a group that is not on two results directories are reported as blocked.
    Two specimens are never placed in the same group.
    """
    grouped: dict[str, list[dict[str, str]]] = {}
    for row in library_samples:
        if text(row.get("use_in_pool")).lower() != "true":
            continue
        specimen_id = text(row.get("specimen_id"))
        grouped.setdefault(specimen_id, []).append(row)

    plans: list[dict[str, object]] = []
    for specimen_id, rows in sorted(grouped.items()):
        specimen = specimens.get(specimen_id)
        if specimen is None:
            plans.append(_blocked(specimen_id, rows, "Ticked library samples have no specimen row."))
            continue
        if text(specimen.get("exclude_from_analysis")).lower() == "true":
            plans.append(_blocked(specimen_id, rows, "Specimen is excluded from analysis."))
            continue
        if text(specimen.get("specimen_qc_status")) == "pass":
            plans.append(_blocked(specimen_id, rows, "Specimen already passed. Pool does not replace that call."))
            continue
        bad_status = [
            text(row.get("library_sample_id") or row.get("id"))
            for row in rows
            if text(row.get("Library_sample_qc_status")) not in {"repool", "reprep"}
        ]
        if bad_status:
            plans.append(
                _blocked(
                    specimen_id,
                    rows,
                    "Only repool or reprep library samples can be ticked. Not eligible: " + ", ".join(bad_status) + ".",
                )
            )
            continue
        run_ids = {text(row.get("sequencing_run_id")) for row in rows}
        if len(rows) < 2 or len(run_ids) < 2:
            plans.append(
                _blocked(
                    specimen_id,
                    rows,
                    "Pool needs library samples from two sequencing runs.",
                )
            )
            continue
        missing = [
            text(row.get("library_sample_id") or row.get("id"))
            for row in rows
            if _run_missing_results(runs.get(text(row.get("sequencing_run_id")), {}))
        ]
        if missing:
            plans.append(_blocked(specimen_id, rows, "Results files are missing for " + ", ".join(missing) + "."))
            continue
        plans.append(
            {
                "specimen_id": specimen_id,
                "action": "pool",
                "library_samples": rows,
                "call_source": f"pool_{specimen_id}",
                "detail": f"{len(rows)} ticked library samples.",
            }
        )
    return plans


def _blocked(specimen_id: str, rows: list[dict[str, str]], detail: str) -> dict[str, object]:
    return {
        "specimen_id": specimen_id,
        "action": "blocked",
        "library_samples": rows,
        "detail": detail,
    }
