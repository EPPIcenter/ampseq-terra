"""Check one sequencing run before calling.

A missing negative control is reported and does not block. Illegal values,
missing specimens, duplicate ids, and FASTQ names that do not match the
library sample do block.
"""

from __future__ import annotations

from ampseq_terra.dictionary import illegal_cells
from ampseq_terra.names import sample_name_from_fastq, text


def check_run(
    *,
    run_id: str,
    library_samples: list[dict[str, str]],
    specimens: dict[str, dict[str, str]],
    sequencing_run: dict[str, str] | None,
) -> dict[str, list[str]]:
    blocking: list[str] = []
    warnings: list[str] = []

    if sequencing_run is None:
        blocking.append(f"sequencing_run {run_id} does not exist.")
        return {"blocking": blocking, "warnings": warnings}

    on_run = [row for row in library_samples if text(row.get("sequencing_run_id")) == run_id]
    if not on_run:
        blocking.append(f"sequencing_run {run_id} has no library samples.")

    ids = [text(row.get("library_sample_id") or row.get("id")) for row in on_run]
    duplicates = sorted({entity_id for entity_id in ids if entity_id and ids.count(entity_id) > 1})
    for entity_id in duplicates:
        blocking.append(f"Duplicate library_sample id {entity_id}.")

    names = [text(row.get("library_sample_name")) for row in on_run]
    duplicate_names = sorted({name for name in names if name and names.count(name) > 1})
    for name in duplicate_names:
        blocking.append(f"Duplicate library_sample_name {name} on run {run_id}.")

    has_negative = False
    for row in on_run:
        entity_id = text(row.get("library_sample_id") or row.get("id"))
        specimen_id = text(row.get("specimen_id"))
        sample_type = text(row.get("sample_type"))
        if sample_type == "negative":
            has_negative = True
        if not specimen_id or specimen_id not in specimens:
            blocking.append(f"{entity_id or '(blank id)'}: library sample has no specimen row.")
        read1 = text(row.get("read1"))
        library_name = text(row.get("library_sample_name"))
        if read1 and library_name and sample_name_from_fastq(read1) != library_name:
            blocking.append(
                f"{entity_id}: FASTQ name {sample_name_from_fastq(read1)!r} does not match "
                f"library_sample_name {library_name!r}."
            )
        if not read1 or not text(row.get("read2")):
            blocking.append(f"{entity_id}: read1 and read2 are both required before calling.")

    if on_run and not has_negative:
        warnings.append(
            f"Run {run_id} has no negative control. Calling can continue. QC will label the batch NoControls."
        )

    blocking.extend(illegal_cells([sequencing_run]))
    blocking.extend(illegal_cells(on_run))
    referenced = [specimens[text(row.get("specimen_id"))] for row in on_run if text(row.get("specimen_id")) in specimens]
    blocking.extend(illegal_cells(referenced))
    return {"blocking": blocking, "warnings": warnings}
