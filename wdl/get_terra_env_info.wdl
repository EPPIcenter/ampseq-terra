version 1.0

# Resolve Terra workspace namespace/name for the current submission.
# If explicit overrides are provided, they win and no Terra API call is needed.
task get_terra_env_info {
  input {
    String? namespace
    String? workspace
  }

  command <<<
    set -euo pipefail

    export OVERRIDE_NAMESPACE="~{default='' namespace}"
    export OVERRIDE_WORKSPACE="~{default='' workspace}"

    python3 <<'PYEOF'
    import glob
    import json
    import os
    import re
    import sys
    import urllib.parse
    import urllib.request

    UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    FIRECLOUD = "https://api.firecloud.org"

    def write(path, val):
      with open(path, "w") as fh:
        fh.write("" if val is None else str(val))

    def metadata(path):
      req = urllib.request.Request(
        "http://metadata.google.internal/computeMetadata/v1/" + path,
        headers={"Metadata-Flavor": "Google"},
      )
      with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.read().decode()

    def metadata_token():
      return json.loads(metadata("instance/service-accounts/default/token"))["access_token"]

    def api_get(url, token):
      req = urllib.request.Request(
        url,
        headers={"Authorization": "Bearer " + token, "Accept": "application/json"},
      )
      with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)

    def q(text):
      return urllib.parse.quote(text, safe="")

    override_ns = (os.environ.get("OVERRIDE_NAMESPACE", "") or "").strip()
    override_ws = (os.environ.get("OVERRIDE_WORKSPACE", "") or "").strip()
    if override_ns and override_ws:
      write("workspace_namespace.txt", override_ns)
      write("workspace_name.txt", override_ws)
      sys.exit(0)

    env_ns = (os.environ.get("WORKSPACE_NAMESPACE", "") or "").strip()
    env_ws = (os.environ.get("WORKSPACE_NAME", "") or "").strip()
    if env_ns and env_ws:
      write("workspace_namespace.txt", env_ns)
      write("workspace_name.txt", env_ws)
      sys.exit(0)

    try:
      token = metadata_token()
    except Exception as error:
      raise SystemExit(
        "Could not resolve workspace from overrides/env, and metadata server is unavailable: "
        + str(error)
      )

    ws_uuid = None
    candidates = []
    for root in ("/cromwell_root", "/mnt/disks/cromwell_root"):
      candidates += glob.glob(root + "/**/gcs_delocalization.sh", recursive=True)
      candidates += glob.glob(root + "/gcs_delocalization.sh")
    if candidates:
      script = open(sorted(candidates, key=len)[0]).read()
      ws_uuids = set(re.findall(r"gs://fc-(?:secure-)?(" + UUID + r")\b", script))
      if len(ws_uuids) == 1:
        ws_uuid = ws_uuids.pop()

    if not ws_uuid:
      raise SystemExit(
        "Could not resolve workspace namespace/name. Provide inputs "
        "'workspace_namespace' and 'workspace_name' explicitly."
      )

    full = api_get(FIRECLOUD + "/api/workspaces/id/" + ws_uuid, token)
    workspace = full.get("workspace", {}) or {}
    namespace = workspace.get("namespace", "")
    name = workspace.get("name", "")
    if not namespace or not name:
      raise SystemExit("Workspace lookup succeeded but namespace/name were empty.")

    write("workspace_namespace.txt", namespace)
    write("workspace_name.txt", name)
    PYEOF
  >>>

  output {
    String workspace_namespace = read_string("workspace_namespace.txt")
    String workspace_name = read_string("workspace_name.txt")
  }

  runtime {
    docker: "python:3.12-slim"
    cpu: 1
    memory: "1 GiB"
    disks: "local-disk 10 HDD"
  }
}
