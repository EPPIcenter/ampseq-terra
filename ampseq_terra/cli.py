"""Command line for the Terra workspace workflows."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from ampseq_terra.alleles import filter_allele_rows, read_allele_table, write_allele_table
from ampseq_terra.check import check_run
from ampseq_terra.controls import render_control_page
from ampseq_terra.export_pmo import (
    assemble_pmo,
    group_libraries_by_run,
    mhap_table_from_allele_rows,
    real_library_samples,
    specimens_for_export,
)
from ampseq_terra.gcs import download, gcs_uri_for_local_file
from ampseq_terra.pool import ticked_pools
from ampseq_terra.discover import discover_fastq_table
from ampseq_terra.names import terra_name
from ampseq_terra.register import RegisterRefusal, plan_registration
from ampseq_terra.specimen_details import SpecimenUpdateRefusal, plan_specimen_updates
from ampseq_terra.specimens import plan_specimen_status, pool_manifest, status_row
from ampseq_terra.tables import read_tsv
from ampseq_terra.terra import open_workspace


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ampseq-terra")
    parser.add_argument("--workspace-namespace", default="")
    parser.add_argument("--workspace-name", default="")
    parser.add_argument("--tables-dir", default="", help="Local TSV directory. Used instead of Terra.")
    sub = parser.add_subparsers(dest="command", required=True)

    register = sub.add_parser("register")
    register.add_argument("--run-id", required=True)
    register.add_argument(
        "--fastq-table",
        default="",
        help="Optional TSV override. When omitted, FASTQs are discovered from the run-id upload table or uploads/{run_id}/.",
    )
    register.add_argument("--manifest", required=True)
    register.add_argument("--data-type", default="illumina_amp")
    register.add_argument("--report", required=True)
    register.add_argument(
        "--skip-library-set",
        action="store_true",
        help="Do not create the library_sample_set used for calling.",
    )

    check = sub.add_parser("check")
    check.add_argument("--run-id", required=True)
    check.add_argument("--report", required=True)

    details = sub.add_parser("update-details")
    details.add_argument("--sheet", required=True)
    details.add_argument("--report", required=True)

    plan = sub.add_parser("plan-specimens")
    plan.add_argument("--plan", required=True)

    apply_specimens = sub.add_parser("apply-specimens")
    apply_specimens.add_argument("--plan", required=True)
    apply_specimens.add_argument("--pool-results", default="")
    apply_specimens.add_argument("--call-dir", required=True)

    plan_pool = sub.add_parser("plan-pool")
    plan_pool.add_argument("--plan", required=True)

    apply_pool = sub.add_parser("apply-pool")
    apply_pool.add_argument("--plan", required=True)
    apply_pool.add_argument("--pool-results", required=True)

    export = sub.add_parser("export-pmo")
    export.add_argument("--specimens", required=True, help="TSV with a specimen_id column, or a text file of ids.")
    export.add_argument("--panel-name", default="ampseq")
    export.add_argument("--output", required=True)
    export.add_argument("--call-table", required=True)
    export.add_argument("--work-dir", default="export_work")

    controls = sub.add_parser("cross-run")
    controls.add_argument("--output", required=True)

    prepare = sub.add_parser("prepare-pool")
    prepare.add_argument("--manifest", required=True)
    prepare.add_argument("--out-dir", required=True)

    args = parser.parse_args(argv)
    if args.command == "prepare-pool":
        return _prepare_pool(None, args)
    workspace = open_workspace(args.workspace_namespace, args.workspace_name, args.tables_dir)
    handlers = {
        "register": _register,
        "check": _check,
        "update-details": _details,
        "plan-specimens": _plan_specimens,
        "apply-specimens": _apply_specimens,
        "plan-pool": _plan_pool,
        "apply-pool": _apply_pool,
        "export-pmo": _export,
        "cross-run": _cross_run,
        "prepare-pool": _prepare_pool,
    }
    try:
        return handlers[args.command](workspace, args)
    except (RegisterRefusal, SpecimenUpdateRefusal, ValueError) as exc:
        print(exc, file=sys.stderr)
        if hasattr(exc, "report"):
            _write_report(args.report, exc.report)
        if hasattr(exc, "problems"):
            Path(args.report).write_text("\n".join(exc.problems) + "\n")
        return 1


def _register(workspace, args) -> int:
    try:
        fastq_table = read_tsv(args.fastq_table) if args.fastq_table else discover_fastq_table(workspace, args.run_id)
        planned = plan_registration(
            run_id=args.run_id,
            fastq_table=fastq_table,
            manifest=read_tsv(args.manifest),
            existing_run_ids=set(workspace.indexed("sequencing_run")),
            existing_specimen_ids=set(workspace.indexed("specimen")),
            data_type=args.data_type,
        )
    except RegisterRefusal as exc:
        _write_report(args.report, exc.report)
        print(exc, file=sys.stderr)
        return 1
    workspace.upsert("specimen", planned["specimen"])
    workspace.upsert("library_sample", planned["library_sample"])
    workspace.upsert("sequencing_run", planned["sequencing_run"])
    if not args.skip_library_set:
        member_ids = [row["library_sample_id"] for row in planned["library_sample"]]
        workspace.import_membership(terra_name(args.run_id), "library_sample", member_ids)
    _write_report(args.report, planned["report"])
    return 0


def _check(workspace, args) -> int:
    result = check_run(
        run_id=args.run_id,
        library_samples=workspace.rows("library_sample"),
        specimens=workspace.indexed("specimen"),
        sequencing_run=workspace.indexed("sequencing_run").get(args.run_id),
    )
    lines = [f"BLOCK\t{item}" for item in result["blocking"]] + [f"WARN\t{item}" for item in result["warnings"]]
    Path(args.report).write_text("\n".join(lines) + ("\n" if lines else ""))
    if result["blocking"]:
        print("\n".join(result["blocking"]), file=sys.stderr)
        return 1
    return 0


def _details(workspace, args) -> int:
    try:
        updates = plan_specimen_updates(read_tsv(args.sheet), workspace.indexed("specimen"))
    except SpecimenUpdateRefusal as exc:
        Path(args.report).write_text("\n".join(exc.problems) + "\n")
        print(exc, file=sys.stderr)
        return 1
    workspace.upsert("specimen", updates)
    Path(args.report).write_text(f"Updated {len(updates)} specimen row(s).\n")
    return 0


def _plan_specimens(workspace, args) -> int:
    decisions = plan_specimen_status(
        workspace.rows("specimen"),
        workspace.rows("library_sample"),
        workspace.indexed("sequencing_run"),
    )
    runs = workspace.indexed("sequencing_run")
    payload = []
    for decision in decisions:
        item = {
            "specimen_id": decision["specimen_id"],
            "action": decision["action"],
            "detail": decision["detail"],
            "call_source": decision.get("call_source", ""),
        }
        if decision["action"] == "pool":
            item["manifest"] = pool_manifest(decision, runs)
        if decision["action"] == "single":
            row = decision["library_samples"][0]
            run = runs[row["sequencing_run_id"]]
            item["sample_name"] = row["library_sample_name"]
            item["allele_data"] = run.get("allele_data", "")
        payload.append(item)
    _write_plan(args.plan, payload)
    return 0


def _load_pool_results(path: str) -> list[dict[str, str]]:
    if not path:
        return []
    text = Path(path).read_text().strip()
    if not text:
        return []
    if text.startswith("["):
        return json.loads(text)
    rows = []
    for line in text.splitlines():
        specimen_id, status, allele_table = line.split("\t", 2)
        rows.append({"specimen_id": specimen_id, "status": status, "allele_table": allele_table})
    return rows


def _apply_specimens(workspace, args) -> int:
    plan = json.loads(Path(args.plan).read_text())
    pool_results = _load_pool_results(args.pool_results)
    pooled = {item["specimen_id"]: item for item in pool_results}
    call_dir = Path(args.call_dir)
    call_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for decision in plan:
        action = decision["action"]
        specimen_id = decision["specimen_id"]
        if action == "blocked":
            continue
        if action == "pending":
            rows.append(status_row(specimen_id, status="pending"))
            continue
        if action == "single":
            columns, allele_rows = _read_maybe_remote(decision["allele_data"], call_dir / f"{specimen_id}.source.tsv")
            kept = filter_allele_rows(allele_rows, {decision["sample_name"]})
            if "specimen_id" not in columns:
                columns = [*columns, "specimen_id"]
            for row in kept:
                row["specimen_id"] = specimen_id
            destination = call_dir / f"{specimen_id}.allele_table.tsv"
            write_allele_table(destination, columns, kept)
            rows.append(
                status_row(
                    specimen_id,
                    status="pass",
                    call_source=decision["call_source"],
                    call_source_kind="library_sample",
                    call_table=_stored_uri(str(destination)),
                )
            )
            continue
        if action == "pool":
            result = pooled.get(specimen_id)
            if result is None:
                raise ValueError(f"No pool score for {specimen_id}.")
            if result["status"] != "pass":
                rows.append(status_row(specimen_id, status="pending"))
                continue
            rows.append(
                status_row(
                    specimen_id,
                    status="pass",
                    call_source=decision["call_source"],
                    call_source_kind="pool",
                    call_table=_stored_uri(result["allele_table"]),
                )
            )
    workspace.upsert("specimen", rows)
    return 0


def _plan_pool(workspace, args) -> int:
    plans = ticked_pools(
        workspace.indexed("specimen"),
        workspace.rows("library_sample"),
        workspace.indexed("sequencing_run"),
    )
    runs = workspace.indexed("sequencing_run")
    payload = []
    for decision in plans:
        item = {
            "specimen_id": decision["specimen_id"],
            "action": decision["action"],
            "detail": decision["detail"],
            "call_source": decision.get("call_source", ""),
        }
        if decision["action"] == "pool":
            item["manifest"] = pool_manifest(decision, runs)
        payload.append(item)
    _write_plan(args.plan, payload)
    for item in payload:
        if item["action"] == "blocked":
            print(f"{item['specimen_id']}: {item['detail']}", file=sys.stderr)
    return 0


def _apply_pool(workspace, args) -> int:
    plan = {item["specimen_id"]: item for item in json.loads(Path(args.plan).read_text())}
    rows = []
    for result in _load_pool_results(args.pool_results):
        decision = plan[result["specimen_id"]]
        if result["status"] == "pass":
            rows.append(
                status_row(
                    result["specimen_id"],
                    status="pass",
                    call_source=decision["call_source"],
                    call_source_kind="pool",
                    call_table=_stored_uri(result["allele_table"]),
                )
            )
        else:
            rows.append(status_row(result["specimen_id"], status="pending"))
    workspace.upsert("specimen", rows)
    return 0


def _export(workspace, args) -> int:
    specimen_ids = _specimen_ids(args.specimens)
    specimens = workspace.indexed("specimen")
    chosen = specimens_for_export(specimen_ids, specimens)
    libraries = real_library_samples(
        {row["specimen_id"] for row in chosen},
        workspace.rows("library_sample"),
        workspace.indexed("sequencing_run"),
        specimens,
    )
    if not libraries:
        raise ValueError("No real library samples to export for the selected specimens.")
    runs = workspace.indexed("sequencing_run")
    by_run = group_libraries_by_run(libraries)
    work = Path(args.work_dir)
    work.mkdir(parents=True, exist_ok=True)
    mhap_by_run = {}
    panel_frame = None
    for run_id, run_libraries in by_run.items():
        run = runs[run_id]
        allele_path = download(run["allele_data"], work / f"{run_id}.allele_data.txt")
        columns, allele_rows = read_allele_table(allele_path)
        names = {row["library_sample_name"] for row in run_libraries}
        kept = filter_allele_rows(allele_rows, names)
        if not kept:
            raise ValueError(f"Run {run_id} allele table has none of the selected library samples.")
        mhap_by_run[run_id] = mhap_table_from_allele_rows(kept, run_id)
        if panel_frame is None:
            info_path = download(run["amplicon_info"], work / f"{run_id}.amplicon_info.tsv")
            panel_frame = _read_frame(info_path)
        del columns
    assemble_pmo(
        mhap_by_run=mhap_by_run,
        panel_table=panel_frame,
        panel_name=args.panel_name,
        specimens=chosen,
        libraries=libraries,
        output_path=args.output,
    )
    _write_call_tables(chosen, args.call_table, work)
    return 0


def _prepare_pool(workspace, args) -> int:
    manifest = json.loads(Path(args.manifest).read_text())
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    key_rows = ["specimen_id\tresults_dir\tsample_name"]
    for library in manifest["libraries"]:
        results_name = library["results_name"]
        results_dir = out / results_name
        (results_dir / "panel_information").mkdir(parents=True, exist_ok=True)
        download(library["allele_data"], results_dir / "allele_data.txt")
        download(library["amplicon_coverage"], results_dir / "amplicon_coverage.txt")
        download(library["sample_coverage"], results_dir / "sample_coverage.txt")
        download(library["amplicon_info"], results_dir / "panel_information" / "amplicon_info.tsv")
        key_rows.append(f"{manifest['specimen_id']}\t{results_name}\t{library['sample_name']}")
    (out / "library_key.tsv").write_text("\n".join(key_rows) + "\n")
    (out / "specimen_id.txt").write_text(manifest["specimen_id"] + "\n")
    return 0


def _cross_run(workspace, args) -> int:
    page = render_control_page(workspace.rows("control_hit"), workspace.rows("sequencing_run"))
    Path(args.output).write_text(page)
    return 0


def _write_call_tables(specimens: list[dict[str, str]], destination: str, work: Path) -> None:
    frames = []
    columns: list[str] = []
    for row in specimens:
        path = download(row["call_table"], work / f"{row['specimen_id']}.call_table.tsv")
        these_columns, these_rows = read_allele_table(path)
        for column in these_columns:
            if column not in columns:
                columns.append(column)
        if "specimen_id" not in columns:
            columns.append("specimen_id")
        for allele in these_rows:
            allele.setdefault("specimen_id", row["specimen_id"])
        frames.extend(these_rows)
    write_allele_table(destination, columns, frames)


def _read_frame(path: Path):
    import pandas as pd

    return pd.read_csv(path, sep="\t")


def _read_maybe_remote(uri: str, destination: Path):
    path = download(uri, destination)
    return read_allele_table(path)


def _specimen_ids(path: str) -> list[str]:
    file_path = Path(path)
    text = file_path.read_text()
    if "\t" in text.splitlines()[0] or text.startswith("specimen_id"):
        return [row["specimen_id"] for row in read_tsv(file_path) if row.get("specimen_id")]
    return [line.strip() for line in text.splitlines() if line.strip()]


def _stored_uri(path: str) -> str:
    if not path:
        return ""
    return gcs_uri_for_local_file(path) or path


def _write_plan(path: str, payload: list[dict]) -> None:
    destination = Path(path)
    destination.write_text(json.dumps(payload, indent=2) + "\n")
    pool_dir = destination.parent / "pools"
    pool_dir.mkdir(exist_ok=True)
    for old in pool_dir.glob("*.json"):
        old.unlink()
    for item in payload:
        if item["action"] != "pool":
            continue
        (pool_dir / f"{item['specimen_id']}.json").write_text(json.dumps(item["manifest"], indent=2) + "\n")


def _write_report(path: str, rows: list[dict[str, str]]) -> None:
    columns = ["name", "side", "status", "specimen_id", "detail"]
    with Path(path).open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, delimiter="\t", lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in columns})


if __name__ == "__main__":
    raise SystemExit(main())
