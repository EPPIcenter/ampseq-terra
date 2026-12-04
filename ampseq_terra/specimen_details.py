"""Write specimen metadata without clearing cells the sheet left blank."""

from __future__ import annotations

from ampseq_terra.dictionary import COMPUTED_SPECIMEN_COLUMNS, METADATA_COLUMNS, is_allowed
from ampseq_terra.names import is_blank, text


class SpecimenUpdateRefusal(Exception):
    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("\n".join(problems))


def plan_specimen_updates(
    sheet: list[dict[str, str]],
    existing: dict[str, dict[str, str]],
) -> list[dict[str, str]]:
    """Return rows containing only the id and the non-blank metadata cells.

    Nothing is returned when any sheet id is unknown, a computed column is
    present, or a controlled value is illegal. Callers must not write a
    partial update.
    """
    problems: list[str] = []
    updates: list[dict[str, str]] = []
    for row in sheet:
        specimen_id = text(row.get("specimen_id") or row.get("id"))
        if not specimen_id:
            problems.append("A sheet row has no specimen_id.")
            continue
        if specimen_id not in existing:
            problems.append(f"{specimen_id}: no specimen row. This workflow does not create specimens.")
            continue
        forbidden = [column for column in COMPUTED_SPECIMEN_COLUMNS if column in row and not is_blank(row.get(column))]
        if forbidden:
            problems.append(
                f"{specimen_id}: {', '.join(forbidden)} are computed. Use Update specimens or Pool."
            )
            continue
        update: dict[str, str] = {"specimen_id": specimen_id}
        for column in METADATA_COLUMNS:
            if column not in row or is_blank(row.get(column)):
                continue
            value = text(row.get(column))
            if not is_allowed(column, value):
                problems.append(f"{specimen_id}: {column}={value!r} is not an allowed value.")
                continue
            update[column] = value
        if len(update) > 1:
            updates.append(update)
    if problems:
        raise SpecimenUpdateRefusal(problems)
    return updates
