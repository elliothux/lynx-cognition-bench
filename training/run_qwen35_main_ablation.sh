#!/usr/bin/env bash
set -euo pipefail

phase=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
python=${LYNX_TRAIN_PYTHON:-"$phase/.venv/bin/python"}
model=${LYNX_QWEN35_MODEL:-"$phase/work/models/Qwen3.5-9B"}
batch_size=${LYNX_PER_DEVICE_BATCH_SIZE:-1}
revision=c202236235762e1c871ad0ccb60c8ee5ba337b9a
groups=(G4_s42 G4_s43 G4_s44 G2_s42 G2_s43 G2_s44 G3_s42 G3_s43 G3_s44)

if (($#)); then
  if (($# != 2)) || [[ $1 != --only || ! $2 =~ ^G[234]_s4[234]$ ]]; then
    printf 'Usage: %s [--only G4_s42]\n' "$0" >&2
    exit 2
  fi
  groups=("$2")
fi

test -x "$python"
test -f "$model/config.json"
expected_turns=$("$python" -B - "$phase/manifests/train_supervision_manifest.json" <<'PY'
import json, sys
from pathlib import Path
p = Path(sys.argv[1])
print(json.loads(p.read_text())["supervised_turns"] if p.is_file() else 1162)
PY
)
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export CUBLAS_WORKSPACE_CONFIG=:4096:8 PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export PYTHONHASHSEED=0 TOKENIZERS_PARALLELISM=false
mkdir -p "$phase/work/logs/train" "$phase/work/checkpoints"
exec 9>"$phase/work/checkpoints/.qwen35-training.lock"
flock -n 9

for run in "${groups[@]}"; do
  group=${run%_s*}
  seed=${run##*_s}
  case "$group" in
    G4) dataset=d1_lynx_distilled ;;
    G2) dataset=d2_raw_action ;;
    G3) dataset=d3_posthoc_cot ;;
  esac
  output="$phase/work/checkpoints/$run"
  "$python" -u -B "$phase/training/train_qwen35_lora.py" \
    --group "$group" --seed "$seed" --dataset "$phase/datasets/$dataset.jsonl" \
    --base-model "$model" --model-revision "$revision" --output-dir "$output" \
    --per-device-batch-size "$batch_size" \
    --split-overflow-turns --expected-turns "$expected_turns" --use-liger \
    2>&1 | tee -a "$phase/work/logs/train/$run.log"
  "$python" -B - "$output/run_manifest.json" "$expected_turns" <<'PY'
import json
import sys
from pathlib import Path

run = json.loads(Path(sys.argv[1]).read_text())
expected = int(sys.argv[2])
if (run["status"] != "complete" or run["tokenization"]["retained_assistant_turns"] != expected
        or run["result"]["optimizer_steps"] != run["schedule"]["optimizer_steps"]):
    raise SystemExit(f"Incomplete training run: {sys.argv[1]}")
PY
done
