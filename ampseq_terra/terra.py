"""Terra entity read and upsert.

The directory implementation is what the tests use. The HTTP implementation
talks to Firecloud with the Cromwell task's service-account token.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Protocol

from ampseq_terra.names import text
from ampseq_terra.tables import DirectoryTables, id_column, write_tsv

FIRECLOUD = "https://api.firecloud.org/api"


class Workspace(Protocol):
    def rows(self, entity: str) -> list[dict[str, str]]: ...

    def indexed(self, entity: str) -> dict[str, dict[str, str]]: ...

    def upsert(self, entity: str, rows: list[dict[str, str]]) -> None: ...

    def bucket_name(self) -> str: ...

    def import_membership(
        self, set_id: str, member_entity: str, member_ids: list[str]
    ) -> None: ...


class DirectoryWorkspace:
    def __init__(self, directory: str | Path):
        self.tables = DirectoryTables(directory)

    def rows(self, entity: str) -> list[dict[str, str]]:
        return self.tables.rows(entity)

    def indexed(self, entity: str) -> dict[str, dict[str, str]]:
        return self.tables.load(entity)

    def upsert(self, entity: str, rows: list[dict[str, str]]) -> None:
        if rows:
            self.tables.upsert(entity, rows)

    def bucket_name(self) -> str:
        return ""

    def import_membership(self, set_id: str, member_entity: str, member_ids: list[str]) -> None:
        from ampseq_terra.discover import membership_tsv

        path = self.tables.directory / f"{member_entity}_set.membership.tsv"
        path.write_text(membership_tsv(set_id, member_entity, member_ids))


class TerraWorkspace:
    def __init__(self, namespace: str, name: str, opener=None, token: str | None = None):
        self.namespace = namespace
        self.name = name
        self._opener = opener or urllib.request.urlopen
        self._token = token
        self._bucket_name: str | None = None

    def rows(self, entity: str) -> list[dict[str, str]]:
        payload = self._request("GET", f"/workspaces/{_q(self.namespace)}/{_q(self.name)}/entities/{_q(entity)}")
        entities = json.loads(payload.decode() or "[]")
        rows = []
        key = id_column(entity)
        for entity_row in entities:
            attributes = entity_row.get("attributes") or {}
            row = {column: text(value) for column, value in attributes.items()}
            entity_id = text(entity_row.get("name"))
            row["id"] = entity_id
            row[key] = entity_id
            rows.append(row)
        return rows

    def indexed(self, entity: str) -> dict[str, dict[str, str]]:
        return {row["id"]: row for row in self.rows(entity) if row.get("id")}

    def upsert(self, entity: str, rows: list[dict[str, str]]) -> None:
        if not rows:
            return
        path = Path(os.getcwd()) / f".{entity}.upsert.tsv"
        write_tsv(path, entity, rows)
        body = path.read_bytes()
        self._request(
            "POST",
            f"/workspaces/{_q(self.namespace)}/{_q(self.name)}/flexibleImportEntities",
            data=body,
            content_type="text/tab-separated-values",
        )

    def bucket_name(self) -> str:
        if self._bucket_name is not None:
            return self._bucket_name
        payload = self._request("GET", f"/workspaces/{_q(self.namespace)}/{_q(self.name)}")
        full = json.loads(payload.decode() or "{}")
        self._bucket_name = text((full.get("workspace") or {}).get("bucketName"))
        return self._bucket_name

    def import_membership(self, set_id: str, member_entity: str, member_ids: list[str]) -> None:
        if not member_ids:
            return
        from ampseq_terra.discover import membership_tsv

        body = membership_tsv(set_id, member_entity, member_ids).encode()
        self._request(
            "POST",
            f"/workspaces/{_q(self.namespace)}/{_q(self.name)}/flexibleImportEntities",
            data=body,
            content_type="text/tab-separated-values",
        )

    def _request(self, method: str, path: str, data: bytes | None = None, content_type: str | None = None) -> bytes:
        request = urllib.request.Request(FIRECLOUD + path, data=data, method=method)
        request.add_header("Authorization", f"Bearer {self._token or service_account_token()}")
        if content_type:
            request.add_header("Content-Type", content_type)
        try:
            with self._opener(request, timeout=120) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")
            raise RuntimeError(f"Terra {method} {path} failed ({exc.code}): {detail}") from exc


def service_account_token() -> str:
    request = urllib.request.Request(
        "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
        headers={"Metadata-Flavor": "Google"},
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        payload = json.loads(response.read().decode())
    token = payload.get("access_token", "")
    if not token:
        raise RuntimeError("The Terra metadata server did not return an access token.")
    return token


def open_workspace(namespace: str, name: str, tables_dir: str) -> Workspace:
    if tables_dir:
        return DirectoryWorkspace(tables_dir)
    if not namespace or not name:
        raise ValueError("Pass --tables-dir, or both --workspace-namespace and --workspace-name.")
    return TerraWorkspace(namespace, name)


def _q(value: str) -> str:
    return urllib.parse.quote(value, safe="")
