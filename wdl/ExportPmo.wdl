version 1.0
import "get_terra_env_info.wdl" as TerraEnv

workflow ExportPmo {
    input {
        File specimen_ids
        String? workspace_namespace
        String? workspace_name
        String panel_name = "ampseq"
        String docker_image = "ghcr.io/eppicenter/ampseq-terra:terra-prototype"
    }

    if (!defined(workspace_namespace) || !defined(workspace_name)) {
        call TerraEnv.get_terra_env_info as detect_workspace {
            input:
                namespace = workspace_namespace,
                workspace = workspace_name,
        }
    }

    call export_pmo {
        input:
            specimen_ids = specimen_ids,
            workspace_namespace = select_first([workspace_namespace, detect_workspace.workspace_namespace]),
            workspace_name = select_first([workspace_name, detect_workspace.workspace_name]),
            panel_name = panel_name,
            docker_image = docker_image,
    }

    output {
        File pmo = export_pmo.pmo
        File specimen_call_table = export_pmo.specimen_call_table
    }
}

task export_pmo {
    input {
        File specimen_ids
        String workspace_namespace
        String workspace_name
        String panel_name
        String docker_image
    }

    command <<<
        set -euo pipefail
        python -m ampseq_terra.cli \
            --workspace-namespace "~{workspace_namespace}" \
            --workspace-name "~{workspace_name}" \
            export-pmo \
            --specimens "~{specimen_ids}" \
            --panel-name "~{panel_name}" \
            --output export.pmo.json \
            --call-table specimen_call_table.tsv \
            --work-dir work
    >>>

    output {
        File pmo = "export.pmo.json"
        File specimen_call_table = "specimen_call_table.tsv"
    }

    runtime {
        docker: docker_image
        cpu: 2
        memory: "8 GiB"
        disks: "local-disk 50 HDD"
    }
}
