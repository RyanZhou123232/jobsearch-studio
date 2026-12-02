"""Shared workflow state for the dashboard and phone."""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import uuid

OPERATIONS = {"plan", "submit", "mail", "refresh", "outbox"}

JOB_STATES = {
    "planned": "Queued",
    "running": "Applying",
    "submitted_autonomous": "Submitted",
    "submitted_after_fallback": "Submitted",
    "pending_ryan": "Needs review",
    "unconfirmed": "Unconfirmed",
    "failed": "Failed",
    "skipped": "Skipped",
}

DEMO_ROWS = [
    ("demo-1", "Northstar Labs", "Software Engineering Intern", "Needs review", "2026-11-28"),
    ("demo-2", "Fieldwork Health", "Data Engineering Intern", "Interview", "2026-11-25"),
    ("demo-3", "Juniper Systems", "Platform Engineering Intern", "Applied", "2026-11-24"),
    ("demo-4", "Orbit Transit", "Product Analytics Intern", "Needs review", "2026-11-23"),
    ("demo-5", "Morrow Robotics", "Robotics Software Intern", "Applied", "2026-11-20"),
    ("demo-6", "Cedar Grid", "Data Science Intern", "Closed", "2026-11-18"),
]


class RequestError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def application_id(row):
    # Spreadsheet row numbers move when the tracker is reordered.
    key = row.get("url") or [row.get("company"), row.get("title"), row.get("applied_date")]
    return hashlib.sha256(json.dumps(key).encode()).hexdigest()[:24]


