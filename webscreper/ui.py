from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, scrolledtext
import tkinter as tk
from tkinter import ttk

from .repository import Repository
from .scheduler import SchedulerService
from .scraper import (
    PICKER_SCRIPT,
    build_driver,
    friendly_webdriver_error,
    poll_picker_state,
    run_site_scrape,
    wait_for_page_ready,
)


@dataclass
class ActiveRun:
    thread: threading.Thread
    cancel_event: threading.Event
    job_run_id: int


class ProjectDialog(tk.Toplevel):
    def __init__(self, master, title: str, initial: dict | None = None) -> None:
        super().__init__(master)
        self.title(title)
        self.resizable(False, False)
        self.result = None
        self.name_var = tk.StringVar(value=(initial or {}).get("name", ""))
        self.output_var = tk.StringVar(value=(initial or {}).get("output_dir", ""))
        self.active_var = tk.BooleanVar(value=bool((initial or {}).get("is_active", 1)))
        self._build()
        self.transient(master)
        self.grab_set()

    def _build(self) -> None:
        frame = ttk.Frame(self, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Project Name").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(frame, textvariable=self.name_var, width=42).grid(row=0, column=1, sticky="ew", pady=4)
        ttk.Label(frame, text="Output Folder").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(frame, textvariable=self.output_var, width=42).grid(row=1, column=1, sticky="ew", pady=4)
        ttk.Checkbutton(frame, text="Active", variable=self.active_var).grid(row=2, column=1, sticky="w", pady=4)
        buttons = ttk.Frame(frame)
        buttons.grid(row=3, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="Save", command=self._save).pack(side="right", padx=(0, 8))

    def _save(self) -> None:
        if not self.name_var.get().strip():
            messagebox.showerror("Validation", "Project name is required.", parent=self)
            return
        if not self.output_var.get().strip():
            messagebox.showerror("Validation", "Output folder is required.", parent=self)
            return
        self.result = {
            "name": self.name_var.get().strip(),
            "output_dir": self.output_var.get().strip(),
            "is_active": self.active_var.get(),
        }
        self.destroy()


class SiteDialog(tk.Toplevel):
    def __init__(self, master, title: str, initial: dict | None = None) -> None:
        super().__init__(master)
        self.title(title)
        self.resizable(False, False)
        self.result = None
        self.name_var = tk.StringVar(value=(initial or {}).get("name", ""))
        self.url_var = tk.StringVar(value=(initial or {}).get("url", ""))
        self.max_pages_var = tk.StringVar(value=str((initial or {}).get("max_pages", 1)))
        self.active_var = tk.BooleanVar(value=bool((initial or {}).get("is_active", 1)))
        self._build()
        self.transient(master)
        self.grab_set()

    def _build(self) -> None:
        frame = ttk.Frame(self, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Site Name").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(frame, textvariable=self.name_var, width=46).grid(row=0, column=1, sticky="ew", pady=4)
        ttk.Label(frame, text="URL").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(frame, textvariable=self.url_var, width=46).grid(row=1, column=1, sticky="ew", pady=4)
        ttk.Label(frame, text="Max Pages").grid(row=2, column=0, sticky="w", pady=4)
        ttk.Entry(frame, textvariable=self.max_pages_var, width=12).grid(row=2, column=1, sticky="w", pady=4)
        ttk.Checkbutton(frame, text="Active", variable=self.active_var).grid(row=3, column=1, sticky="w", pady=4)
        buttons = ttk.Frame(frame)
        buttons.grid(row=4, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="Save", command=self._save).pack(side="right", padx=(0, 8))

    def _save(self) -> None:
        try:
            max_pages = int(self.max_pages_var.get().strip())
            if max_pages < 1:
                raise ValueError
        except ValueError:
            messagebox.showerror("Validation", "Max pages must be a positive integer.", parent=self)
            return
        if not self.name_var.get().strip() or not self.url_var.get().strip():
            messagebox.showerror("Validation", "Site name and URL are required.", parent=self)
            return
        self.result = {
            "name": self.name_var.get().strip(),
            "url": self.url_var.get().strip(),
            "max_pages": max_pages,
            "is_active": self.active_var.get(),
        }
        self.destroy()


class ScheduleDialog(tk.Toplevel):
    def __init__(self, master, initial: dict) -> None:
        super().__init__(master)
        self.title("Project Schedule")
        self.resizable(False, False)
        self.result = None
        self.enabled_var = tk.BooleanVar(value=bool(initial.get("schedule_enabled", 0)))
        self.type_var = tk.StringVar(value=initial.get("schedule_type", "daily"))
        self.value_var = tk.StringVar(value=initial.get("schedule_value", "09:00"))
        self._build()
        self.transient(master)
        self.grab_set()

    def _build(self) -> None:
        frame = ttk.Frame(self, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Checkbutton(frame, text="Enable schedule", variable=self.enabled_var).grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(frame, text="Schedule Type").grid(row=1, column=0, sticky="w", pady=4)
        combo = ttk.Combobox(frame, textvariable=self.type_var, state="readonly", values=["daily", "interval"])
        combo.grid(row=1, column=1, sticky="ew", pady=4)
        ttk.Label(frame, text="Value").grid(row=2, column=0, sticky="w", pady=4)
        ttk.Entry(frame, textvariable=self.value_var, width=18).grid(row=2, column=1, sticky="w", pady=4)
        hint = ttk.Label(frame, text="daily: HH:MM   interval: minutes", foreground="#555")
        hint.grid(row=3, column=0, columnspan=2, sticky="w", pady=(0, 8))
        buttons = ttk.Frame(frame)
        buttons.grid(row=4, column=0, columnspan=2, sticky="e")
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="Save", command=self._save).pack(side="right", padx=(0, 8))

    def _save(self) -> None:
        value = self.value_var.get().strip()
        if self.type_var.get() == "daily":
            try:
                datetime.strptime(value, "%H:%M")
            except ValueError:
                messagebox.showerror("Validation", "Daily schedule must be HH:MM.", parent=self)
                return
        else:
            try:
                minutes = int(value)
                if minutes < 1:
                    raise ValueError
            except ValueError:
                messagebox.showerror("Validation", "Interval schedule must be a positive minute value.", parent=self)
                return
        self.result = {
            "enabled": self.enabled_var.get(),
            "schedule_type": self.type_var.get(),
            "schedule_value": value,
        }
        self.destroy()


class WebScraperApp:
    def __init__(self, root: tk.Tk, base_dir: Path) -> None:
        self.root = root
        self.base_dir = base_dir
        self.repository = Repository(base_dir)
        self.scheduler = SchedulerService(self.repository, self._on_project_due)
        self.active_runs: dict[int, ActiveRun] = {}
        self.log_buffers: dict[int, list[str]] = {}
        self.selected_project_id: int | None = None
        self.selected_site_id: int | None = None

        self.root.title("WebScreper Dashboard")
        self.root.geometry("1380x860")
        ttk.Style().theme_use("clam")
        self._build_ui()
        self.scheduler.start()
        self.refresh_all()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self) -> None:
        container = ttk.Frame(self.root, padding=14)
        container.pack(fill="both", expand=True)

        toolbar = ttk.Frame(container)
        toolbar.pack(fill="x", pady=(0, 10))
        buttons = [
            ("New Project", self.create_project),
            ("Edit Project", self.edit_project),
            ("Delete Project", self.delete_project),
            ("Schedule", self.configure_schedule),
            ("Toggle Active", self.toggle_project_active),
            ("New Site", self.create_site),
            ("Edit Site", self.edit_site),
            ("Delete Site", self.delete_site),
            ("Configure Fields", self.configure_fields),
            ("Run Now", self.run_now),
            ("Cancel Run", self.cancel_run),
        ]
        for text, command in buttons:
            ttk.Button(toolbar, text=text, command=command).pack(side="left", padx=(0, 8))

        summary = ttk.LabelFrame(container, text="Projects Dashboard", padding=10)
        summary.pack(fill="both", expand=False)
        columns = ("name", "created_at", "schedule", "state", "sites", "next_run", "last_run", "last_status")
        self.project_tree = ttk.Treeview(summary, columns=columns, show="headings", height=10)
        headings = {
            "name": "Project",
            "created_at": "Created",
            "schedule": "Schedule",
            "state": "Status",
            "sites": "Sites",
            "next_run": "Next Run",
            "last_run": "Last Run",
            "last_status": "Last Result",
        }
        widths = {"name": 180, "created_at": 135, "schedule": 160, "state": 90, "sites": 60, "next_run": 140, "last_run": 140, "last_status": 100}
        for key in columns:
            self.project_tree.heading(key, text=headings[key])
            self.project_tree.column(key, width=widths[key], anchor="w")
        self.project_tree.pack(fill="both", expand=True)
        self.project_tree.bind("<<TreeviewSelect>>", self._on_project_selected)

        lower = ttk.PanedWindow(container, orient="horizontal")
        lower.pack(fill="both", expand=True, pady=(10, 0))

        sites_frame = ttk.LabelFrame(lower, text="Project Sites", padding=10)
        runs_frame = ttk.LabelFrame(lower, text="Run History", padding=10)
        lower.add(sites_frame, weight=1)
        lower.add(runs_frame, weight=1)

        site_columns = ("name", "url", "fields", "pages", "state", "updated")
        self.site_tree = ttk.Treeview(sites_frame, columns=site_columns, show="headings", height=14)
        for key, title, width in [
            ("name", "Site", 160),
            ("url", "URL", 260),
            ("fields", "Fields", 60),
            ("pages", "Max Pages", 80),
            ("state", "Status", 80),
            ("updated", "Updated", 140),
        ]:
            self.site_tree.heading(key, text=title)
            self.site_tree.column(key, width=width, anchor="w")
        self.site_tree.pack(fill="both", expand=True)
        self.site_tree.bind("<<TreeviewSelect>>", self._on_site_selected)

        run_columns = ("project", "status", "triggered_by", "started", "ended", "summary")
        self.run_tree = ttk.Treeview(runs_frame, columns=run_columns, show="headings", height=14)
        for key, title, width in [
            ("project", "Project", 140),
            ("status", "Status", 90),
            ("triggered_by", "Triggered By", 90),
            ("started", "Started", 140),
            ("ended", "Ended", 140),
            ("summary", "Summary", 260),
        ]:
            self.run_tree.heading(key, text=title)
            self.run_tree.column(key, width=width, anchor="w")
        self.run_tree.pack(fill="both", expand=True)

        logs = ttk.LabelFrame(container, text="Live Log", padding=10)
        logs.pack(fill="both", expand=True, pady=(10, 0))
        self.log_text = scrolledtext.ScrolledText(logs, height=14, wrap="word")
        self.log_text.pack(fill="both", expand=True)
        self._append_log("Application ready.")

    def _append_log(self, message: str) -> None:
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.log_text.insert("end", f"[{stamp}] {message}\n")
        self.log_text.see("end")

    def refresh_all(self) -> None:
        self.refresh_projects()
        self.refresh_sites()
        self.refresh_runs()

    def refresh_projects(self) -> None:
        selection = self.selected_project_id
        for item in self.project_tree.get_children():
            self.project_tree.delete(item)
        for project in self.repository.list_projects_dashboard():
            schedule = self._schedule_label(project)
            item_id = str(project["id"])
            self.project_tree.insert(
                "",
                "end",
                iid=item_id,
                values=(
                    project["name"],
                    project["created_at"],
                    schedule,
                    "Active" if project["is_active"] else "Passive",
                    project["site_count"],
                    project["next_run_at"] or "-",
                    project["last_run_at"] or "-",
                    project["last_run_status"] or project["latest_status"] or "-",
                ),
            )
        if selection and self.project_tree.exists(str(selection)):
            self.project_tree.selection_set(str(selection))

    def refresh_sites(self) -> None:
        for item in self.site_tree.get_children():
            self.site_tree.delete(item)
        if not self.selected_project_id:
            return
        for site in self.repository.list_sites(self.selected_project_id):
            fields = self.repository.list_fields(site["id"])
            self.site_tree.insert(
                "",
                "end",
                iid=str(site["id"]),
                values=(
                    site["name"],
                    site["url"],
                    len(fields),
                    site["max_pages"],
                    "Active" if site["is_active"] else "Passive",
                    site["updated_at"],
                ),
            )

    def refresh_runs(self) -> None:
        for item in self.run_tree.get_children():
            self.run_tree.delete(item)
        for run in self.repository.list_recent_runs():
            self.run_tree.insert(
                "",
                "end",
                values=(
                    run["project_name"],
                    run["status"],
                    run["triggered_by"],
                    run["started_at"],
                    run["ended_at"] or "-",
                    run["summary"] or run["error_message"] or "-",
                ),
            )

    def _schedule_label(self, project: dict) -> str:
        if not project["schedule_enabled"]:
            return "Disabled"
        if project["schedule_type"] == "interval":
            return f"Every {project['schedule_value']} min"
        return f"Daily {project['schedule_value']}"

    def _selected_project(self) -> dict | None:
        if not self.selected_project_id:
            return None
        return self.repository.get_project(self.selected_project_id)

    def _selected_site(self) -> dict | None:
        if not self.selected_site_id:
            return None
        return self.repository.get_site(self.selected_site_id)

    def _on_project_selected(self, _event=None) -> None:
        selection = self.project_tree.selection()
        self.selected_project_id = int(selection[0]) if selection else None
        self.selected_site_id = None
        self.refresh_sites()

    def _on_site_selected(self, _event=None) -> None:
        selection = self.site_tree.selection()
        self.selected_site_id = int(selection[0]) if selection else None

    def create_project(self) -> None:
        dialog = ProjectDialog(self.root, "New Project", {"output_dir": str(self.base_dir / "output")})
        self.root.wait_window(dialog)
        if not dialog.result:
            return
        project_id = self.repository.create_project(dialog.result["name"], dialog.result["output_dir"])
        self.repository.set_project_active(project_id, dialog.result["is_active"])
        self.selected_project_id = project_id
        self.refresh_all()
        self._append_log(f"Project created: {dialog.result['name']}")

    def edit_project(self) -> None:
        project = self._selected_project()
        if not project:
            messagebox.showerror("Selection", "Select a project first.")
            return
        dialog = ProjectDialog(self.root, "Edit Project", project)
        self.root.wait_window(dialog)
        if not dialog.result:
            return
        self.repository.update_project(project["id"], dialog.result["name"], dialog.result["is_active"], dialog.result["output_dir"])
        self.refresh_all()
        self._append_log(f"Project updated: {dialog.result['name']}")

    def delete_project(self) -> None:
        project = self._selected_project()
        if not project:
            messagebox.showerror("Selection", "Select a project first.")
            return
        if self.active_runs.get(project["id"]):
            messagebox.showerror("Active Run", "Cancel the running job before deleting the project.")
            return
        if not messagebox.askyesno("Delete Project", f"Delete project '{project['name']}' and all sites?"):
            return
        self.repository.delete_project(project["id"])
        self.selected_project_id = None
        self.selected_site_id = None
        self.refresh_all()
        self._append_log(f"Project deleted: {project['name']}")

    def toggle_project_active(self) -> None:
        project = self._selected_project()
        if not project:
            messagebox.showerror("Selection", "Select a project first.")
            return
        self.repository.set_project_active(project["id"], not bool(project["is_active"]))
        self.refresh_projects()
        self._append_log(f"Project {'activated' if not project['is_active'] else 'paused'}: {project['name']}")

    def configure_schedule(self) -> None:
        project = self._selected_project()
        if not project:
            messagebox.showerror("Selection", "Select a project first.")
            return
        dialog = ScheduleDialog(self.root, project)
        self.root.wait_window(dialog)
        if not dialog.result:
            return
        self.repository.update_schedule(
            project["id"],
            dialog.result["enabled"],
            dialog.result["schedule_type"],
            dialog.result["schedule_value"],
        )
        self.refresh_projects()
        self._append_log(f"Schedule updated for {project['name']}.")

    def create_site(self) -> None:
        project = self._selected_project()
        if not project:
            messagebox.showerror("Selection", "Select a project first.")
            return
        dialog = SiteDialog(self.root, "New Site")
        self.root.wait_window(dialog)
        if not dialog.result:
            return
        site_id = self.repository.create_site(
            project["id"],
            dialog.result["name"],
            dialog.result["url"],
            dialog.result["max_pages"],
            dialog.result["is_active"],
        )
        self.selected_site_id = site_id
        self.refresh_sites()
        self._append_log(f"Site added to {project['name']}: {dialog.result['name']}")

    def edit_site(self) -> None:
        site = self._selected_site()
        if not site:
            messagebox.showerror("Selection", "Select a site first.")
            return
        dialog = SiteDialog(self.root, "Edit Site", site)
        self.root.wait_window(dialog)
        if not dialog.result:
            return
        self.repository.update_site(
            site["id"],
            dialog.result["name"],
            dialog.result["url"],
            dialog.result["max_pages"],
            dialog.result["is_active"],
        )
        self.refresh_sites()
        self._append_log(f"Site updated: {dialog.result['name']}")

    def delete_site(self) -> None:
        site = self._selected_site()
        if not site:
            messagebox.showerror("Selection", "Select a site first.")
            return
        if not messagebox.askyesno("Delete Site", f"Delete site '{site['name']}'?"):
            return
        self.repository.delete_site(site["id"])
        self.selected_site_id = None
        self.refresh_sites()
        self._append_log(f"Site deleted: {site['name']}")

    def configure_fields(self) -> None:
        site = self._selected_site()
        if not site:
            messagebox.showerror("Selection", "Select a site first.")
            return
        self._append_log(f"Opening picker for {site['name']}.")
        driver = None
        try:
            driver = build_driver(headless=False)
            driver.get(site["url"])
            wait_for_page_ready(driver)
            driver.execute_script(PICKER_SCRIPT)
            messagebox.showinfo(
                "Visual Picker",
                "Browser opened.\n\n1. If cookie or ad popups block clicks, press 'Clear Popups' in the picker.\n2. Click fields and name them.\n3. Click Done Fields.\n4. Click next page button or choose No Pagination.",
            )
            state = poll_picker_state(driver)
            if not state or state.get("status") == "cancelled":
                self._append_log("Field capture cancelled.")
                return
            selections = state.get("selections") or []
            if not selections:
                messagebox.showerror("Picker", "No fields captured.")
                return
            next_button = state.get("next_button")
            next_selector = next_button.get("selector", "") if next_button else ""
            self.repository.update_site_selectors(site["id"], selections, next_selector)
            self.refresh_sites()
            self._append_log(f"Saved {len(selections)} fields for {site['name']}.")
        except Exception as exc:
            friendly_message = friendly_webdriver_error(exc)
            messagebox.showerror("Picker Error", friendly_message)
            self._append_log(f"Picker failed: {friendly_message}")
        finally:
            if driver:
                try:
                    driver.quit()
                except Exception:
                    pass

    def run_now(self) -> None:
        project = self._selected_project()
        if not project:
            messagebox.showerror("Selection", "Select a project first.")
            return
        self.launch_project_run(project["id"], "manual")

    def cancel_run(self) -> None:
        project = self._selected_project()
        if not project:
            messagebox.showerror("Selection", "Select a project first.")
            return
        active_run = self.active_runs.get(project["id"])
        if not active_run:
            messagebox.showerror("Run", "No active run for this project.")
            return
        active_run.cancel_event.set()
        self._append_log(f"Cancellation requested for {project['name']}.")

    def _on_project_due(self, project_id: int) -> None:
        self.root.after(0, lambda: self.launch_project_run(project_id, "scheduled"))

    def launch_project_run(self, project_id: int, triggered_by: str) -> None:
        if project_id in self.active_runs:
            self._append_log("Run skipped because project is already running.")
            return
        project = self.repository.get_project(project_id)
        if not project:
            return
        sites = self.repository.list_active_sites(project_id)
        if not sites:
            messagebox.showerror("Run", "Selected project has no active sites.")
            return
        job_run_id = self.repository.create_job_run(project_id, triggered_by)
        cancel_event = threading.Event()
        worker = threading.Thread(
            target=self._run_project_worker,
            args=(project, sites, job_run_id, cancel_event),
            daemon=True,
        )
        self.active_runs[project_id] = ActiveRun(worker, cancel_event, job_run_id)
        self.log_buffers[job_run_id] = []
        worker.start()
        self.refresh_projects()
        self.refresh_runs()
        self._append_log(f"{project['name']} run started ({triggered_by}).")

    def _project_logger(self, job_run_id: int, project_name: str, message: str) -> None:
        line = f"{project_name}: {message}"
        self.log_buffers[job_run_id].append(line)
        self.repository.update_job_run_log(job_run_id, "\n".join(self.log_buffers[job_run_id]))
        self.root.after(0, lambda: self._append_log(line))

    def _run_project_worker(self, project: dict, sites: list[dict], job_run_id: int, cancel_event: threading.Event) -> None:
        outputs: list[str] = []
        try:
            for site in sites:
                if cancel_event.is_set():
                    raise RuntimeError("Run cancelled by user.")
                fields = self.repository.list_fields(site["id"])
                if not fields:
                    self._project_logger(job_run_id, project["name"], f"Skipping {site['name']} because no fields are configured.")
                    continue
                output_dir = Path(project["output_dir"]) / self._slug(project["name"]) / self._slug(site["name"])
                config = {
                    "site_name": site["name"],
                    "url": site["url"],
                    "max_pages": site["max_pages"],
                    "next_selector": site["next_selector"],
                    "fields": fields,
                    "output_dir": str(output_dir),
                }
                result = run_site_scrape(
                    config,
                    lambda message, run_id=job_run_id, name=project["name"]: self._project_logger(run_id, name, message),
                    cancel_event,
                )
                outputs.append(f"{site['name']}: {result['row_count']} rows -> {result['raw_csv']}")

            if not outputs:
                raise RuntimeError("No site could be processed.")

            summary = " | ".join(outputs)
            self.repository.finish_job_run(job_run_id, project["id"], "success", summary)
            self.root.after(0, lambda: self._append_log(f"Run completed for {project['name']}."))
        except Exception as exc:
            status = "cancelled" if "cancelled" in str(exc).lower() else "failed"
            self.repository.finish_job_run(job_run_id, project["id"], status, "", str(exc))
            self.root.after(0, lambda: self._append_log(f"Run ended for {project['name']}: {exc}"))
        finally:
            self.repository.mark_next_run(project["id"])
            self.active_runs.pop(project["id"], None)
            self.root.after(0, self.refresh_all)

    def _slug(self, value: str) -> str:
        return "".join(ch.lower() if ch.isalnum() else "_" for ch in value).strip("_") or "project"

    def _on_close(self) -> None:
        if self.active_runs and not messagebox.askyesno("Exit", "There are active runs. Exit anyway?"):
            return
        for active_run in self.active_runs.values():
            active_run.cancel_event.set()
        self.scheduler.stop()
        self.repository.close()
        self.root.destroy()


def launch_app(base_dir: Path) -> None:
    root = tk.Tk()
    WebScraperApp(root, base_dir)
    root.mainloop()
