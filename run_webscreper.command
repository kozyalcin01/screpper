#!/bin/zsh
cd "$(dirname "$0")"

if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi

source .venv/bin/activate
python3 -m pip install --quiet -r requirements.txt
python3 app.py
