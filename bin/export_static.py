"""Freeze the Flask app into static HTML (outputs/site/) for sharing without a server."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from webapp.app import app  # noqa: E402

PAGES = {"/": "index.html", "/licences": "licences.html", "/reclaim": "reclaim.html", "/service": "service.html"}


def main():
    out = ROOT / "outputs" / "site"
    out.mkdir(parents=True, exist_ok=True)
    c = app.test_client()
    for url, fn in PAGES.items():
        html = c.get(url).get_data(as_text=True)
        for u, f in PAGES.items():
            html = html.replace(f'href="{u}"', f'href="{f}"')
        html = re.sub(r'href="/export/([a-z_]+)\.csv"', r'href="exports/\1.csv"', html)
        html = re.sub(r'<form method="get".*?</form>', '<p class="note">Filter available in the live app.</p>', html, flags=re.S)
        (out / fn).write_text(html)
    (out / "exports").mkdir(exist_ok=True)
    for name in ["licence_position", "reclaim_candidates", "kpi_monthly"]:
        (out / "exports" / f"{name}.csv").write_bytes(c.get(f"/export/{name}.csv").data)
    # one-file version for sharing: overview + software assets + service management
    pages = {fn: (out / fn).read_text() for fn in ["index.html", "licences.html", "service.html"]}
    head = pages["index.html"].split("<main>")[0]
    head = re.sub(r"<nav>.*?</nav>", '<nav><a href="#overview">Overview</a><a href="#assets">Software assets</a>'
                  '<a href="#service">Change, incident &amp; problem</a></nav>', head, flags=re.S)
    body = []
    for anchor, fn in [("overview", "index.html"), ("assets", "licences.html"), ("service", "service.html")]:
        main = pages[fn].split("<main>")[1].split('<p class="note" style="margin-top:36px">')[0]
        body.append(f'<section id="{anchor}" style="margin-bottom:48px">{main}</section>')
    foot = '<p class="note">Synthetic data for a fictional company · as at 30 Nov 2026 · static export of the Flask app</p>'
    (ROOT / "outputs" / "fleet_board.html").write_text(head + "<main>" + "".join(body) + foot + "</main></body></html>")
    print("static site ->", out)


if __name__ == "__main__":
    main()
