#!/usr/bin/env Rscript

# Score one specimen from a directory laid out by `prepare-pool`.
# The directory contains library_key.tsv, specimen_id.txt, and one Mad4hatter
# results directory per sequencing run.

args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 1) {
  stop("Usage: score_pool.R RESULTS_ROOT")
}

root <- normalizePath(args[[1]], mustWork = TRUE)
key <- utils::read.delim(file.path(root, "library_key.tsv"), stringsAsFactors = FALSE)
specimen_id <- readLines(file.path(root, "specimen_id.txt"), n = 1, warn = FALSE)
dirs <- unique(key$results_dir)
paths <- normalizePath(file.path(root, dirs), mustWork = TRUE)
names(paths) <- dirs

result <- ampseqQC::score_pooled_specimen(
  results_dirs = paths,
  library_key = key,
  specimen_id = specimen_id
)

writeLines(result$status, file.path(root, "status.txt"))
utils::write.table(
  result$allele_table,
  file.path(root, "allele_table.tsv"),
  sep = "\t",
  quote = FALSE,
  row.names = FALSE
)
