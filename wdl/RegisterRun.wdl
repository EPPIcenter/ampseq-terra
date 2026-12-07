version 1.0
import "get_terra_env_info.wdl" as TerraEnv

# One data-uploader collection = one sequencing run.
# Name the collection exactly as the run id, upload that run's FASTQs, autogenerate
# the table, then launch this workflow with no root entity.
# Required inputs for the lab user: run_id and the QC manifest.
workflow RegisterRun {
    input {
        String run_id
        File manifest
        String? workspace_namespace
        String? workspace_name
        String data_type = "illumina_amp"
        String docker_image = "ghcr.io/eppicenter/ampseq-terra:terra-prototype"
    }

    if (!defined(workspace_namespace) || !defined(workspace_name)) {
        call TerraEnv.get_terra_env_info as detect_workspace {
            input:
                namespace = workspace_namespace,
                workspace = workspace_name,
        }
    }

    call register {
        input:
            run_id = run_id,
            manifest = manifest,
            workspace_namespace = select_first([workspace_namespace, detect_workspace.workspace_namespace]),
            workspace_name = select_first([workspace_name, detect_workspace.workspace_name]),
            data_type = data_type,
            docker_image = docker_image,
    }

    output {
        File match_report = register.match_report
        String registered_run_id = register.registered_run_id
    }
}

task register {
    input {
        String run_id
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
            --manifest "~{manifest}" \
            --data-type "~{data_type}" \
            --report match_report.tsv
        printf '%s\n' "~{run_id}" > run_id.txt
    >>>

    output {
        File match_report = "match_report.tsv"
        String registered_run_id = read_string("run_id.txt")
    }

    runtime {
        docker: docker_image
        cpu: 1
        memory: "2 GiB"
        disks: "local-disk 20 HDD"
    }
}
