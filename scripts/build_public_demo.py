"""Export the same dashboard with fictional fixtures for static hosting."""
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from server.workspace import Workspace


def main(destination):
    destination.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as runtime:
        workspace = Workspace(runtime)
        run = workspace.engine_dir("demo")
        run.mkdir(parents=True)
        workspace.simulate("demo", "plan", 50, run / "request.json")
        fixtures = {
            "applications": workspace.applications(),
            "activity": workspace.activity()[0],
            "jobs": workspace.visible_jobs("demo", {}),
        }
    for name in ("style.css", "app.js", "public-demo.js"):
        shutil.copyfile(ROOT / "web" / name, destination / name)
    index = (ROOT / "web" / "index.html").read_text()
    index = index.replace('href="/style.css"', 'href="./style.css"')
    index = index.replace('<script src="/app.js" defer></script>',
                          '<script src="./public-demo.js" defer></script>\n  <script src="./app.js" defer></script>')
    (destination / "index.html").write_text(index)
    (destination / "demo-data.json").write_text(json.dumps(fixtures))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
