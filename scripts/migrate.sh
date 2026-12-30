#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python -m alembic upgrade head
python scripts/init_db.py
