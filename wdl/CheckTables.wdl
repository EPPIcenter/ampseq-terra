version 1.0

workflow CheckTables {
    input {
        String sequencing_run_id
        String workspace_namespace
        String workspace_name
        String docker_image = "ghcr.io/eppicenter/ampseq-terra:terra-prototype"
    }

    call check {
        input:
            sequencing_run_id = sequencing_run_id,
            workspace_namespace = workspace_namespace,
            workspace_name = workspace_name,
            docker_image = docker_image,
    }

    output {
        File report = check.report
    }
}

task check {
    input {
        String sequencing_run_id
        String workspace_namespace
        String workspace_name
        String docker_image
    }

    command <<<
        set -euo pipefail
        python -m ampseq_terra.cli \
            --workspace-namespace "~{workspace_namespace}" \
            --workspace-name "~{workspace_name}" \
            check \
            --run-id "~{sequencing_run_id}" \
            --report check_report.tsv
    >>>

    output {
        File report = "check_report.tsv"
    }

    runtime {
        docker: docker_image
        cpu: 1
        memory: "2 GiB"
        disks: "local-disk 10 HDD"
    }
}
