import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from http.server import ThreadingHTTPServer
from server.main import handler_for
from server.workspace import RequestError, Workspace


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.workspace = Workspace(self.root / "runtime")

    def test_review_state_persists_and_updates_queue(self):
        before = self.workspace.applications()[0]
        self.assertTrue(before["needsReview"])
        self.workspace.review(before["id"], "done")
        reopened_workspace = Workspace(self.workspace.runtime)
        after = reopened_workspace.applications()[0]
        self.assertEqual(after["review"], "done")
        self.assertFalse(after["needsReview"])

    def test_invalid_review_and_operation(self):
        for invoke in (
            lambda: self.workspace.review("missing", "done"),
            lambda: self.workspace.review("demo-1", "invalid"),
            lambda: self.workspace.start(["submit"], 1, ""),
            lambda: self.workspace.start("plan", 0, ""),
        ):
            with self.assertRaises(RequestError):
                invoke()

    def test_duplicate_run_is_rejected_while_running(self):
        entered = threading.Event()
        release = threading.Event()

        def execute(*args):
            entered.set()
            release.wait(3)
            return "Done."

        self.workspace.execute = execute
        first = self.workspace.start("plan", 1, "")
        try:
            self.assertTrue(entered.wait(2))
            with self.assertRaises(RequestError) as error:
                self.workspace.start("mail", 1, "")
            self.assertEqual(error.exception.status, 409)
        finally:
            release.set()
        deadline = time.monotonic() + 2
        while self.workspace.runs()[0]["status"] == "running" and time.monotonic() < deadline:
            time.sleep(0.01)
        run = self.workspace.runs()[0]
        self.assertEqual(run["id"], first["id"])
        self.assertEqual(run["status"], "completed")

    def test_live_configuration_reads_tracker_without_exposing_email(self):
        engine = self.root / "engine"
        launcher = engine / "code/bin/apply"
        launcher.parent.mkdir(parents=True)
        mirror = engine / "tracker.jsonl"
        mirror.write_text(json.dumps({"company": "Sample", "title": "Intern", "email": "private@example.test"}))
        config = json.dumps({"paths": {"applications_mirror": str(mirror)}})
        launcher.write_text(f"#!/bin/sh\nprintf '%s\\n' '{config}'\n")
        launcher.chmod(0o700)
        workspace = Workspace(self.root / "connected", engine)
        self.assertEqual(workspace.applications()[0]["company"], "Sample")
        self.assertNotIn("email", workspace.applications()[0])
        with self.assertRaisesRegex(RequestError, "Type SUBMIT"):
            workspace.start("submit", 1, "")

    def test_selected_candidates_process_in_ranking_order(self):
        self.workspace.start("plan", 50, "")
        self.wait_for_runs()
        plan = self.workspace.dashboard()["plan"]
        self.assertEqual(len(plan["jobs"]), 50)
        with self.assertRaises(RequestError):
            self.workspace.start("submit", 1, "", plan["id"], ["unknown"])
        with self.assertRaises(RequestError):
            self.workspace.start("submit", 2, "", plan["id"], ["sample-2", "sample-2"])
        self.workspace.start("submit", 3, "", plan["id"], ["sample-7", "sample-5", "sample-2"])
        self.wait_for_runs()
        result = self.workspace.dashboard()["submission"]
        self.assertEqual([row["rank"] for row in result["jobs"]], [2, 5, 7])
        self.assertEqual(result["jobs"][0]["excel"], "Written to demo tracker")
        self.assertEqual(result["jobs"][2]["status"], "Unconfirmed")
        self.assertEqual(result["jobs"][2]["excel"], "")
        self.assertEqual(len(self.workspace.applications()), 8)

        self.workspace.start("plan", 50, "")
        self.wait_for_runs()
        reranked = self.workspace.dashboard()["plan"]["jobs"]
        self.assertNotIn("sample-2", [job["id"] for job in reranked])

    def wait_for_runs(self):
        deadline = time.monotonic() + 4
        while self.workspace.dashboard()["active"] and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertIsNone(self.workspace.dashboard()["active"])

    def test_two_clients_share_review_through_authenticated_api(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), handler_for(self.workspace, "example-token")) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"

            def request(path, method="GET", body=None):
                req = Request(base + path, method=method, data=json.dumps(body).encode() if body else None,
                              headers={"Authorization": "Bearer example-token", "Content-Type": "application/json"})
                with urlopen(req, timeout=3) as response:
                    return json.load(response)

            try:
                with self.assertRaises(HTTPError) as error:
                    urlopen(base + "/api/workspace", timeout=3)
                self.assertEqual(error.exception.code, 401)
                request("/api/applications/demo-1", "PATCH", {"review": "later"})
                updated = request("/api/workspace")["applications"][0]
                self.assertEqual(updated["review"], "later")
                self.assertFalse(updated["needsReview"])
                request("/api/runs", "POST", {"operation": "plan", "count": 3})
                self.wait_for_runs()
                ranked = request("/api/workspace")["plan"]
                request("/api/runs", "POST", {"operation": "submit", "planId": ranked["id"], "jobs": ["sample-2"]})
                self.wait_for_runs()
                submitted = request("/api/workspace")["submission"]
                self.assertEqual([job["id"] for job in submitted["jobs"]], ["sample-2"])
                with urlopen(base + "/", timeout=3) as page:
                    self.assertIn(b"Application workspace", page.read())
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
