import csv
import json
import tempfile
import unittest
from pathlib import Path

from ampseq_terra.check import check_run
from ampseq_terra.cli import main
from ampseq_terra.controls import recurring_negative_targets, runs_awaiting_review
from ampseq_terra.export_pmo import library_metadata, real_library_samples, specimen_metadata
from ampseq_terra.names import library_sample_id, sample_name_from_fastq
from ampseq_terra.pool import ticked_pools
from ampseq_terra.discover import membership_tsv, pair_upload_fastqs
from ampseq_terra.register import RegisterRefusal, fastq_table_from_arrays, plan_registration
from ampseq_terra.specimen_details import SpecimenUpdateRefusal, plan_specimen_updates
from ampseq_terra.specimens import plan_specimen_status


def manifest_row(name, sample_type="sample", specimen_id=""):
    return {
        "sample_name": name,
        "SampleType": sample_type,
        "Batch": "1",
        "Column": "1",
        "Row": "A",
        "Parasitemia": "",
        "specimen_id": specimen_id,
    }


def fastq_row(name):
    return {
        "sample_id": f"{name}_S1_L001",
        "read1": f"gs://bucket/{name}_S1_L001_R1_001.fastq.gz",
        "read2": f"gs://bucket/{name}_S1_L001_R2_001.fastq.gz",
    }


class NamesTest(unittest.TestCase):
    def test_illumina_suffix(self):
        self.assertEqual(sample_name_from_fastq("SP1_S1_L001_R1_001.fastq.gz"), "SP1")
        self.assertEqual(sample_name_from_fastq("SP1_S12"), "SP1")
        self.assertEqual(library_sample_id("runA", "SP1"), "runA_SP1")


class RegisterTest(unittest.TestCase):
    def test_blank_specimen_id_uses_sample_name_and_run_is_pending(self):
        planned = plan_registration(
            run_id="runA",
            fastq_table=[fastq_row("SP1"), fastq_row("NEG")],
            manifest=[manifest_row("SP1"), manifest_row("NEG", "negative")],
            existing_run_ids=set(),
            existing_specimen_ids=set(),
        )
        self.assertEqual(planned["sequencing_run"][0]["run_decision"], "pending")
        self.assertEqual(planned["specimen"][0]["specimen_id"], "SP1")
        self.assertEqual(planned["library_sample"][0]["library_sample_id"], "runA_SP1")
        self.assertEqual(planned["library_sample"][0]["use_in_pool"], "false")

    def test_existing_specimen_is_not_rewritten(self):
        planned = plan_registration(
            run_id="runB",
            fastq_table=[fastq_row("SP1")],
            manifest=[manifest_row("SP1", specimen_id="SP1")],
            existing_run_ids=set(),
            existing_specimen_ids={"SP1"},
        )
        self.assertEqual(planned["specimen"], [])
        self.assertEqual(planned["report"][0]["status"], "existing_specimen")

    def test_mismatch_writes_no_rows(self):
        with self.assertRaises(RegisterRefusal):
            plan_registration(
                run_id="runA",
                fastq_table=[fastq_row("SP1")],
                manifest=[manifest_row("OTHER")],
                existing_run_ids=set(),
                existing_specimen_ids=set(),
            )

    def test_existing_run_is_refused(self):
        with self.assertRaises(RegisterRefusal) as caught:
            plan_registration(
                run_id="runA",
                fastq_table=[fastq_row("SP1")],
                manifest=[manifest_row("SP1")],
                existing_run_ids={"runA"},
                existing_specimen_ids=set(),
            )
        self.assertEqual(caught.exception.report[0]["status"], "exists")

    def test_sample_set_arrays_build_fastq_table(self):
        table = fastq_table_from_arrays(
            ["SP1_S1_L001", "NEG_S2_L001"],
            ["gs://bucket/SP1_S1_L001_R1_001.fastq.gz", "gs://bucket/NEG_S2_L001_R1_001.fastq.gz"],
            ["gs://bucket/SP1_S1_L001_R2_001.fastq.gz", "gs://bucket/NEG_S2_L001_R2_001.fastq.gz"],
        )
        planned = plan_registration(
            run_id="runA",
            fastq_table=table,
            manifest=[manifest_row("SP1"), manifest_row("NEG", "negative")],
            existing_run_ids=set(),
            existing_specimen_ids=set(),
        )
        self.assertEqual(planned["library_sample"][0]["read1"], "gs://bucket/SP1_S1_L001_R1_001.fastq.gz")

    def test_sample_set_array_length_mismatch_is_refused(self):
        with self.assertRaises(RegisterRefusal) as caught:
            fastq_table_from_arrays(["SP1"], ["gs://a"], ["gs://b", "gs://c"])
        self.assertEqual(caught.exception.report[0]["status"], "invalid")

    def test_upload_prefix_pairs_r1_r2(self):
        pairs = pair_upload_fastqs(
            [
                "uploads/runA/SP1_S1_L001_R1_001.fastq.gz",
                "uploads/runA/SP1_S1_L001_R2_001.fastq.gz",
                "uploads/runA/NEG_S2_L001_R1_001.fastq.gz",
                "uploads/runA/NEG_S2_L001_R2_001.fastq.gz",
            ],
            prefix="uploads/runA/",
            bucket="fc-bucket",
        )
        self.assertEqual(len(pairs), 2)
        self.assertEqual(pairs[0]["read1"], "gs://fc-bucket/uploads/runA/NEG_S2_L001_R1_001.fastq.gz")

    def test_membership_tsv_format(self):
        text = membership_tsv("runA", "library_sample", ["runA_SP1", "runA_NEG"])
        self.assertTrue(text.startswith("membership:library_sample_set_id\tlibrary_sample\n"))
        self.assertIn("runA\trunA_SP1", text)


