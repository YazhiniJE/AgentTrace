#!/bin/sh
set -eu
cd "$(dirname "$0")"
python="${PYTHON:-python3.12}"
if [ ! -x .venv/bin/python ]; then
    "$python" -m venv .venv
fi
.venv/bin/python -m pip install -r requirements-ai.txt
if [ "${1:-}" = "--check" ]; then
    .venv/bin/python verify.py
    .venv/bin/python -m unittest discover -s benchmarks -t .
    exit
fi
if ! command -v ollama >/dev/null; then
    echo "Install Ollama to run the local model. Use --check for offline tests." >&2
    exit 1
fi
if ! ollama list >/dev/null 2>&1; then
    ollama serve &
    service=$!
    trap 'kill "$service" 2>/dev/null || true' EXIT
    for attempt in 1 2 3 4 5 6 7 8 9 10; do
        if ollama list >/dev/null 2>&1; then break; fi
        sleep 1
    done
fi
if ! ollama list | awk '$1 == "qwen2.5:7b" {found=1} END {exit !found}'; then
    ollama pull qwen2.5:7b
fi
.venv/bin/python dashboard.py
