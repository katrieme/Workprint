"""Régénère les captures du README à partir d'un serveur de démo.

    python -m workprint_server demo   # données fictives
    python -m workprint_server run
    pip install playwright
    python docs/screenshots/capture.py --url http://localhost:8765 --password <mot de passe admin>

Utilise Microsoft Edge (ou Chrome avec --channel chrome) déjà installé.
"""

import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent
SHOTS = [
    ("overview-dark.png", "overview", "dark", None),
    ("overview-light.png", "overview", "light", None),
    ("repetitive-dark.png", "repetitive", "dark", None),
    ("rhythms-dark.png", "rhythms", "dark", None),
    ("settings-dark.png", "settings", "dark", None),
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8765")
    parser.add_argument("--password", required=True)
    parser.add_argument("--channel", default="msedge")
    args = parser.parse_args()

    with sync_playwright() as p:
        browser = p.chromium.launch(channel=args.channel)
        for name, tab, theme, _ in SHOTS:
            ctx = browser.new_context(
                viewport={"width": 1440, "height": 900},
                device_scale_factor=2,
                http_credentials={"username": "admin", "password": args.password},
                reduced_motion="reduce",
            )
            ctx.add_init_script(f"localStorage.setItem('ts-theme', '{theme}'); localStorage.setItem('ts-side', '0');")
            page = ctx.new_page()
            page.goto(f"{args.url}/#{tab}")
            page.wait_for_selector("#view .card")
            page.wait_for_timeout(600)
            # ne jamais publier un jeton, même de démo
            page.evaluate(
                """() => document.querySelectorAll('pre.cmd, .card code').forEach(el => {
                    el.textContent = el.textContent.replace(/[A-Za-z0-9_-]{24,}/g, '<jeton>');
                })"""
            )
            page.screenshot(path=str(OUT / name))
            print("capture", name)
            ctx.close()
        browser.close()


if __name__ == "__main__":
    main()
