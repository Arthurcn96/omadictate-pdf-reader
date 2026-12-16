#!/usr/bin/env bash
# Run Omadictate from the checkout using its private virtualenv.
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")"
exec .venv/bin/python app/omadictate.py "$@"
