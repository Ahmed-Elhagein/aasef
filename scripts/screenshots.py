"""Take the README screenshots from a running AASEF instance (trained on the DkIT data).

    pip install playwright requests && python -m playwright install chromium
    python scripts/screenshots.py --url http://localhost:8000 --password '<admin password>'

Writes PNG files to docs/screenshots/. If no investigation exists yet, one is opened on the most recent high-severity
alert so the investigation screen has content (it is labelled as a demo investigation; delete it afterwards if you like).
"""
import argparse
from pathlib import Path
import requests
from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--email", default="admin@aasef.local")
    ap.add_argument("--password", required=True)
    ap.add_argument("--out", default=str(OUT), help="output folder (default docs/screenshots)")
    ap.add_argument("--browser", help="path to a Chrome/Chromium binary instead of Playwright's own")
    a = ap.parse_args()
    out = Path(a.out)
    B = a.url.rstrip("/")
    r = requests.post(f"{B}/api/auth/login", data={"username": a.email, "password": a.password})
    r.raise_for_status()
    tok = r.json()["access_token"]
    H = {"Authorization": f"Bearer {tok}"}

    alert = requests.get(f"{B}/api/alerts", headers=H, params={"severity": "high", "page_size": 1}).json()["items"][0]["id"]
    invs = requests.get(f"{B}/api/investigations", headers=H).json()["items"]
    inv = invs[0]["id"] if invs else requests.post(f"{B}/api/investigations", headers=H, json={
        "title": f"Demo investigation ({alert})", "alert_id": alert, "priority": "high"}).json()["id"]

    shots = [  # file, width, height, path, full page
        ("01-sign-in", 1440, 900, "/login", False),
        ("02-overview", 1440, 900, "/", True),
        ("03-alerts", 1440, 900, "/alerts", False),
        ("04-alert-detail", 1440, 900, f"/alerts/{alert}", True),
        ("05-signal-analysis", 1440, 900, "/signals", True),
        ("06-investigation", 1440, 900, f"/investigations/{inv}", True),
        ("07-assistant", 1440, 900, "/assistant", False),
        ("08-import-csv", 1440, 900, "/datasets/import", False),
        ("09-exports", 1440, 900, "/exports", False),
        ("10-model-performance", 1440, 900, "/models", True),
        ("11-how-it-works", 1440, 900, "/help", True),
        ("12-phone-alerts", 390, 844, "/alerts", False),
        ("13-phone-menu", 390, 844, "/alerts", "menu"),
    ]
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        br = p.chromium.launch(executable_path=a.browser) if a.browser else p.chromium.launch()
        for name, w, h, path, full in shots:
            pg = br.new_page(viewport={"width": w, "height": h}, device_scale_factor=2 if w < 500 else 1)
            pg.goto(B + "/login")
            if path != "/login":
                pg.evaluate("t => sessionStorage.setItem('aasef_token', t)", tok)
            pg.goto(B + path)
            pg.wait_for_load_state("networkidle")
            pg.wait_for_timeout(800)
            if full == "menu":
                pg.click("button.menubtn")
                pg.wait_for_timeout(400)
            pg.screenshot(path=str(out / f"{name}.png"), full_page=full is True)
            print("saved", name)
            pg.close()
        br.close()


if __name__ == "__main__":
    main()
