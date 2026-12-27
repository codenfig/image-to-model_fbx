#!/usr/bin/env bash
# Kept for existing instructions; one installer now covers every platform.
set -euo pipefail
exec python3 "$(cd "$(dirname "$0")" && pwd)/setup_engine.py" --no-pose "$@"