class CheckTest(unittest.TestCase):
    def test_missing_negative_does_not_block(self):
        result = check_run(
            run_id="runA",
            library_samples=[
                {
                    "library_sample_id": "runA_SP1",
                    "specimen_id": "SP1",
                    "sequencing_run_id": "runA",
                    "library_sample_name": "SP1",
                    "read1": "gs://b/SP1_S1_L001_R1_001.fastq.gz",
                    "read2": "gs://b/SP1_R2.fastq.gz",
                    "sample_type": "sample",
                }
            ],
            specimens={"SP1": {"specimen_id": "SP1", "specimen_qc_status": "pending", "exclude_from_analysis": "false"}},
            sequencing_run={"sequencing_run_id": "runA", "run_decision": "pending"},
        )
        self.assertEqual(result["blocking"], [])
        self.assertEqual(len(result["warnings"]), 1)

    def test_illegal_run_decision_blocks(self):
        result = check_run(
            run_id="runA",
            library_samples=[],
            specimens={},
            sequencing_run={"sequencing_run_id": "runA", "run_decision": "Failed"},
        )
        self.assertTrue(any("run_decision" in item for item in result["blocking"]))


class DetailsTest(unittest.TestCase):
    def test_blank_cells_are_not_written(self):
        updates = plan_specimen_updates(
            [{"specimen_id": "SP1", "collection_country": "UGA", "collection_date": ""}],
            {"SP1": {"specimen_id": "SP1", "collection_country": "KEN", "collection_date": "2024-01-01"}},
        )
        self.assertEqual(updates, [{"specimen_id": "SP1", "collection_country": "UGA"}])

    def test_unknown_specimen_writes_nothing(self):
        with self.assertRaises(SpecimenUpdateRefusal):
            plan_specimen_updates([{"specimen_id": "MISSING", "collection_country": "UGA"}], {})


