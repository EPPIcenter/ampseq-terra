version 1.0
import "get_terra_env_info.wdl" as TerraEnv

workflow CheckTables {
    input {
        String sequencing_run_id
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

    call check {
        input:
            sequencing_run_id = sequencing_run_id,
            workspace_namespace = select_first([workspace_namespace, detect_workspace.workspace_namespace]),
            workspace_name = select_first([workspace_name, detect_workspace.workspace_name]),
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
