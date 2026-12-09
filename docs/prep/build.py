"""Build docs/prep/lab-N.html from template.html + lab-N.json + lab-N.viz.js.

python3 docs/prep/build.py 4          # builds lab-4.html and checks it in headless Chrome
"""

import json
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).parent


def build(n: str) -> pathlib.Path:
    data = json.loads((HERE / f"lab-{n}.json").read_text())
    meta = data.pop("meta")
    ids = [s["id"] for s in data["sections"]]
    assert len(ids) == len(set(ids)), "duplicate section ids"
    missing = [i for i in ids if i not in data["full"]]
    assert not missing, f"sections without a full answer: {missing}"
    for s in data["sections"]:
        assert s["part"] in data["chip"], f"{s['id']}: part {s['part']} has no chip"
    viz = (HERE / f"lab-{n}.viz.js").read_text() if (HERE / f"lab-{n}.viz.js").exists() else ""
    html = (HERE / "template.html").read_text()
    for k in ("title", "eyebrow", "h1", "lede", "search_hint", "key"):
        html = html.replace("{{" + k.upper() + "}}", meta[k])
    html = html.replace("/*{{VIZ}}*/", viz)
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = html.replace("{{DATA}}", payload)
    out = HERE / f"lab-{n}.html"
    out.write_text(html)
    return out


def check(path: pathlib.Path) -> None:
    r = subprocess.run(
        [
            "google-chrome",
            "--headless=new",
            "--disable-gpu",
            "--virtual-time-budget=8000",
            "--enable-logging=stderr",
            "--v=0",
            "--dump-dom",
            path.resolve().as_uri(),
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    dom = r.stdout
    for line in r.stderr.splitlines():
        if (
            "Uncaught" in line or "SyntaxError" in line or "TypeError" in line
        ) and "chrome-extension" not in line:
            print("  JS:", line[-300:])
    arts = dom.count("<article")
    bad = re.findall(r"class=\"viz\"[^>]*>(Не вдалося намалювати[^<]*)", dom)
    empty = len(re.findall(r"<figure class=\"viz\" id=\"viz-[A-Za-z0-9_]+\" hidden", dom))
    print(
        f"{path.name}: {len(path.read_bytes()) // 1024} KB, {arts} sections rendered, "
        f"{arts - empty} with a visual, {len(bad)} visual errors"
    )
    for b in bad:
        print("  ", b[:200])
    if arts == 0 or bad:
        sys.exit(1)


if __name__ == "__main__":
    for n in sys.argv[1:]:
        check(build(n))
