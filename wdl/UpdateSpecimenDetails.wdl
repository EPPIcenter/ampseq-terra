version 1.0

workflow UpdateSpecimenDetails {
    input {
        File specimen_sheet
        String workspace_namespace
        String workspace_name
        String docker_image = "ghcr.io/eppicenter/ampseq-terra:terra-prototype"
    }

    call update {
        input:
            specimen_sheet = specimen_sheet,
            workspace_namespace = workspace_namespace,
            workspace_name = workspace_name,
            docker_image = docker_image,
    }

    output {
        File report = update.report
    }
}

task update {
    input {
        File specimen_sheet
        String workspace_namespace
        String workspace_name
        String docker_image
    }

    command <<<
        set -euo pipefail
        python -m ampseq_terra.cli \
            --workspace-namespace "~{workspace_namespace}" \
            --workspace-name "~{workspace_name}" \
            update-details \
            --sheet "~{specimen_sheet}" \
            --report update_report.txt
    >>>

    output {
        File report = "update_report.txt"
    }

    runtime {
        docker: docker_image
        cpu: 1
        memory: "2 GiB"
        disks: "local-disk 10 HDD"
    }
}
