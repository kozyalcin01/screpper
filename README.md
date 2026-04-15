# WebScreper

Multi-project visual web scraper desktop application.

## Features

- Multiple projects with custom names
- Multiple websites under each project
- Per-site tracked fields using a visual picker
- Per-project scheduling
- Dashboard with project name, creation date, schedule, active/passive state, last run
- Run now, cancel run, activate/deactivate, and history tracking

## Run

```bash
cd /Users/kozyalcin/Projeler/WebScreper
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 app.py
```

Data is stored under `data/` and scrape outputs are written under `output/<project>/<site>/`.
