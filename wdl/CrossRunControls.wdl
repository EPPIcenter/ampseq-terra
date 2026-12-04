version 1.0

workflow CrossRunControls {
    input {
        String workspace_namespace
        String workspace_name
        String docker_image = "ghcr.io/eppicenter/ampseq-terra:terra-prototype"
    }

    call page {
        input:
            workspace_namespace = workspace_namespace,
            workspace_name = workspace_name,
            docker_image = docker_image,
    }

    output {
        File html = page.html
    }
}

task page {
    input {
        String workspace_namespace
        String workspace_name
        String docker_image
    }

    command <<<
        set -euo pipefail
        python -m ampseq_terra.cli \
            --workspace-namespace "~{workspace_namespace}" \
            --workspace-name "~{workspace_name}" \
            cross-run \
            --output cross_run_controls.html
    >>>

    output {
        File html = "cross_run_controls.html"
    }

    runtime {
        docker: docker_image
        cpu: 1
        memory: "2 GiB"
        disks: "local-disk 10 HDD"
    }
}
