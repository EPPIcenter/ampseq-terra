version 1.0
import "get_terra_env_info.wdl" as TerraEnv

workflow UpdateSpecimenDetails {
    input {
        File specimen_sheet
        String? workspace_namespace
        String? workspace_name
        String docker_image = "ghcr.io/eppicenter/ampseq-terra:terra-prototype"
    }

    if (!defined(workspace_namespace) || !defined(workspace_name)) {
        call TerraEnv.get_terra_env_info as detect_workspace {
            input:
                namespace = workspace_namespace,
                workspace = workspace_name,
        }
    }

    call update {
        input:
            specimen_sheet = specimen_sheet,
            workspace_namespace = select_first([workspace_namespace, detect_workspace.workspace_namespace]),
            workspace_name = select_first([workspace_name, detect_workspace.workspace_name]),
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
