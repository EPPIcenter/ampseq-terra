"""Build a PMO from real library samples and keep the specimen call tables beside it.

The summed pool table is not inserted as a library sample. combine_pmos keeps
library samples distinct. Blank optional specimen and library fields are left
out of the metadata.
"""

from __future__ import annotations

import json
from pathlib import Path

from ampseq_terra.names import is_blank, text

SPECIMEN_META = (
    "collection_country",
    "collection_date",
    "host_age",
    "host_sex",
    "parasitemia",
    "specimen_notes",
)
LIBRARY_META = ("sample_type", "batch", "column", "row", "parasitemia", "data_type")


def specimens_for_export(
    specimen_ids: list[str],
    specimens: dict[str, dict[str, str]],
) -> list[dict[str, str]]:
    chosen: list[dict[str, str]] = []
    problems: list[str] = []
    for specimen_id in specimen_ids:
        row = specimens.get(specimen_id)
        if row is None:
            problems.append(f"{specimen_id}: no specimen row.")
            continue
        if text(row.get("exclude_from_analysis")).lower() == "true":
            problems.append(f"{specimen_id}: excluded from analysis.")
            continue
        if text(row.get("specimen_qc_status")) != "pass":
            problems.append(f"{specimen_id}: specimen_qc_status is not pass.")
            continue
        if is_blank(row.get("call_table")):
            problems.append(f"{specimen_id}: no call_table. Run Update specimens or Pool first.")
            continue
        chosen.append(row)
    if problems:
        raise ValueError("\n".join(problems))
    return chosen


def real_library_samples(
    specimen_ids: set[str],
    library_samples: list[dict[str, str]],
    runs: dict[str, dict[str, str]],
    specimens: dict[str, dict[str, str]],
) -> list[dict[str, str]]:
    """Library samples whose reads are the PMO facts for these specimens.

    A specimen that passed from one library contributes that library. A
    specimen that passed from a pool contributes the ticked repool/reprep
    libraries. Controls are omitted. The run must still be marked pass.
    """
    selected: list[dict[str, str]] = []
    for row in library_samples:
        specimen_id = text(row.get("specimen_id"))
        if specimen_id not in specimen_ids:
            continue
        if text(row.get("sample_type")) != "sample":
            continue
        run = runs.get(text(row.get("sequencing_run_id")))
        if run is None or text(run.get("run_decision")) != "pass":
            continue
        specimen = specimens[specimen_id]
        kind = text(specimen.get("call_source_kind"))
        status = text(row.get("Library_sample_qc_status"))
        if kind == "library_sample" and text(row.get("library_sample_id") or row.get("id")) == text(
            specimen.get("call_source")
        ):
            selected.append(row)
        elif kind == "pool" and text(row.get("use_in_pool")).lower() == "true" and status in {"repool", "reprep"}:
            selected.append(row)
    return selected


def specimen_metadata(row: dict[str, str]) -> dict[str, str]:
    meta = {"specimen_name": text(row.get("specimen_id") or row.get("id"))}
    for column in SPECIMEN_META:
        value = text(row.get(column))
        if not is_blank(value):
            meta[column] = value
    return meta


def library_metadata(row: dict[str, str], panel_name: str) -> dict[str, str]:
    meta = {
        "library_sample_name": text(row.get("library_sample_name")),
        "specimen_name": text(row.get("specimen_id")),
        "panel_name": panel_name,
        "sequencing_info_name": text(row.get("sequencing_run_id")),
    }
    for column in LIBRARY_META:
        value = text(row.get(column))
        if not is_blank(value):
            meta[column] = value
    return meta


def sequencing_metadata(run_ids: list[str]) -> list[dict[str, str]]:
    return [{"sequencing_info_name": run_id} for run_id in run_ids]


def group_libraries_by_run(libraries: list[dict[str, str]]) -> dict[str, list[dict[str, str]]]:
    grouped: dict[str, list[dict[str, str]]] = {}
    for row in libraries:
        grouped.setdefault(text(row.get("sequencing_run_id")), []).append(row)
    return grouped


def assemble_pmo(
    *,
    mhap_by_run: dict[str, dict],
    panel_table,
    panel_name: str,
    specimens: list[dict[str, str]],
    libraries: list[dict[str, str]],
    output_path: str,
) -> None:
    """Merge each run, combine when there is more than one, and validate.

    ``mhap_by_run`` maps a sequencing run id to the dict returned by
    ``mhap_table_to_pmo`` for that run's real library samples.
    """
    import pandas as pd
    from pmotools.pmo_builder.merge_to_pmo import merge_to_pmo
    from pmotools.pmo_builder.panel_information_to_pmo import panel_info_table_to_pmo
    from pmotools.pmo_engine.pmo_checker import PMOChecker
    from pmotools.pmo_engine.pmo_reader import PMOReader

    if not mhap_by_run:
        raise ValueError("No microhaplotype tables were produced for the selected specimens.")

    frame = panel_table if isinstance(panel_table, pd.DataFrame) else pd.DataFrame(panel_table)
    panel_target_info = panel_info_table_to_pmo(
        frame,
        panel_name=panel_name,
        reaction_name_col="pool" if "pool" in frame.columns else None,
        insert_start_col="insert_start" if "insert_start" in frame.columns else None,
        insert_end_col="insert_end" if "insert_end" in frame.columns else None,
        chrom_col="chrom" if "chrom" in frame.columns else None,
    )
    by_run = group_libraries_by_run(libraries)
    specimen_by_id = {text(row.get("specimen_id") or row.get("id")): row for row in specimens}
    pmos = []
    for run_id, mhap_info in mhap_by_run.items():
        run_libraries = by_run.get(run_id, [])
        run_specimens = [specimen_by_id[text(row.get("specimen_id"))] for row in run_libraries]
        pmos.append(
            merge_to_pmo(
                mhap_info=mhap_info,
                panel_target_info=panel_target_info,
                specimen_info=[specimen_metadata(row) for row in run_specimens],
                library_sample_info=[library_metadata(row, panel_name) for row in run_libraries],
                sequencing_info=sequencing_metadata([run_id]),
            )
        )

    combined = pmos[0] if len(pmos) == 1 else PMOReader.combine_multiple_pmos(pmos)
    PMOChecker().validate_pmo_json(combined)
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(combined, indent=2) + "\n")


def mhap_table_from_allele_rows(rows: list[dict[str, str]], bioinfo_name: str) -> dict:
    """Call pmotools ``mhap_table_to_pmo`` on allele-table rows.

    Mad4hatter names the sample column ``sample_name`` and the sequence column
    ``asv``. Both are passed through explicitly.
    """
    import pandas as pd
    from pmotools.pmo_builder.mhap_table_to_pmo import mhap_table_to_pmo

    if not rows:
        raise ValueError(f"No allele rows for {bioinfo_name}.")
    frame = pd.DataFrame(rows)
    return mhap_table_to_pmo(
        frame,
        bioinfo_name,
        library_sample_name_col="sample_name",
        target_name_col="target_name",
        seq_col="asv",
        reads_col="reads",
    )
