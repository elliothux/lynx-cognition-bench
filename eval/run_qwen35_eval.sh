#!/usr/bin/env bash
set -euo pipefail

phase=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
python=${LYNX_TRAIN_PYTHON:-"$phase/.venv/bin/python"}
groups=${LYNX_QWEN35_GROUPS:-"$phase/eval/groups.example.json"}
results_dir=${LYNX_EVAL_RESULTS_DIR:-"$phase/work/eval-results"}
worker_count=${LYNX_EVAL_WORKERS:-4}
project=${LYNX_COMPOSE_PROJECT:-"lynx-bench-eval"}
: "${VLLM_API_KEY:?Set the same VLLM_API_KEY used by the inference server}"
test -f "$phase/manifests/eval_templates.json"
mkdir -p "$results_dir"
cd "$phase"

compose=(docker compose -p "$project" --profile bootstrap -f eval/compose.eval-pool.yaml)
if ((worker_count > 4)); then
  compose+=(--profile eight)
fi
workers=()
for ((i = 0; i < worker_count; i++)); do
  workers+=("worker$i")
done
"${compose[@]}" start db "${workers[@]}"
for ((i = 0; i < 60; i++)); do
  if docker exec "${project}-db-1" pg_isready -U odoo >/dev/null 2>&1; then
    break
  fi
  sleep 1
done
docker exec "${project}-db-1" pg_isready -U odoo
trap '"${compose[@]}" stop "${workers[@]}"' EXIT
"$python" -B -m eval.run_eval_matrix --groups "$groups" --results-dir "$results_dir" \
  --pg-container "${project}-db-1" --worker-project "$project" \
  --workers "$worker_count" --resume "$@"
