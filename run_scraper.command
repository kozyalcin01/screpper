#!/bin/zsh
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

python3 -m pip install -r "$SCRIPT_DIR/requirements.txt"
python3 "$SCRIPT_DIR/advanced_visual_web_scraper.py"
