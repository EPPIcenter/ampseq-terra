"""Illumina filename helpers shared with ampseq-qc and the QC write-back."""

from __future__ import annotations

import re

# Trailing sequencer suffix, optionally with a lane. Matches
# ampseqQC::standardise_illumina_sample_name() and the QC writer.
SEQUENCER_SUFFIX = re.compile(r"_S\d+(_L\d+)?$")


def basename(path: str) -> str:
    name = path.rstrip("/").split("/")[-1]
    return name


def sample_name_from_fastq(path_or_id: str) -> str:
    """Strip an Illumina sequencer suffix from a file name or a Terra sample id."""
    stem = re.sub(r"\.fastq\.gz$", "", basename(path_or_id), flags=re.IGNORECASE)
    stem = re.sub(r"_S\d+(_L\d+)?_R[12](_\d+)?$", "", stem, flags=re.IGNORECASE)
    return SEQUENCER_SUFFIX.sub("", stem)


def library_sample_id(run_id: str, sample_name: str) -> str:
    return f"{run_id}_{sample_name}"


def terra_name(value: str) -> str:
    """Terra entity names allow letters, numbers, underscores, dashes, and periods."""
    cleaned = re.sub(r"[^A-Za-z0-9_.-]", "_", value.strip())
    if not cleaned:
        raise ValueError(f"Cannot make a Terra id from {value!r}.")
    return cleaned


def is_blank(value: str | None) -> bool:
    return value is None or not str(value).strip()


def text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, dict):
        for key in ("entityName", "entity_name", "name"):
            if value.get(key):
                return str(value[key])
        return ""
    return str(value).strip()
