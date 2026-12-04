#!/usr/bin/env bash
# Train the small U-Net and the ResNet34 U-Net concurrently on one dataset.
# Usage: ./train.sh <dataset_dir> [extra train.py args...]
#   <dataset_dir> must contain images/ and annotations/ (for example: data/combined).
#   Set MODELS to change which models run, for example: MODELS=small ./train.sh data/combined
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "usage: $0 <dataset_dir> [extra train.py args...]" >&2
  exit 1
fi
dataset_dir="${1%/}"
shift
project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

for subdirectory in images annotations; do
  if [ ! -d "$dataset_dir/$subdirectory" ]; then
    echo "error: $dataset_dir/$subdirectory not found" >&2
    exit 1
  fi
done

timestamp="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$project_root/models/logs"

pids=()
for model in ${MODELS:-small resnet34}; do
  log="$project_root/models/logs/${model}_${timestamp}.log"
  "$project_root/.venv/bin/python" -u "$project_root/train.py" \
    --model "$model" \
    --annotations "$dataset_dir/annotations" \
    --images "$dataset_dir/images" \
    "$@" > "$log" 2>&1 &
  pids+=($!)
  echo "started $model (pid $!), log: $log"
done

trap 'kill "${pids[@]}" 2>/dev/null' INT TERM
wait "${pids[@]}"
echo "done; checkpoints are in models/runs/"
