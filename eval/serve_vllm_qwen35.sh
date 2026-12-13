#!/usr/bin/env bash
set -euo pipefail

phase=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
vllm=${LYNX_VLLM:-"$phase/.venv-vllm/bin/vllm"}
model=${LYNX_QWEN35_MODEL:-"$phase/work/models/Qwen3.5-9B"}
config=${LYNX_QWEN35_GROUPS:-"$phase/eval/groups.example.json"}
template=${LYNX_QWEN35_TEMPLATE:-"$phase/training/qwen35_chat_template.jinja"}
max_model_len=${LYNX_VLLM_MAX_MODEL_LEN:-32768}
test -x "$vllm"
export PATH="$(dirname "$vllm"):$PATH"
test -f "$model/config.json"
test -f "$template"
: "${VLLM_API_KEY:?Set VLLM_API_KEY in the serving and evaluation shells}"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1

models=$(python3 -B - "$config" "$phase/work/checkpoints" "$phase/manifests/train_supervision_manifest.json" <<'PY'
import json
import sys
from pathlib import Path

groups = json.loads(Path(sys.argv[1]).read_text())
checkpoints = Path(sys.argv[2])
sup_manifest = Path(sys.argv[3])
expected_turns = json.loads(sup_manifest.read_text())["supervised_turns"] if sup_manifest.is_file() else 1162
allowed = {"G0", *(f"G{group}_s{seed}" for group in (2, 3, 4) for seed in (42, 43, 44))}
if not groups or not set(groups) <= allowed:
    raise SystemExit(f"Unexpected Qwen3.5 groups in {sys.argv[1]}: {sorted(set(groups) - allowed)}")
if len({group["model"] for group in groups.values()}) != len(groups):
    raise SystemExit("Configured groups must use distinct served model names")
base_name = groups["G0"]["model"] if "G0" in groups else "Qwen/Qwen3.5-9B"
print(base_name)
for group in sorted(set(groups) - {"G0"}):
    path = checkpoints / group
    manifest_path = path / "run_manifest.json"
    if not manifest_path.is_file():
        raise SystemExit(f"Missing trained adapter: {path}")
    manifest = json.loads(manifest_path.read_text())
    if (manifest["status"] != "complete" or manifest["max_steps_override"] is not None
            or manifest["tokenization"]["retained_assistant_turns"] != expected_turns
            or not (path / "adapter_model.safetensors").is_file()
            or not (path / "adapter_config.json").is_file()):
        raise SystemExit(f"Incomplete trained adapter (expected {expected_turns} turns): {path}")
    print(f"{groups[group]['model']}={path}")
PY
)
base=${models%%$'\n'*}
adapters=()
if [[ "$models" == *$'\n'* ]]; then
  while IFS= read -r adapter; do
    [[ -n "$adapter" ]] && adapters+=("$adapter")
  done <<< "${models#*$'\n'}"
fi

lora_args=()
if ((${#adapters[@]})); then
  lora_args=(--enable-lora --max-lora-rank 32 --lora-modules "${adapters[@]}")
fi

exec "$vllm" serve "$model" --host 127.0.0.1 --port 8000 \
  --served-model-name "$base" --chat-template "$template" "${lora_args[@]}" \
  --tool-call-parser qwen3_coder --enable-auto-tool-choice --dtype bfloat16 --max-model-len "$max_model_len"
