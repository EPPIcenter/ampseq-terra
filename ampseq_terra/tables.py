"""Read and write the workspace tables as TSVs.

Terra import is additive: columns omitted from a TSV stay as they are, and a
blank cell in a column that is present can clear a value. Callers that update
metadata pass only the non-blank cells they intend to write.
"""

from __future__ import annotations

import csv
import os
from pathlib import Path

from ampseq_terra.names import text

ENTITIES = (
    "specimen",
    "library_sample",
    "sequencing_run",
    "control_hit",
    "analysis_set",
    "workspace_settings",
)


def id_column(entity: str) -> str:
    return f"{entity}_id"


def read_tsv(path: str | Path) -> list[dict[str, str]]:
    file_path = Path(path)
    if not file_path.exists() or file_path.stat().st_size == 0:
        return []
    with file_path.open(newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        rows: list[dict[str, str]] = []
        for raw in reader:
            row = {key.removeprefix("entity:"): (value or "").strip() for key, value in raw.items() if key}
            if id_column_of(row):
                row["id"] = row[id_column_of(row)]
            rows.append(row)
        return rows


def id_column_of(row: dict[str, str]) -> str:
    for key in row:
        if key.endswith("_id") and key == key:
            if key.startswith("entity:"):
                return key.removeprefix("entity:")
    for key in row:
        if key.endswith("_id"):
            return key
    return ""


def write_tsv(path: str | Path, entity: str, rows: list[dict[str, str]]) -> None:
    """Write a Terra import TSV. The id column is ``entity:{entity}_id``."""
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    key = id_column(entity)
    columns: list[str] = []
    for row in rows:
        for column in row:
            if column in {key, "id"} or column.startswith("entity:"):
                continue
            if column not in columns:
                columns.append(column)
    header = [f"entity:{key}", *columns]
    with file_path.open("w", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(header)
        for row in rows:
            entity_id = row.get(key) or row.get("id") or ""
            writer.writerow([entity_id, *[row.get(column, "") for column in columns]])


def index_by_id(rows: list[dict[str, str]], entity: str) -> dict[str, dict[str, str]]:
    key = id_column(entity)
    indexed: dict[str, dict[str, str]] = {}
    for row in rows:
        entity_id = text(row.get(key) or row.get("id"))
        if not entity_id:
            continue
        normalized = dict(row)
        normalized["id"] = entity_id
        normalized[key] = entity_id
        indexed[entity_id] = normalized
    return indexed


class DirectoryTables:
    """A local stand-in for the Terra data tables, one TSV per entity."""

    def __init__(self, directory: str | Path):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    def path(self, entity: str) -> Path:
        return self.directory / f"{entity}.tsv"

    def load(self, entity: str) -> dict[str, dict[str, str]]:
        return index_by_id(read_tsv(self.path(entity)), entity)

    def rows(self, entity: str) -> list[dict[str, str]]:
        return list(self.load(entity).values())

    def upsert(self, entity: str, rows: list[dict[str, str]]) -> None:
        """Update only the columns present on each row. Other columns stay."""
        current = self.load(entity)
        key = id_column(entity)
        for row in rows:
            entity_id = text(row.get(key) or row.get("id"))
            if not entity_id:
                raise ValueError(f"{entity} row is missing {key}.")
            existing = current.get(entity_id, {"id": entity_id, key: entity_id})
            for column, value in row.items():
                if column in {key, "id"}:
                    continue
                existing[column] = "" if value is None else str(value)
            existing["id"] = entity_id
            existing[key] = entity_id
            current[entity_id] = existing
        write_tsv(self.path(entity), entity, list(current.values()))

    def replace(self, entity: str, rows: list[dict[str, str]]) -> None:
        write_tsv(self.path(entity), entity, rows)


def header_only(entity: str, columns: list[str]) -> str:
    return "\t".join([f"entity:{id_column(entity)}", *columns]) + "\n"


def ensure_directory(path: str | Path) -> None:
    os.makedirs(path, exist_ok=True)
