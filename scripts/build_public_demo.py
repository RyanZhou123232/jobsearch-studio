"""Export the same dashboard with fictional fixtures for static hosting."""
import json
from pathlib import Path
import shutil
import sys
import argparse
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from server.workspace import Workspace


def main(destination, mobile_export):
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
    if mobile_export:
        mobile = destination / "mobile"
        shutil.copytree(mobile_export, mobile, dirs_exist_ok=True)
        index = index.replace('<span id="mode" class="mode"></span>',
                              '<a class="mode" href="./mobile/">Mobile demo</a><span id="mode" class="mode"></span>')
        mobile_index = mobile / "index.html"
        html = mobile_index.read_text()
        html = html.replace("<head>", '<head><script src="../public-demo.js"></script>', 1)
        mobile_index.write_text(html)
    (destination / "index.html").write_text(index)
    (destination / "demo-data.json").write_text(json.dumps(fixtures))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--mobile", type=Path)
    args = parser.parse_args()
    main(args.destination, args.mobile)
