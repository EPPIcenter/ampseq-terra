"""Allowed cell values. Terra itself will not enforce these."""

from __future__ import annotations

ALLOWED: dict[str, set[str]] = {
    "run_decision": {"pending", "pass", "fail"},
    "specimen_qc_status": {"pending", "pass"},
    "Library_sample_qc_status": {"pass", "repool", "reprep"},
    "use_in_pool": {"true", "false"},
    "sample_type": {"sample", "positive", "negative"},
    "data_type": {"illumina_amp", "nanopore", "wgs", "allele_table_only", "pmo_only"},
    "exclude_from_analysis": {"true", "false"},
    "batch_pass": {"PASS", "CheckManually", "NoControls"},
    "call_source_kind": {"library_sample", "pool"},
}

# Columns a person may set. Computed columns are not in this list.
METADATA_COLUMNS = (
    "collection_country",
    "collection_date",
    "host_age",
    "host_sex",
    "parasitemia",
    "specimen_notes",
    "exclude_from_analysis",
)

COMPUTED_SPECIMEN_COLUMNS = (
    "specimen_qc_status",
    "call_source",
    "call_source_kind",
    "call_table",
)

SAMPLE_TYPES = {"positive", "negative", "sample"}


def is_allowed(column: str, value: str) -> bool:
    if column not in ALLOWED:
        return True
    return value in ALLOWED[column]


def illegal_cells(rows: list[dict[str, str]], columns: tuple[str, ...] | None = None) -> list[str]:
    """Non-empty values outside the dictionary. Empty cells are not illegal here."""
    problems: list[str] = []
    watched = columns or tuple(ALLOWED)
    for row in rows:
        row_id = row.get("id") or next(iter(row.values()), "")
        for column in watched:
            value = (row.get(column) or "").strip()
            if value and column in ALLOWED and value not in ALLOWED[column]:
                problems.append(f"{row_id}: {column}={value!r} is not one of {sorted(ALLOWED[column])}")
    return problems
