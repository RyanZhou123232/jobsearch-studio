"""Call the installed JobSearch engine for a ranked shortlist or exact selection.

This entry point runs with JobSearch's Python environment. Workflow files go
under Studio's runtime. The engine still owns its live tracker and outbox.
"""
from contextlib import contextmanager
from pathlib import Path
import json
import os
import sys

from apply import config, orchestrate
from apply.tracker import excel_apply


@contextmanager
def pipeline_lock(root):
    root.mkdir(parents=True, exist_ok=True)
    path = root / ".lock"
    with path.open("x", encoding="utf-8") as lock:
        lock.write(f"{os.getpid()} {orchestrate.iso()}")
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


def plan(run):
    feeds = run.scrape()
    if json.loads(feeds.read_text(encoding="utf-8")):
        run.select(run.p2(feeds))


def submit(run, request):
    source = Path(request["source"])
    selected = set(request["jobs"])
    rows = json.loads(source.read_text(encoding="utf-8"))["jobs"]
    run.jobs = [row for row in rows if row.get("selected") and row["job_key"] in selected]
    if len(run.jobs) != len(selected):
        raise ValueError("Selection does not match the saved shortlist.")
    run.save()
    ready = []
    ledger = run.ledger()
    for job in run.jobs:
        reason = ledger.duplicate(job["company"], job["title"], job["url"])
        if reason:
            job.update(status=orchestrate.SKIPPED, reason="JobSearch detected an earlier application attempt.")
        elif not Path(job["resume_pdf"]).is_file():
            job.update(status=orchestrate.SKIPPED, reason="The resume selected during ranking is unavailable.")
        else:
            ready.append(job)
    run.save()
    try:
        run.p1(ready)
    finally:
        # Preserve results already confirmed if a later job stops the batch.
        run.excel()
    try:
        result = excel_apply.apply_outbox()
    except (excel_apply.RefuseWrite, OSError):
        run.run["studio_excel"] = "pending"
        run.save()
        raise
    run.run["studio_excel"] = "pending" if result["waiting"] or result["conflicts"] else "completed"
    run.save()


def main(request_path):
    request = json.loads(Path(request_path).read_text(encoding="utf-8"))
    run_root = Path(request_path).parent
    engine_root = config.path("p4_runs")
    action = request["operation"]
    count = request["count"]
    args = orchestrate.build_parser().parse_args([
        "--dry-run" if action == "plan" else "--submit",
        "--n", str(count), "--p2-top", "250", "--run-root", str(run_root),
    ])
    args.ledger_root = [str(p) for p in config.paths_list("legacy_ledger_roots") if p.exists()]
    args.ledger_root += [str(engine_root), str(run_root.parent)]
    with pipeline_lock(engine_root):
        run = orchestrate.Run(args)
        # Studio's path is unique per run. Make the engine-generated identifier
        # unique too so outbox sources remain distinguishable.
        run.run_id += "-" + run_root.name
        run.run["run_id"] = run.run_id
        try:
            if action == "plan":
                plan(run)
            else:
                submit(run, request)
        except Exception as error:
            run.finish(f"{type(error).__name__}: {error}")
            raise
        run.finish()


if __name__ == "__main__":
    main(sys.argv[1])
