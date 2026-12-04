"""Download a gs:// object with the Cromwell service-account token."""

from __future__ import annotations

import glob
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path

from ampseq_terra.terra import service_account_token


def parse_gs_uri(uri: str) -> tuple[str, str]:
    if not uri.startswith("gs://"):
        raise ValueError(f"Not a gs:// URI: {uri}")
    bucket, _, name = uri[len("gs://") :].partition("/")
    if not bucket or not name:
        raise ValueError(f"Cannot parse {uri}")
    return bucket, name


def download(uri: str, destination: str | Path, token: str | None = None) -> Path:
    """Copy a local file, or download a workspace-bucket object."""
    dest = Path(destination)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if uri.startswith("gs://"):
        bucket, name = parse_gs_uri(uri)
        quoted = urllib.parse.quote(name, safe="")
        url = f"https://storage.googleapis.com/storage/v1/b/{bucket}/o/{quoted}?alt=media"
        request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token or service_account_token()}"})
        with urllib.request.urlopen(request, timeout=300) as response:
            dest.write_bytes(response.read())
        return dest
    source = Path(uri)
    dest.write_bytes(source.read_bytes())
    return dest


def gcs_uri_for_local_file(local_path: str) -> str | None:
    """Recover the gs:// URI Cromwell localized or will delocalize this path to."""
    if not local_path:
        return None
    if local_path.startswith("gs://"):
        return local_path
    basename = os.path.basename(local_path)
    scripts: list[str] = []
    for root in ("/cromwell_root", "/mnt/disks/cromwell_root", os.getcwd()):
        if os.path.isdir(root):
            scripts.extend(glob.glob(os.path.join(root, "**/gcs_localization.sh"), recursive=True))
            scripts.extend(glob.glob(os.path.join(root, "**/gcs_delocalization.sh"), recursive=True))
    found: list[str] = []
    for script in scripts:
        try:
            lines = open(script, encoding="utf-8", errors="replace").read().splitlines()
        except OSError:
            continue
        for line in lines:
            if basename and basename in line:
                found.extend(re.findall(r"gs://[^\s'\"]+", line))
    unique = [uri for uri in dict.fromkeys(found) if uri.endswith("/" + basename)]
    if len(unique) == 1:
        return unique[0]
    return None
