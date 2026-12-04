version 1.0
import "get_terra_env_info.wdl" as TerraEnv

workflow UpdateSpecimens {
    input {
        String? workspace_namespace
        String? workspace_name
        String docker_image = "ghcr.io/eppicenter/ampseq-terra:terra-prototype"
        String scoring_image = "ghcr.io/eppicenter/ampseq-qc:terra-prototype"
        Int read_threshold = 100
        Float reprep_threshold = 0.5
        Float repool_threshold = 0.75
        Int long_target_threshold = 275
    }

    if (!defined(workspace_namespace) || !defined(workspace_name)) {
        call TerraEnv.get_terra_env_info as detect_workspace {
            input:
                namespace = workspace_namespace,
                workspace = workspace_name,
        }
    }

    call plan_specimens {
        input:
            workspace_namespace = select_first([workspace_namespace, detect_workspace.workspace_namespace]),
            workspace_name = select_first([workspace_name, detect_workspace.workspace_name]),
            docker_image = docker_image,
    }

    scatter (manifest in plan_specimens.pool_manifests) {
        call prepare_pool {
            input:
                manifest = manifest,
                docker_image = docker_image,
        }
        call score_pool {
            input:
                bundle = prepare_pool.bundle,
                scoring_image = scoring_image,
                read_threshold = read_threshold,
                reprep_threshold = reprep_threshold,
                repool_threshold = repool_threshold,
                long_target_threshold = long_target_threshold,
        }
    }

    call apply_specimens {
        input:
            plan = plan_specimens.plan_json,
            specimen_id_list = write_lines(score_pool.specimen_id),
            status_list = write_lines(score_pool.status),
            allele_table_list = write_lines(score_pool.allele_table),
            workspace_namespace = select_first([workspace_namespace, detect_workspace.workspace_namespace]),
            workspace_name = select_first([workspace_name, detect_workspace.workspace_name]),
            docker_image = docker_image,
    }

    output {
        File plan_json = plan_specimens.plan_json
        Array[File] pooled_allele_tables = score_pool.allele_table
        Array[File] specimen_call_tables = apply_specimens.call_tables
    }
}

task plan_specimens {
    input {
        String workspace_namespace
        String workspace_name
        String docker_image
    }

    command <<<
        set -euo pipefail
        mkdir -p pools
        python -m ampseq_terra.cli \
            --workspace-namespace "~{workspace_namespace}" \
            --workspace-name "~{workspace_name}" \
            plan-specimens \
            --plan plan.json
    >>>

    output {
        File plan_json = "plan.json"
        Array[File] pool_manifests = glob("pools/*.json")
    }

    runtime {
        docker: docker_image
        cpu: 1
        memory: "2 GiB"
        disks: "local-disk 10 HDD"
    }
}

task prepare_pool {
    input {
        File manifest
        String docker_image
    }

    command <<<
        set -euo pipefail
        python -m ampseq_terra.cli \
            prepare-pool \
            --manifest "~{manifest}" \
            --out-dir bundle
        tar -C bundle -czf bundle.tar.gz .
    >>>

    output {
        File bundle = "bundle.tar.gz"
    }

    runtime {
        docker: docker_image
        cpu: 1
        memory: "4 GiB"
        disks: "local-disk 50 HDD"
    }
}

task score_pool {
    input {
        File bundle
        String scoring_image
        Int read_threshold
        Float reprep_threshold
        Float repool_threshold
        Int long_target_threshold
    }

    command <<<
        set -euo pipefail
        mkdir -p results
        tar -xzf "~{bundle}" -C results
        cat > score_pool.R << 'EOF'
        args <- commandArgs(trailingOnly = TRUE)
        root <- normalizePath(args[[1]], mustWork = TRUE)
        key <- utils::read.delim(file.path(root, "library_key.tsv"), stringsAsFactors = FALSE)
        specimen_id <- readLines(file.path(root, "specimen_id.txt"), n = 1, warn = FALSE)
        dirs <- unique(key$results_dir)
        paths <- normalizePath(file.path(root, dirs), mustWork = TRUE)
        names(paths) <- dirs
        result <- ampseqQC::score_pooled_specimen(
          results_dirs = paths,
          library_key = key,
          specimen_id = specimen_id,
          read_threshold = ~{read_threshold},
          reprep_threshold = ~{reprep_threshold},
          repool_threshold = ~{repool_threshold},
          long_target_threshold = ~{long_target_threshold}
        )
        writeLines(result$status, "status.txt")
        writeLines(specimen_id, "specimen_id.txt")
        utils::write.table(result$allele_table, "allele_table.tsv", sep = "\t", quote = FALSE, row.names = FALSE)
        EOF
        # The heredoc above is indented because the WDL command is indented.
        # R rejects leading spaces on top-level expressions, so strip them.
        sed -i 's/^        //' score_pool.R
        Rscript score_pool.R results
    >>>

    output {
        String specimen_id = read_string("specimen_id.txt")
        String status = read_string("status.txt")
        File allele_table = "allele_table.tsv"
    }

    runtime {
        docker: scoring_image
        cpu: 2
        memory: "8 GiB"
        disks: "local-disk 50 HDD"
    }
}

task apply_specimens {
    input {
        File plan
        File specimen_id_list
        File status_list
        File allele_table_list
        String workspace_namespace
        String workspace_name
        String docker_image
    }

    command <<<
        set -euo pipefail
        python3 - << 'PY'
        from pathlib import Path
        ids = Path("~{specimen_id_list}").read_text().splitlines()
        statuses = Path("~{status_list}").read_text().splitlines()
        tables = Path("~{allele_table_list}").read_text().splitlines()
        ids = [item for item in ids if item]
        statuses = [item for item in statuses if item]
        tables = [item for item in tables if item]
        if not (len(ids) == len(statuses) == len(tables)):
            raise SystemExit("Pool score outputs are different lengths.")
        rows = ["\t".join(item) for item in zip(ids, statuses, tables)]
        Path("pool_results.tsv").write_text(("\n".join(rows) + "\n") if rows else "")
        PY
        python -m ampseq_terra.cli \
            --workspace-namespace "~{workspace_namespace}" \
            --workspace-name "~{workspace_name}" \
            apply-specimens \
            --plan "~{plan}" \
            --pool-results pool_results.tsv \
            --call-dir call_tables
    >>>

    output {
        Array[File] call_tables = glob("call_tables/*.allele_table.tsv")
    }

    runtime {
        docker: docker_image
        cpu: 1
        memory: "4 GiB"
        disks: "local-disk 50 HDD"
    }
}
