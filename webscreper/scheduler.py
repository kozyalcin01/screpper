from __future__ import annotations

import threading
import time
from typing import Callable


class SchedulerService:
    def __init__(self, repository, on_project_due: Callable[[int], None], poll_seconds: int = 20) -> None:
        self.repository = repository
        self.on_project_due = on_project_due
        self.poll_seconds = poll_seconds
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2)

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            due_projects = self.repository.list_due_projects()
            for project in due_projects:
                self.repository.mark_next_run(project["id"])
                self.on_project_due(project["id"])
            time.sleep(self.poll_seconds)
