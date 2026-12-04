version 1.0

workflow RegisterRun {
    input {
        String run_id
        File fastq_table
        File manifest
        String workspace_namespace
        String workspace_name
        String data_type = "illumina_amp"
        String docker_image = "ghcr.io/eppicenter/ampseq-terra:terra-prototype"
    }

    call register {
        input:
            run_id = run_id,
            fastq_table = fastq_table,
            manifest = manifest,
            workspace_namespace = workspace_namespace,
            workspace_name = workspace_name,
            data_type = data_type,
            docker_image = docker_image,
    }

    output {
        File match_report = register.match_report
    }
}

task register {
    input {
        String run_id
        File fastq_table
        File manifest
        String workspace_namespace
        String workspace_name
        String data_type
        String docker_image
    }

    command <<<
        set -euo pipefail
        python -m ampseq_terra.cli \
            --workspace-namespace "~{workspace_namespace}" \
            --workspace-name "~{workspace_name}" \
            register \
            --run-id "~{run_id}" \
            --fastq-table "~{fastq_table}" \
            --manifest "~{manifest}" \
            --data-type "~{data_type}" \
            --report match_report.tsv
    >>>

    output {
        File match_report = "match_report.tsv"
    }

    runtime {
        docker: docker_image
        cpu: 1
        memory: "2 GiB"
        disks: "local-disk 20 HDD"
    }
}