class Workspace:
    def __init__(self, runtime, jobsearch=None):
        self.runtime = Path(runtime)
        self.root = Path(jobsearch).expanduser().resolve() if jobsearch else None
        self.mode = "local" if self.root else "demo"
        self.lock = threading.Lock()
        self.runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.db = self.runtime / f"{self.mode}.sqlite3"
        self.paths = {}
        self.mirror_path = None
        self.env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
        if self.root:
            launcher = self.root / "code/bin/apply"
            if not launcher.is_file() or not os.access(launcher, os.X_OK):
                raise ValueError("JOBSEARCH_ROOT must point to a JobSearch checkout with code/bin/apply.")
            config = subprocess.run([str(launcher), "config"], cwd=self.root, check=True,
                                    capture_output=True, text=True, timeout=15, env=self.env)
            self.paths = json.loads(config.stdout)["paths"]
            self.mirror_path = Path(self.paths["applications_mirror"])
        with closing(self.connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS reviews (
                    id TEXT PRIMARY KEY, state TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY, operation TEXT NOT NULL,
                    status TEXT NOT NULL, created TEXT NOT NULL,
                    detail TEXT NOT NULL DEFAULT ''
                );
            """)
            db.execute("UPDATE runs SET status='interrupted', detail=? WHERE status='running'",
                       ("The server stopped before recording the result. Check JobSearch before retrying.",))

    def connect(self):
        db = sqlite3.connect(self.db)
        db.row_factory = sqlite3.Row
        return db

    def applications(self):
        source = self.demo_tracker() if not self.root else []
        if self.root:
            if self.mirror_path.is_file():
                try:
                    rows = [json.loads(line) for line in self.mirror_path.read_text().splitlines() if line.strip()]
                except (ValueError, OSError) as error:
                    raise RequestError(503, "The JobSearch tracker could not be read.") from error
                source = [(application_id(row), row.get("company") or "Unknown company",
                           row.get("title") or "Untitled role", row.get("status") or "Applied",
                           row.get("applied_date") or "") for row in rows]
            else:
                source = []
        with closing(self.connect()) as db:
            reviews = dict(db.execute("SELECT id, state FROM reviews").fetchall())
        applications = []
        for id_, company, role, status, date in source:
            review = reviews.get(id_, "open")
            needs_review = review == "open" and bool(re.search(r"\b(review|unconfirmed|pending|oa|interview|offer)\b", status, re.I))
            applications.append(dict(id=id_, company=company, role=role, status=status,
                                     date=date, review=review, needsReview=needs_review))
        return applications

    def review(self, id_, state):
        if state not in ("open", "later", "done"):
            raise RequestError(400, "Choose open, later, or done.")
        if not any(row["id"] == id_ for row in self.applications()):
            raise RequestError(404, "Application not found.")
        with closing(self.connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO reviews VALUES (?, ?)", (id_, state))
        return {"id": id_, "review": state}

    def runs(self):
        with closing(self.connect()) as db:
            return [dict(row) for row in db.execute("SELECT * FROM runs ORDER BY rowid DESC LIMIT 20")]

    def activity(self):
        if not self.root:
            return [
                {"company": "Fieldwork Health", "role": "Data Engineering Intern", "kind": "Interview",
                 "date": "2026-11-28"},
                {"company": "Juniper Systems", "role": "Platform Engineering Intern", "kind": "OA",
                 "date": "2026-11-27"},
            ], None, False
        directories = [self.runtime / "inbox"]
        if self.paths.get("mail_sync_dir"):
            directories.append(Path(self.paths["mail_sync_dir"]))
        reports = sorted((file for directory in directories for file in directory.glob("summary-2*.json")),
                         key=lambda file: file.name, reverse=True)
        items, seen = [], set()
        last_sync = None
        last_preview = False
        for file in reports[:28]:
            try:
                report = json.loads(file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(report, dict):
                continue
            preview = bool(report.get("dry_run"))
            stamp = report.get("ended_at") or report.get("started_at")
            if stamp and (last_sync is None or stamp > last_sync):
                last_sync = stamp
                last_preview = preview
            for group in ("next_round", "next_round_review", "review", "silent"):
                for item in report.get(group) or []:
                    company = item.get("company") or item.get("llm_company") or ""
                    subject = item.get("subject") or ""
                    if re.search(r"\bEXAMPLE\b", company + " " + subject, re.I):
                        continue
                    date = item.get("email_date") or item.get("date") or report.get("started_at") or ""
                    key = (company.casefold(), subject.casefold(), date[:10])
                    message_id = item.get("message_id")
                    if key in seen or (message_id and message_id in seen):
                        continue
                    seen.add(key)
                    if message_id:
                        seen.add(message_id)
                    update_type = item.get("update_type") or item.get("kind") or item.get("category") or "update"
                    needs_review = item.get("needs_review", group in ("next_round_review", "review"))
                    if update_type.lower() not in ("oa", "interview", "offer", "rejection") and not needs_review:
                        continue
                    kind = "OA" if update_type.lower() == "oa" else update_type.replace("_", " ").title()
                    if needs_review:
                        kind = "Needs review" if kind in ("Other", "Update") else kind + " · needs review"
                    items.append({
                        "company": company, "role": item.get("title") or item.get("llm_title") or "",
                        "kind": kind, "date": date, "preview": preview,
                    })
        recent = sorted(items, key=lambda item: item["date"], reverse=True)[:20]
        return recent, last_sync, last_preview

    def engine_dir(self, id_):
        return self.runtime / f"{self.mode}-engine" / id_

    def job_file(self, id_):
        root = self.engine_dir(id_)
        paths = list(root.glob("*/jobs.json"))
        return paths[0] if paths else root / "jobs.json"

    def jobs(self, id_):
        path = self.job_file(id_)
        return json.loads(path.read_text(encoding="utf-8"))["jobs"] if path.exists() else []

    def visible_jobs(self, id_, outcomes):
        rows = []
        for job in self.jobs(id_):
            if not job.get("selected"):
                continue
            status = job["status"]
            excel = ""
            if status.startswith("submitted"):
                change = (job.get("artifacts") or {}).get("outbox_row_change")
                outcome = outcomes.get(change, {})
                excel = "Pending Excel"
                if outcome.get("status") == "applied":
                    excel = "Written to Excel"
                elif outcome.get("status") == "dropped" and outcome.get("detail", "").startswith("row "):
                    excel = "Already in Excel"
                if job.get("demo_excel"):
                    excel = "Written to demo tracker"
            rows.append({
                "id": job["job_key"], "rank": job.get("rank"), "company": job["company"], "role": job["title"],
                "direction": job.get("direction"), "score": job.get("rank_score"), "template": job.get("template"),
                "status": JOB_STATES.get(status, status), "excel": excel,
            })
        return rows

    def dashboard(self):
        runs = self.runs()
        with closing(self.connect()) as db:
            plan = db.execute("SELECT * FROM runs WHERE operation='plan' AND status='completed' ORDER BY rowid DESC LIMIT 1").fetchone()
            submission = db.execute("SELECT * FROM runs WHERE operation='submit' ORDER BY rowid DESC LIMIT 1").fetchone()
        latest_plan = dict(plan) if plan else None
        latest_submission = dict(submission) if submission else None
        active = next((run for run in runs if run["status"] == "running"), None)
        outcomes = {}
        if self.paths.get("changes_dir"):
            path = Path(self.paths["changes_dir"]) / "_outcomes.jsonl"
            if path.is_file():
                for line in path.read_text(encoding="utf-8").splitlines():
                    try:
                        entry = json.loads(line)
                    except ValueError:
                        continue
                    outcomes[entry["id"]] = entry
        if latest_plan:
            latest_plan["jobs"] = self.visible_jobs(latest_plan["id"], {})
        if latest_submission:
            latest_submission["jobs"] = self.visible_jobs(latest_submission["id"], outcomes)
            request = self.engine_dir(latest_submission["id"]) / "request.json"
            if request.is_file():
                latest_submission["planId"] = json.loads(request.read_text(encoding="utf-8")).get("planId")
        if active and active["operation"] == "plan":
            files = list(self.engine_dir(active["id"]).glob("*/run.json"))
            if files:
                phases = json.loads(files[0].read_text(encoding="utf-8")).get("phases", {})
                labels = {"scrape": "Finding and deduplicating jobs", "p2": "Scoring jobs", "select": "Building shortlist"}
                active["detail"] = next((labels[key] for key, phase in phases.items()
                                         if key in labels and phase.get("status") == "running"), "Building shortlist")
        activity, last_inbox_sync, last_preview = self.activity()
        return {"plan": latest_plan, "submission": latest_submission, "active": active,
                "runs": runs, "activity": activity, "lastInboxSync": last_inbox_sync, "inboxPreview": last_preview}

    def start(self, operation, count, confirmation, plan_id=None, job_ids=None):
        if not isinstance(operation, str) or operation not in OPERATIONS:
            raise RequestError(400, "Choose a workflow action.")
        if type(count) is not int or not 1 <= count <= 50:
            raise RequestError(400, "Choose a job count from 1 to 50.")
        if self.root and operation == "submit" and confirmation != "SUBMIT":
            raise RequestError(400, "Type SUBMIT to confirm the live operation.")
        if not self.lock.acquire(blocking=False):
            raise RequestError(409, "A workflow is already running.")
        id_ = uuid.uuid4().hex
        try:
            request = {"operation": operation, "count": count}
            if operation == "submit":
                request.update(self.validate_selection(plan_id, job_ids))
            folder = self.engine_dir(id_)
            folder.mkdir(mode=0o700, parents=True)
            (folder / "request.json").write_text(json.dumps(request), encoding="utf-8")
            with closing(self.connect()) as db, db:
                db.execute("INSERT INTO runs (id, operation, status, created) VALUES (?, ?, 'running', ?)",
                           (id_, operation, now()))
            threading.Thread(target=self.run, args=(id_, operation, count), daemon=True).start()
        except BaseException:
            self.lock.release()
            raise
        return {"id": id_, "status": "running"}

    def validate_selection(self, plan_id, job_ids):
        if not isinstance(plan_id, str) or not re.fullmatch(r"[a-f0-9]{32}", plan_id):
            raise RequestError(400, "Select roles from a ranked shortlist first.")
        if not isinstance(job_ids, list) or not 1 <= len(job_ids) <= 50 or not all(isinstance(id_, str) for id_ in job_ids):
            raise RequestError(400, "Select between 1 and 50 listed roles.")
        with closing(self.connect()) as db:
            row = db.execute("SELECT operation, status FROM runs WHERE id=?", (plan_id,)).fetchone()
        if not row or tuple(row) != ("plan", "completed"):
            raise RequestError(404, "That shortlist is unavailable. Run ranking again.")
        selected = set(job_ids)
        ordered = [job["job_key"] for job in self.jobs(plan_id)
                   if job.get("selected") and job["job_key"] in selected]
        if len(ordered) != len(job_ids):
            raise RequestError(400, "At least one selection is invalid or repeated.")
        return {"planId": plan_id, "source": str(self.job_file(plan_id)), "jobs": ordered, "count": len(ordered)}

    def run(self, id_, operation, count):
        status = "failed"
        detail = "JobSearch could not start."
        try:
            detail = self.execute(id_, operation, count)
            status = "completed"
        except subprocess.CalledProcessError as error:
            detail = f"JobSearch exited with code {error.returncode}. Check the local log and Excel status."
        except subprocess.TimeoutExpired:
            detail = "JobSearch exceeded its time limit. Verify the result before retrying."
        except (OSError, ValueError):
            detail = "JobSearch could not complete. Check the local installation and run log."
        finally:
            try:
                with closing(self.connect()) as db, db:
                    db.execute("UPDATE runs SET status=?, detail=? WHERE id=?", (status, detail, id_))
            finally:
                self.lock.release()

    def execute(self, id_, operation, count):
        folder = self.engine_dir(id_)
        request_path = folder / "request.json"
        if not self.root:
            return self.simulate(id_, operation, count, request_path)
        code = self.root / "code"
        launcher = str(code / "bin/apply")
        env = self.env
        if operation in ("plan", "submit"):
            python = code / ".venv/bin/python"
            command = [str(python) if python.is_file() else sys.executable,
                       str(Path(__file__).with_name("jobsearch_bridge.py").resolve()), str(request_path)]
            env = dict(env, PYTHONPATH=os.pathsep.join(filter(None, (str(code / "src"), env.get("PYTHONPATH")))))
            commands = [command]
        elif operation == "mail":
            commands = [[launcher, "mail-sync", "--since-state"], [launcher, "tracker", "apply-outbox"]]
        elif operation == "refresh":
            commands = [[launcher, "tracker", "pull"]]
        else:
            commands = [[launcher, "tracker", "apply-outbox"]]
        with os.fdopen(os.open(folder / "command.log", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as log:
            for command in commands:
                subprocess.run(command, cwd=code, stdout=log, stderr=subprocess.STDOUT,
                               timeout=36 * 3600 if operation == "submit" else 3600, check=True, env=env)
        if operation == "plan":
            count = sum(row.get("selected", False) for row in self.jobs(id_))
            return f"{count} eligible jobs ranked."
        return "JobSearch completed this action."

    def simulate(self, id_, operation, count, request_path):
        folder = self.engine_dir(id_)
        if operation == "plan":
            companies = ("Bracken Systems", "Fern Analytics", "Alder Robotics", "Ember Labs", "Pacific Signal",
                         "Lattice Works", "Cove Computing", "Ridge Transit", "Pine Research", "Tern Health")
            roles = ("Software Engineering Intern", "AI Engineering Intern", "Data Engineering Intern",
                     "Backend Engineering Intern", "Data Science Intern")
            directions = ("SWE", "AI", "Data Engineer", "SWE", "General Data")
            rows = [dict(job_key=f"sample-{rank}", rank=rank, selected=True, company=company, title=role,
                         direction=direction, template=direction, rank_score=round(98 - rank * 0.53, 2), status="planned")
                    for rank, (company, (role, direction)) in enumerate(
                        ((company, pair) for pair in zip(roles, directions) for company in companies), start=1)]
            tracked = {row[0] for row in self.demo_tracker()}
            rows = [row for row in rows if row["job_key"] not in tracked][:count]
            self.save_demo_jobs(folder, rows)
            return f"{len(rows)} sample jobs ranked."
        if operation == "submit":
            from time import sleep
            request = json.loads(request_path.read_text(encoding="utf-8"))
            ids = set(request["jobs"])
            rows = [row for row in self.jobs(request["planId"]) if row["job_key"] in ids]
            self.save_demo_jobs(folder, rows)
            attempted = {row[0] for row in self.demo_tracker()}
            for row in rows:
                if row["job_key"] in attempted:
                    row["status"] = "skipped"
                    continue
                row["status"] = "running"
                self.save_demo_jobs(folder, rows)
                sleep(0.22)
                row["status"] = "unconfirmed" if row["rank"] % 7 == 0 else "submitted_autonomous"
                self.save_demo_jobs(folder, rows)
            for row in rows:
                row["demo_excel"] = row["status"].startswith("submitted")
                row["demo_date"] = now()[:10]
            self.save_demo_jobs(folder, rows)
            return f"{len(rows)} sample jobs processed."
        return "Demo tracker refreshed with sample data."

    def demo_tracker(self):
        tracked = {row[0]: row for row in DEMO_ROWS}
        for path in sorted((self.runtime / f"{self.mode}-engine").glob("*/jobs.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            for row in data["jobs"]:
                if row.get("demo_excel"):
                    tracked[row["job_key"]] = (row["job_key"], row["company"], row["title"],
                                               "Applied", row["demo_date"])
        return list(tracked.values())

    @staticmethod
    def save_demo_jobs(folder, rows):
        temp = folder / "jobs.tmp"
        temp.write_text(json.dumps({"jobs": rows}), encoding="utf-8")
        temp.replace(folder / "jobs.json")
