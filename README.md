# ampseq-terra

Workspace workflows for the Terra ampseq prototype. Calling and single-run QC stay in [mad4hatter-wdl](https://github.com/EPPIcenter/mad4hatter-wdl). Summing reads and scoring that sum stays in [ampseq-qc](https://github.com/EPPIcenter/ampseq-qc) as `score_pooled_specimen()`.

This branch is `terra-prototype`. `main` stays empty. `.dockstore.yml` on this branch registers the seven workflows with Dockstore as unpublished versions named `terra-prototype`. In Terra, import each one from Dockstore and select that version. Launch with Terra from the Dockstore page if the Terra search does not list an unpublished workflow.

The Python image is `ghcr.io/eppicenter/ampseq-terra:terra-prototype`. GitHub Actions publishes it on push to this branch. It is not tagged `latest`. Scoring tasks use `ghcr.io/eppicenter/ampseq-qc:terra-prototype`.

## Workflows

| Workflow | When the lab runs it |
|---|---|
| `wdl/RegisterRun.wdl` | After the FASTQ uploader creates a `sample_set` named as the run id. Launch from that one set. The run id is `this.sample_set_id`; FASTQs come from `this.samples.sample_id` / `read1` / `read2`. The only file input is the QC manifest. A mismatch or an existing run id writes `match_report.tsv` and does not change the tables. |
| `wdl/CheckTables.wdl` | On the new sequencing run, before Mad4Hatter. A missing negative control is reported and does not block calling. |
| `wdl/UpdateSpecimenDetails.wdl` | When metadata arrives later. Writes only non-blank cells. Does not create specimens and does not change computed QC columns. |
| `wdl/UpdateSpecimens.wdl` | After a person sets `run_decision`. No row selection. One passing library sample on a passed run sets `specimen_qc_status = pass`. Two or more, on two or more runs, are scored with `score_pooled_specimen()`. |
| `wdl/PoolLibrarySamples.wdl` | For a specimen that is still pending. Sums library samples with `use_in_pool = true` when those samples are `repool` or `reprep`. Sets `pass` only if the sum passes. |
| `wdl/ExportPmo.wdl` | For chosen specimens that passed. Builds a PMO from the real library samples, validates it, and writes the specimen call tables beside it. |
| `wdl/CrossRunControls.wdl` | Lists targets that recur in negative controls, and runs still `pending` or `CheckManually`. |

All seven workflows auto-detect `workspace_namespace` and `workspace_name` on Terra. Those inputs stay available as optional overrides for local or unusual runs.

## Tables

Import the TSVs in `tables/` before the first run, in this order: `specimen`, `library_sample`, `sequencing_run`, `control_hit`, `analysis_set`. Each has one `DELETE_ME` row with a value in every column, because Terra drops blank columns and does not keep a table with no rows. Delete that row after a real row exists. `tables/data_dictionary.tsv` copies the allowed values already stored in the workflow image.

`run_decision` is `pending` when Register creates the run. Calling and QC do not change it. `specimen_qc_status` is computed by Update specimens and Pool.

A blank `specimen_id` in the manifest becomes the manifest `sample_name`. The library-sample id is `{run_id}_{sample_name}`. Name the data-uploader collection as the run id so the `sample_set` id matches.

## Tests

```bash
python3 -m unittest discover -s tests
```