class SpecimenStatusTest(unittest.TestCase):
    def setUp(self):
        self.runs = {
            "runA": {
                "sequencing_run_id": "runA",
                "run_decision": "pass",
                "allele_data": "gs://b/a.txt",
                "amplicon_coverage": "gs://b/ac.txt",
                "sample_coverage": "gs://b/sc.txt",
                "amplicon_info": "gs://b/info.tsv",
            },
            "runB": {
                "sequencing_run_id": "runB",
                "run_decision": "pass",
                "allele_data": "gs://b/b.txt",
                "amplicon_coverage": "gs://b/bc.txt",
                "sample_coverage": "gs://b/sbc.txt",
                "amplicon_info": "gs://b/info.tsv",
            },
            "runPending": {"sequencing_run_id": "runPending", "run_decision": "pending"},
            "runFail": {"sequencing_run_id": "runFail", "run_decision": "fail"},
        }

    def library(self, run, name, status, sample_type="sample", specimen=None):
        return {
            "library_sample_id": library_sample_id(run, name),
            "specimen_id": specimen or name,
            "sequencing_run_id": run,
            "library_sample_name": name,
            "sample_type": sample_type,
            "Library_sample_qc_status": status,
            "use_in_pool": "false",
        }

    def test_one_passing_library_on_a_passed_run(self):
        decisions = plan_specimen_status(
            [{"specimen_id": "SP1", "exclude_from_analysis": "false"}],
            [self.library("runA", "SP1", "pass"), self.library("runA", "SP1b", "repool", specimen="SP1")],
            self.runs,
        )
        self.assertEqual(decisions[0]["action"], "single")
        self.assertEqual(decisions[0]["call_source"], "runA_SP1")

    def test_two_passing_libraries_are_pooled_and_repool_is_left_out(self):
        decisions = plan_specimen_status(
            [{"specimen_id": "SP1", "exclude_from_analysis": "false"}],
            [
                self.library("runA", "SP1", "pass"),
                self.library("runB", "SP1", "pass"),
                self.library("runA", "SP1redo", "reprep", specimen="SP1"),
            ],
            self.runs,
        )
        self.assertEqual(decisions[0]["action"], "pool")
        self.assertEqual(len(decisions[0]["library_samples"]), 2)

    def test_pending_and_failed_runs_do_not_count(self):
        decisions = plan_specimen_status(
            [{"specimen_id": "SP1", "exclude_from_analysis": "false"}],
            [self.library("runPending", "SP1", "pass"), self.library("runFail", "SP1b", "pass", specimen="SP1")],
            self.runs,
        )
        self.assertEqual(decisions[0]["action"], "pending")


class PoolTest(unittest.TestCase):
    def test_ticked_repool_samples_on_a_pending_specimen(self):
        specimens = {"SP1": {"specimen_id": "SP1", "specimen_qc_status": "pending", "exclude_from_analysis": "false"}}
        runs = {
            "runA": _results_run("runA"),
            "runB": _results_run("runB"),
        }
        libraries = [
            _ticked("runA", "SP1", "repool"),
            _ticked("runB", "SP1", "reprep"),
        ]
        plans = ticked_pools(specimens, libraries, runs)
        self.assertEqual(plans[0]["action"], "pool")

    def test_two_specimens_stay_separate(self):
        specimens = {
            "SP1": {"specimen_id": "SP1", "specimen_qc_status": "pending", "exclude_from_analysis": "false"},
            "SP2": {"specimen_id": "SP2", "specimen_qc_status": "pending", "exclude_from_analysis": "false"},
        }
        runs = {"runA": _results_run("runA"), "runB": _results_run("runB")}
        libraries = [_ticked("runA", "SP1", "repool"), _ticked("runB", "SP2", "repool")]
        plans = ticked_pools(specimens, libraries, runs)
        self.assertEqual({item["action"] for item in plans}, {"blocked"})


class ExportMetadataTest(unittest.TestCase):
    def test_blank_metadata_is_omitted_and_pool_keeps_real_libraries(self):
        specimen = {
            "specimen_id": "SP1",
            "collection_country": "UGA",
            "collection_date": "",
            "call_source_kind": "pool",
            "call_source": "pool_SP1",
            "specimen_qc_status": "pass",
        }
        self.assertEqual(specimen_metadata(specimen), {"specimen_name": "SP1", "collection_country": "UGA"})
        libraries = [
            {
                "library_sample_id": "runA_SP1",
                "library_sample_name": "SP1a",
                "specimen_id": "SP1",
                "sequencing_run_id": "runA",
                "sample_type": "sample",
                "Library_sample_qc_status": "repool",
                "use_in_pool": "true",
            },
            {
                "library_sample_id": "runA_NEG",
                "library_sample_name": "NEG",
                "specimen_id": "NEG",
                "sequencing_run_id": "runA",
                "sample_type": "negative",
                "Library_sample_qc_status": "pass",
                "use_in_pool": "false",
            },
        ]
        runs = {"runA": {"run_decision": "pass"}}
        selected = real_library_samples({"SP1"}, libraries, runs, {"SP1": specimen})
        self.assertEqual([row["library_sample_name"] for row in selected], ["SP1a"])
        meta = library_metadata(selected[0], "ampseq")
        self.assertEqual(meta["library_sample_name"], "SP1a")
        self.assertNotIn("parasitemia", meta)


