# ampseq-terra

Workspace workflows for the Terra ampseq prototype. Calling and single-run QC stay in [mad4hatter-wdl](https://github.com/EPPIcenter/mad4hatter-wdl). Summing reads and scoring that sum stays in [ampseq-qc](https://github.com/EPPIcenter/ampseq-qc) as `score_pooled_specimen()`.

This branch is `terra-prototype`. `main` stays empty, so there is no Dockstore release. Import these workflow files into the prototype workspace from this branch.

The Python image is `ghcr.io/eppicenter/ampseq-terra:terra-prototype`. GitHub Actions publishes it on push to this branch. It is not tagged `latest`. Scoring tasks use `ghcr.io/eppicenter/ampseq-qc:terra-prototype`.

## Workflows

| Workflow | When the lab runs it |
|---|---|
| `wdl/RegisterRun.wdl` | After the FASTQ uploader creates a paired-end table. Matches it to the manifest and appends `sequencing_run`, `library_sample`, and missing `specimen` rows. A mismatch or an existing run id writes `match_report.tsv` and does not change the tables. |
| `wdl/CheckTables.wdl` | On the new sequencing run, before Mad4Hatter. A missing negative control is reported and does not block calling. |
| `wdl/UpdateSpecimenDetails.wdl` | When metadata arrives later. Writes only non-blank cells. Does not create specimens and does not change computed QC columns. |
| `wdl/UpdateSpecimens.wdl` | After a person sets `run_decision`. No row selection. One passing library sample on a passed run sets `specimen_qc_status = pass`. Two or more, on two or more runs, are scored with `score_pooled_specimen()`. |
| `wdl/PoolLibrarySamples.wdl` | For a specimen that is still pending. Sums library samples with `use_in_pool = true` when those samples are `repool` or `reprep`. Sets `pass` only if the sum passes. |
| `wdl/ExportPmo.wdl` | For chosen specimens that passed. Builds a PMO from the real library samples, validates it, and writes the specimen call tables beside it. |
| `wdl/CrossRunControls.wdl` | Lists targets that recur in negative controls, and runs still `pending` or `CheckManually`. |

## Tables

Import the TSVs in `tables/` before the first run, in this order: `specimen`, `library_sample`, `sequencing_run`, `control_hit`, `analysis_set`, `workspace_settings`. Each of the first five has one `DELETE_ME` row with a value in every column, because Terra drops blank columns and does not keep a table with no rows. Delete that row after a real row exists. `workspace_settings` keeps the row `settings`; replace its `DELETE_ME` cells with this workspace. `tables/data_dictionary.tsv` is the allowed-value list Check tables uses. Terra will not enforce it itself. Upload that file under Data → Files.

`run_decision` is `pending` when Register creates the run. Calling and QC do not change it. `specimen_qc_status` is computed by Update specimens and Pool.

A blank `specimen_id` in the manifest becomes the manifest `sample_name`. The library-sample id is `{run_id}_{sample_name}`.

## Tests

```bash
python3 -m unittest discover -s tests
```
