version 1.0
import "get_terra_env_info.wdl" as TerraEnv

# Launch from one sample_set whose id is the run id.
# Name the Terra data-uploader collection as the run id so the set id matches.
# Required saved-config mappings:
#   sample_set_id = this.sample_set_id
#   sample_ids    = this.samples.sample_id
#   read1         = this.samples.read1
#   read2         = this.samples.read2
# The only file the user chooses at launch is the QC manifest.
workflow RegisterRun {
    input {
        String sample_set_id
        Array[String] sample_ids
        Array[String] read1
        Array[String] read2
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
            sample_set_id = sample_set_id,
            sample_ids = sample_ids,
            read1 = read1,
            read2 = read2,
            manifest = manifest,
            workspace_namespace = select_first([workspace_namespace, detect_workspace.workspace_namespace]),
            workspace_name = select_first([workspace_name, detect_workspace.workspace_name]),
            data_type = data_type,
            docker_image = docker_image,
    }

    output {
        File match_report = register.match_report
        String run_id = register.run_id
    }
}

task register {
    input {
        String sample_set_id
        Array[String] sample_ids
        Array[String] read1
        Array[String] read2
        File manifest
        String workspace_namespace
        String workspace_name
        String data_type
        String docker_image
    }

    command <<<
        set -euo pipefail
        python3 - << 'PY'
        from pathlib import Path

        sample_ids = [line for line in Path("~{write_lines(sample_ids)}").read_text().splitlines() if line]
        read1 = [line for line in Path("~{write_lines(read1)}").read_text().splitlines() if line]
        read2 = [line for line in Path("~{write_lines(read2)}").read_text().splitlines() if line]
        if not (len(sample_ids) == len(read1) == len(read2)):
            raise SystemExit(
                "sample_ids, read1, and read2 must be the same length "
                f"(got {len(sample_ids)}, {len(read1)}, {len(read2)})."
            )
        if not sample_ids:
            raise SystemExit("The selected sample_set has no samples.")
        lines = ["sample_id\tread1\tread2"]
        lines.extend(f"{sid}\t{r1}\t{r2}" for sid, r1, r2 in zip(sample_ids, read1, read2))
        Path("fastq_table.tsv").write_text("\n".join(lines) + "\n")
        Path("run_id.txt").write_text("~{sample_set_id}\n")
        PY
        python -m ampseq_terra.cli \
            --workspace-namespace "~{workspace_namespace}" \
            --workspace-name "~{workspace_name}" \
            register \
            --run-id "~{sample_set_id}" \
            --fastq-table fastq_table.tsv \
            --manifest "~{manifest}" \
            --data-type "~{data_type}" \
            --report match_report.tsv
    >>>

    output {
        File match_report = "match_report.tsv"
        String run_id = read_string("run_id.txt")
    }

    runtime {
        docker: docker_image
        cpu: 1
        memory: "2 GiB"
        disks: "local-disk 20 HDD"
    }
}
