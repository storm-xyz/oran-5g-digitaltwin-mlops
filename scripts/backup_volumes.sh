#!/usr/bin/env bash
# Kept for the old name. The backup itself, and the restore drill, are in backup.py.
set -euo pipefail
exec python "$(dirname "$0")/backup.py" backup
