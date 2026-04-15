from __future__ import annotations

import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from .database import connect, initialize_database


class Repository:
    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self.data_dir = base_dir / "data"
        self.output_root = base_dir / "output"
        self.db_path = self.data_dir / "webscreper.db"
        self._lock = threading.RLock()
        self.connection = connect(self.db_path)
        initialize_database(self.connection)

    def close(self) -> None:
        with self._lock:
            self.connection.close()

    def now_iso(self) -> str:
        return datetime.now().replace(microsecond=0).isoformat(sep=" ")

    def compute_next_run_at(self, schedule_enabled: bool, schedule_type: str, schedule_value: str) -> Optional[str]:
        if not schedule_enabled:
            return None

        now = datetime.now().replace(second=0, microsecond=0)
        if schedule_type == "interval":
            minutes = max(1, int(schedule_value))
            return (now + timedelta(minutes=minutes)).isoformat(sep=" ")

        target = datetime.strptime(schedule_value, "%H:%M").time()
        next_run = now.replace(hour=target.hour, minute=target.minute)
        if next_run <= now:
            next_run += timedelta(days=1)
        return next_run.isoformat(sep=" ")

    def list_projects_dashboard(self) -> List[Dict]:
        with self._lock:
            rows = self.connection.execute(
                """
                SELECT
                    p.*,
                    COUNT(DISTINCT s.id) AS site_count,
                    COALESCE((
                        SELECT jr.status
                        FROM job_runs jr
                        WHERE jr.project_id = p.id
                        ORDER BY jr.started_at DESC
                        LIMIT 1
                    ), '') AS latest_status
                FROM projects p
                LEFT JOIN sites s ON s.project_id = p.id
                GROUP BY p.id
                ORDER BY p.created_at DESC
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def get_project(self, project_id: int) -> Optional[Dict]:
        with self._lock:
            row = self.connection.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        return dict(row) if row else None

    def create_project(self, name: str, output_dir: Optional[str] = None) -> int:
        timestamp = self.now_iso()
        if not output_dir:
            output_dir = str(self.output_root)
        next_run_at = self.compute_next_run_at(False, "daily", "09:00")
        with self._lock:
            cursor = self.connection.execute(
                """
                INSERT INTO projects
                    (name, created_at, updated_at, is_active, output_dir, schedule_enabled, schedule_type, schedule_value, next_run_at)
                VALUES (?, ?, ?, 1, ?, 0, 'daily', '09:00', ?)
                """,
                (name, timestamp, timestamp, output_dir, next_run_at),
            )
            self.connection.commit()
        return int(cursor.lastrowid)

    def update_project(self, project_id: int, name: str, is_active: bool, output_dir: str) -> None:
        with self._lock:
            self.connection.execute(
                """
                UPDATE projects
                SET name = ?, is_active = ?, output_dir = ?, updated_at = ?
                WHERE id = ?
                """,
                (name, int(is_active), output_dir, self.now_iso(), project_id),
            )
            self.connection.commit()

    def delete_project(self, project_id: int) -> None:
        with self._lock:
            self.connection.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            self.connection.commit()

    def set_project_active(self, project_id: int, is_active: bool) -> None:
        with self._lock:
            self.connection.execute(
                "UPDATE projects SET is_active = ?, updated_at = ? WHERE id = ?",
                (int(is_active), self.now_iso(), project_id),
            )
            self.connection.commit()

    def update_schedule(self, project_id: int, enabled: bool, schedule_type: str, schedule_value: str) -> None:
        next_run_at = self.compute_next_run_at(enabled, schedule_type, schedule_value)
        with self._lock:
            self.connection.execute(
                """
                UPDATE projects
                SET schedule_enabled = ?, schedule_type = ?, schedule_value = ?, next_run_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (int(enabled), schedule_type, schedule_value, next_run_at, self.now_iso(), project_id),
            )
            self.connection.commit()

    def mark_next_run(self, project_id: int) -> None:
        project = self.get_project(project_id)
        if not project:
            return
        next_run_at = self.compute_next_run_at(
            bool(project["schedule_enabled"]), project["schedule_type"], project["schedule_value"]
        )
        with self._lock:
            self.connection.execute("UPDATE projects SET next_run_at = ? WHERE id = ?", (next_run_at, project_id))
            self.connection.commit()

    def list_due_projects(self) -> List[Dict]:
        now = self.now_iso()
        with self._lock:
            rows = self.connection.execute(
                """
                SELECT *
                FROM projects
                WHERE is_active = 1
                  AND schedule_enabled = 1
                  AND next_run_at IS NOT NULL
                  AND next_run_at <= ?
                ORDER BY next_run_at ASC
                """,
                (now,),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_sites(self, project_id: int) -> List[Dict]:
        with self._lock:
            rows = self.connection.execute(
                "SELECT * FROM sites WHERE project_id = ? ORDER BY created_at ASC", (project_id,)
            ).fetchall()
        return [dict(row) for row in rows]

    def list_active_sites(self, project_id: int) -> List[Dict]:
        with self._lock:
            rows = self.connection.execute(
                "SELECT * FROM sites WHERE project_id = ? AND is_active = 1 ORDER BY created_at ASC",
                (project_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_site(self, site_id: int) -> Optional[Dict]:
        with self._lock:
            row = self.connection.execute("SELECT * FROM sites WHERE id = ?", (site_id,)).fetchone()
        return dict(row) if row else None

    def create_site(self, project_id: int, name: str, url: str, max_pages: int, is_active: bool = True) -> int:
        timestamp = self.now_iso()
        with self._lock:
            cursor = self.connection.execute(
                """
                INSERT INTO sites
                    (project_id, name, url, max_pages, next_selector, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, '', ?, ?, ?)
                """,
                (project_id, name, url, max_pages, int(is_active), timestamp, timestamp),
            )
            self.connection.commit()
        return int(cursor.lastrowid)

    def update_site(self, site_id: int, name: str, url: str, max_pages: int, is_active: bool) -> None:
        with self._lock:
            self.connection.execute(
                """
                UPDATE sites
                SET name = ?, url = ?, max_pages = ?, is_active = ?, updated_at = ?
                WHERE id = ?
                """,
                (name, url, max_pages, int(is_active), self.now_iso(), site_id),
            )
            self.connection.commit()

    def delete_site(self, site_id: int) -> None:
        with self._lock:
            self.connection.execute("DELETE FROM sites WHERE id = ?", (site_id,))
            self.connection.commit()

    def update_site_selectors(self, site_id: int, fields: List[Dict], next_selector: str) -> None:
        with self._lock:
            self.connection.execute("DELETE FROM tracked_fields WHERE site_id = ?", (site_id,))
            for index, field in enumerate(fields):
                self.connection.execute(
                    """
                    INSERT INTO tracked_fields
                        (site_id, label, selector, reusable_selector, row_selector, relative_selector, sample_text, position)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        site_id,
                        field["label"],
                        field["selector"],
                        field.get("reusable_selector", ""),
                        field.get("row_selector", ""),
                        field.get("relative_selector", ""),
                        field.get("sample_text", ""),
                        index,
                    ),
                )
            self.connection.execute(
                "UPDATE sites SET next_selector = ?, updated_at = ? WHERE id = ?",
                (next_selector, self.now_iso(), site_id),
            )
            self.connection.commit()

    def list_fields(self, site_id: int) -> List[Dict]:
        with self._lock:
            rows = self.connection.execute(
                "SELECT * FROM tracked_fields WHERE site_id = ? ORDER BY position ASC", (site_id,)
            ).fetchall()
        return [dict(row) for row in rows]

    def create_job_run(self, project_id: int, triggered_by: str) -> int:
        with self._lock:
            cursor = self.connection.execute(
                """
                INSERT INTO job_runs (project_id, status, triggered_by, started_at)
                VALUES (?, 'running', ?, ?)
                """,
                (project_id, triggered_by, self.now_iso()),
            )
            self.connection.commit()
        return int(cursor.lastrowid)

    def update_job_run_log(self, job_run_id: int, log_text: str) -> None:
        with self._lock:
            self.connection.execute("UPDATE job_runs SET log_text = ? WHERE id = ?", (log_text, job_run_id))
            self.connection.commit()

    def finish_job_run(self, job_run_id: int, project_id: int, status: str, summary: str, error_message: str = "") -> None:
        finished_at = self.now_iso()
        with self._lock:
            self.connection.execute(
                """
                UPDATE job_runs
                SET status = ?, ended_at = ?, summary = ?, error_message = ?
                WHERE id = ?
                """,
                (status, finished_at, summary, error_message, job_run_id),
            )
            self.connection.execute(
                "UPDATE projects SET last_run_at = ?, last_run_status = ?, updated_at = ? WHERE id = ?",
                (finished_at, status, finished_at, project_id),
            )
            self.connection.commit()

    def list_recent_runs(self, limit: int = 50) -> List[Dict]:
        with self._lock:
            rows = self.connection.execute(
                """
                SELECT jr.*, p.name AS project_name
                FROM job_runs jr
                JOIN projects p ON p.id = jr.project_id
                ORDER BY jr.started_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]
