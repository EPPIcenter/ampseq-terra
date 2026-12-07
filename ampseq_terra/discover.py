"""Find paired FASTQs for a sequencing run without a user-built set.

Discovery order:
1. Terra entity table named as the run id (data-uploader autogenerate).
2. Objects under gs://{workspace-bucket}/uploads/{run_id}/.
"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request

from ampseq_terra.names import sample_name_from_fastq, terra_name, text
from ampseq_terra.register import RegisterRefusal, fastq_table_from_arrays
from ampseq_terra.terra import service_account_token

R1_PATTERN = re.compile(r"^(?P<stem>.+?)(_R1|_1|_F)(?P<suffix>(_001)?\.fastq\.gz)$", re.IGNORECASE)


def discover_fastq_table(workspace, run_id: str) -> list[dict[str, str]]:
    """Return the FASTQ table Register expects for ``run_id``."""
    run_key = terra_name(run_id)
    from_entities = _from_entity_table(workspace, run_key)
    if from_entities:
        return from_entities
    from_bucket = _from_upload_prefix(workspace, run_key)
    if from_bucket:
        return from_bucket
    raise RegisterRefusal(
        [
            {
                "name": run_key,
                "side": "fastq",
                "status": "missing",
                "specimen_id": "",
                "detail": (
                    "No FASTQs found. Upload one run as a data-uploader collection named "
                    f"{run_key!r}, autogenerate its table, then register with that run id. "
                    f"Expected entity table {run_key!r} with read1/read2, or files under "
                    f"uploads/{run_key}/."
                ),
            }
        ]
    )


def _from_entity_table(workspace, run_key: str) -> list[dict[str, str]]:
    try:
        rows = workspace.rows(run_key)
    except Exception:
        return []
    if not rows:
        return []
    sample_ids: list[str] = []
    read1: list[str] = []
    read2: list[str] = []
    for row in rows:
        path1 = text(row.get("read1"))
        path2 = text(row.get("read2"))
        if not path1 or not path2:
            continue
        sample_ids.append(text(row.get("sample_id") or row.get("id")))
        read1.append(path1)
        read2.append(path2)
    if not sample_ids:
        return []
    return fastq_table_from_arrays(sample_ids, read1, read2)


def _from_upload_prefix(workspace, run_key: str) -> list[dict[str, str]]:
    bucket = getattr(workspace, "bucket_name", lambda: "")()
    if not bucket:
        return []
    prefix = f"uploads/{run_key}/"
    names = list_gcs_names(bucket, prefix)
    pairs = pair_upload_fastqs(names, prefix=prefix, bucket=bucket)
    if not pairs:
        return []
    sample_ids = [item["sample_id"] for item in pairs]
    read1 = [item["read1"] for item in pairs]
    read2 = [item["read2"] for item in pairs]
    return fastq_table_from_arrays(sample_ids, read1, read2)


def pair_upload_fastqs(object_names: list[str], *, prefix: str, bucket: str) -> list[dict[str, str]]:
    """Pair R1/R2 object names under an uploads prefix into Register rows."""
    r1_by_stem: dict[str, str] = {}
    r2_by_stem: dict[str, str] = {}
    for name in object_names:
        if not name.startswith(prefix):
            continue
        base = name[len(prefix) :].split("/")[-1]
        if not base.lower().endswith(".fastq.gz"):
            continue
        match = R1_PATTERN.match(base)
        if match:
            r1_by_stem[match.group("stem")] = name
            continue
        r2 = re.match(
            r"^(?P<stem>.+?)(_R2|_2|_R)(?P<suffix>(_001)?\.fastq\.gz)$",
            base,
            flags=re.IGNORECASE,
        )
        if r2:
            r2_by_stem[r2.group("stem")] = name
    pairs: list[dict[str, str]] = []
    for stem in sorted(set(r1_by_stem) & set(r2_by_stem)):
        read1 = f"gs://{bucket}/{r1_by_stem[stem]}"
        pairs.append(
            {
                "sample_id": sample_name_from_fastq(stem),
                "read1": read1,
                "read2": f"gs://{bucket}/{r2_by_stem[stem]}",
            }
        )
    return pairs


def list_gcs_names(bucket: str, prefix: str, token: str | None = None) -> list[str]:
    """List object names under a GCS prefix."""
    auth = token or service_account_token()
    names: list[str] = []
    page_token = ""
    while True:
        query = {
            "prefix": prefix,
            "maxResults": "1000",
        }
        if page_token:
            query["pageToken"] = page_token
        url = (
            f"https://storage.googleapis.com/storage/v1/b/{urllib.parse.quote(bucket, safe='')}/o?"
            + urllib.parse.urlencode(query)
        )
        request = urllib.request.Request(url, headers={"Authorization": f"Bearer {auth}"})
        with urllib.request.urlopen(request, timeout=120) as response:
            payload = json.loads(response.read().decode())
        for item in payload.get("items") or []:
            name = item.get("name")
            if name:
                names.append(name)
        page_token = payload.get("nextPageToken") or ""
        if not page_token:
            break
    return names


def membership_tsv(set_id: str, member_entity: str, member_ids: list[str]) -> str:
    """Terra membership load file for a set of ``member_entity`` rows."""
    header = f"membership:{member_entity}_set_id\t{member_entity}"
    lines = [header]
    for member_id in member_ids:
        lines.append(f"{set_id}\t{member_id}")
    return "\n".join(lines) + ("\n" if member_ids else "")
