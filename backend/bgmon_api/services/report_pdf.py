"""AGP-Bericht serverseitig als PDF drucken.

Die Druckansicht des Berichts ist die HTML-Seite `/report` mit ihrem Print-CSS.
Ein headless Chromium (Playwright) laedt diese Seite wie ein Browser, schaltet auf
`media=print` und schreibt das PDF. Das ist der Weg fuer iOS-Geraete: seit iOS 27
ist `window.print()` in einer Home-Screen-Web-App wirkungslos (WebKit-Bug 327504),
das PDF laesst sich dort aber ueber das Share-Sheet drucken oder speichern.
"""

from __future__ import annotations

import json
import os
from datetime import date

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

# Die App laeuft im selben Container; gunicorn lauscht auf 0.0.0.0:5000.
REPORT_PDF_BASE_URL = os.environ.get("REPORT_PDF_BASE_URL", "http://127.0.0.1:5000")
REPORT_PDF_TIMEOUT_MS = int(os.environ.get("REPORT_PDF_TIMEOUT_MS", "30000"))


class ReportPdfError(RuntimeError):
    """Das PDF konnte nicht gerendert werden."""


def render_report_pdf(start: date, end: date, token: str) -> bytes:
    """Render `/report?start=&end=` mit dem Token des Aufrufers als A4-PDF."""
    url = f"{REPORT_PDF_BASE_URL}/report?start={start.isoformat()}&end={end.isoformat()}"
    # Die SPA schickt den Bearer-Token aus localStorage mit; vor dem Laden setzen.
    init_script = f"localStorage.setItem('bgmon_token', {json.dumps(token)});"
    try:
        with sync_playwright() as playwright:
            # Container: kein Sandbox-User, und /dev/shm ist mit 64 MB zu klein fuer Chromium.
            browser = playwright.chromium.launch(
                args=["--no-sandbox", "--disable-dev-shm-usage"]
            )
            try:
                context = browser.new_context()
                context.add_init_script(init_script)
                page = context.new_page()
                page.goto(url, wait_until="load", timeout=REPORT_PDF_TIMEOUT_MS)
                page.wait_for_selector(".report-container", timeout=REPORT_PDF_TIMEOUT_MS)
                page.emulate_media(media="print")
                return page.pdf(format="A4", print_background=True, prefer_css_page_size=True)
            finally:
                browser.close()
    except PlaywrightError as exc:
        raise ReportPdfError(str(exc)[:300]) from exc