class ControlsTest(unittest.TestCase):
    def test_recurring_negative_target_and_pending_run(self):
        hits = [
            {"hit_type": "contamination", "target": "crt", "sequencing_run": "runA"},
            {"hit_type": "contamination", "target": "crt", "sequencing_run": "runB"},
            {"hit_type": "polyclonality", "target": "dhfr", "sequencing_run": "runA"},
        ]
        self.assertEqual(recurring_negative_targets(hits)[0]["target"], "crt")
        waiting = runs_awaiting_review(
            [
                {"sequencing_run_id": "runC", "run_decision": "pending", "batch_summary": ""},
                {"sequencing_run_id": "runD", "run_decision": "pass", "batch_summary": "1: CheckManually"},
            ]
        )
        self.assertEqual([row["sequencing_run_id"] for row in waiting], ["runC", "runD"])


class RegisterCommandTest(unittest.TestCase):
    def test_command_discovers_upload_table_and_writes_library_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tables = root / "tables"
            tables.mkdir()
            _write_tsv(
                tables / "runA.tsv",
                ["entity:runA_id", "sample_id", "read1", "read2"],
                [
                    [
                        "SP1_S1_L001",
                        "SP1_S1_L001",
                        "gs://b/SP1_S1_L001_R1_001.fastq.gz",
                        "gs://b/SP1_S1_L001_R2_001.fastq.gz",
                    ]
                ],
            )
            _write_tsv(
                root / "manifest.tsv",
                ["sample_name", "SampleType", "Batch", "Column", "Row", "Parasitemia", "specimen_id"],
                [["SP1", "sample", "1", "1", "A", "", ""]],
            )
            code = main(
                [
                    "--tables-dir",
                    str(tables),
                    "register",
                    "--run-id",
                    "runA",
                    "--manifest",
                    str(root / "manifest.tsv"),
                    "--report",
                    str(root / "report.tsv"),
                ]
            )
            self.assertEqual(code, 0)
            self.assertIn("run_decision", (tables / "sequencing_run.tsv").read_text())
            self.assertIn("runA_SP1", (tables / "library_sample_set.membership.tsv").read_text())
            again = main(
                [
                    "--tables-dir",
                    str(tables),
                    "register",
                    "--run-id",
                    "runA",
                    "--manifest",
                    str(root / "manifest.tsv"),
                    "--report",
                    str(root / "report2.tsv"),
                ]
            )
            self.assertEqual(again, 1)
            self.assertIn("exists", (root / "report2.tsv").read_text())


def _results_run(run_id):
    return {
        "sequencing_run_id": run_id,
        "run_decision": "pass",
        "allele_data": f"gs://b/{run_id}.txt",
        "amplicon_coverage": f"gs://b/{run_id}.cov.txt",
        "sample_coverage": f"gs://b/{run_id}.sample.txt",
        "amplicon_info": "gs://b/info.tsv",
    }


def _ticked(run, specimen, status):
    return {
        "library_sample_id": library_sample_id(run, specimen),
        "specimen_id": specimen,
        "sequencing_run_id": run,
        "library_sample_name": specimen,
        "sample_type": "sample",
        "Library_sample_qc_status": status,
        "use_in_pool": "true",
    }


def _write_tsv(path, columns, rows):
    with Path(path).open("w", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(columns)
        writer.writerows(rows)


if __name__ == "__main__":
    unittest.main()
