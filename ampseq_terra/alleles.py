"""Filter a Mad4hatter allele table down to named library samples."""

from __future__ import annotations

import csv
from pathlib import Path


def read_allele_table(path: str | Path) -> tuple[list[str], list[dict[str, str]]]:
    with Path(path).open(newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        columns = list(reader.fieldnames or [])
        rows = [{key: value or "" for key, value in row.items()} for row in reader]
    if "sample_name" not in columns:
        raise ValueError(f"{path} has no sample_name column.")
    return columns, rows


def filter_allele_rows(rows: list[dict[str, str]], sample_names: set[str]) -> list[dict[str, str]]:
    return [row for row in rows if row.get("sample_name") in sample_names]


def write_allele_table(path: str | Path, columns: list[str], rows: list[dict[str, str]]) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, delimiter="\t", lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
