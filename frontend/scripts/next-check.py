"""Prueft eine Seite der neuen Oberflaeche mit Testdaten im Browser.

Aufruf (Dev-Server muss laufen, siehe docs/plans/frontend-next.md):
  python scripts/next-check.py /next/verlauf
  python scripts/next-check.py /next/mehr/grenzwerte --do steps.py

--do: Python-Datei mit `def steps(page, sent)`. `sent` ist die Liste aller
schreibenden Anfragen als (Methode, Pfad, Body). Assertions gehoeren dort hinein.
Es wird nie ein echter Server angesprochen: alle /api-Aufrufe sind simuliert.
"""

import argparse
import json
import math
import re
import runpy
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import sync_playwright

NOW = datetime.now(UTC).replace(second=0, microsecond=0)
SIZES = {"app": (375, 812), "safari": (375, 629)}


def iso(t):
    return t.isoformat()


def sgv(t, low=False):
    if low and NOW - t < timedelta(minutes=20):
        return 48
    m = t.timestamp() / 60
    return round(138 + 46 * math.sin(m / 97) + 18 * math.sin(m / 31))


def reading(t, low=False):
    return {"sgv": sgv(t, low), "trend": 3, "direction": "Flat", "timestamp": iso(t)}


def log(i, kind, value, unit, notes, minutes):
    return {
        "id": i, "entry_type": kind, "value": value, "unit": unit, "notes": notes,
        "created_at": iso(NOW - timedelta(minutes=minutes)), "created_by": "Test",
    }


LOGS = [
    log(1, "carbs", 4.5, "KE", "Pasta", 95),
    log(2, "insulin", 6, "U", None, 93),
    log(9, "insulin", 1, "U", "Korrektur", 93),
    log(3, "note", 0, "", "KE-Faktor von 1.0 auf 1.3 g/IE geändert. (Test)", 200),
    log(4, "alarm", 0, "", "Alarm: hoch", 260),
    log(5, "basal", 14, "U", None, 600),
    log(6, "carbs", 3, "KE", "Brot", 1500),
    log(7, "note", 0, "", "Sport", 1560),
    log(8, "success", 0, "", "Ziel erreicht", 1600),
]


def stock(days, **extra):
    return {
        "configured": True, "stock_units": 300, "stock_set_at": iso(NOW - timedelta(days=9)),
        "consumed_since_set_at": 120, "effective_stock": 180, "low_stock_days": 14,
        "days_left": days, "low_stock": days < 14, "usage_per_day": 14.5, "avg_daily_units": 14.5,
        "avg_daily_injections": 4.2, "active_days": 14, "lookback_days": 14, "lifetime_days": 14,
        **extra,
    }


STATS = {
    "mean": 142.3, "tir_percent": 78.4, "tir_below": 3.1, "tir_above": 18.5, "gmi": 6.7,
    "std_dev": 38.2, "readings": 287, "min": 61, "max": 244, "streak_hours": 50,
    "streak_started_at": iso(NOW - timedelta(hours=12, minutes=30)), "best_streak_hours": 190,
    "best_streak_achieved_at": iso(NOW - timedelta(days=20)),
    "daily_score": {"total": 62, "level": 2, "progress": 62, "breakdown": [
        {"label": "Einträge erfasst", "points": 6, "count": 3},
        {"label": "TIR ≥ 80%", "points": 15, "count": 1}]},
    "weekly_scores": [{"date": (NOW - timedelta(days=6 - i)).date().isoformat(),
                       "total": 40 + i * 6, "is_today": i == 6} for i in range(7)],
    "achievements": [
        {"id": "a", "name": "Erster Tag", "icon": "🌱", "description": "Ein Tag mit Einträgen",
         "unlocked": True},
        {"id": "b", "name": "Woche im Ziel", "icon": "🎯",
         "description": "7 Tage über 80 % im Zielbereich", "unlocked": False}],
    "insulin_stock": {"low_stock_days": 14, "bolus": stock(21), "basal": stock(9),
                      "needles": stock(40), "sensors": stock(28)},
}
GLOBAL = {
    "insulin_action_hours": 4.0, "correction_factor": 50.0, "compression_low_enabled": True,
    "compression_low_confidence_threshold": 70, "insulin_stock": 300, "basal_stock": 300,
    "needle_stock": 100, "sensor_stock": 2, "low_stock_days": 14,
}
LIMITS = {"critical_low": 54, "low": 70, "high": 180, "critical_high": 250,
          "no_data_after_minutes": 15, "basal_reminder_time": "21:30"}
PROFILES = [
    {"id": 1, "name": "Tag", "icon": "☀️", "start_time": "07:00", "webhook_token": "test",
     "assignments": [{"area": "push", "threshold": "high"},
                     {"area": "call", "threshold": "critical_low"}]},
    {"id": 2, "name": "Nacht", "icon": "🌙", "start_time": "22:00", "webhook_token": "test",
     "assignments": [{"area": "call", "threshold": "low"}]},
]
USER = {"id": 1, "email": "test@example.org", "display_name": "Testperson",
        "phone_number": "+49170000000", "twilio_from_number": "+49150000000",
        "is_active": True, "snooze_default_minutes": 15, "created_at": iso(NOW)}


def points(minutes):
    return [{"timestamp": iso(NOW + timedelta(minutes=m)), "predicted_sgv": 140 + m / 3,
             "lower_bound": 130 - m / 3, "upper_bound": 150 + m} for m in range(5, minutes + 1, 5)]


def report(start, end):
    first, last = (datetime.fromisoformat(d) for d in (start, end))
    dates = [(first + timedelta(days=i)).date().isoformat() for i in range((last - first).days + 1)]
    day = {"weekday": "Mo", "carbs_total": 120, "rapid_insulin_total": 18, "basal_insulin_total": 14,
           "total_insulin": 32, "low_events": 0, "data_coverage_percent": 97}
    curve = {"p5": 80, "p25": 110, "p50": 140, "p75": 170, "p95": 210}
    shares = {"time_below_54_percent": 0.5, "time_54_70_percent": 2.6, "time_70_180_percent": 78.4,
              "time_180_250_percent": 15, "time_above_250_percent": 3.5}
    return {
        "patient_name": "Testperson", "generated_at": f"{end}T08:00:00+01:00",
        "timezone": "Europe/Berlin", "period": {"start": start, "end": end, "num_days": len(dates)},
        "glucose_stats": {"mean": 142, "tir_percent": 78.4, "tir_below": 3.1, "tir_above": 18.5,
                          "gmi": 6.7, "gmi_mmol_mol": 50, "cv_percent": 27, "std_dev": 38,
                          "readings": 4000, "min_val": 61, "max_val": 244,
                          "data_coverage_percent": 97, **shares},
        "agp_curve": [{"bucket_index": i, "time_label": f"{i:02d}:00", **curve} for i in range(24)],
        "daily_profiles": [{"date": d, "readings": [], "avg": 142, **day} for d in dates],
        "monthly_overview": [{"date": d, "avg_sgv": 142, "reading_count": 280, **day}
                             for d in dates],
        "daily_protocols": [{"date": d, "weekday": "Mo", "intervals": [], "markers": [],
                             "marker_count": 0, "markers_truncated": False, "setting_changes": []}
                            for d in dates],
        "snapshot": {"mean_sgv": 142, "gmi": 6.7, "gmi_mmol_mol": 50, "tir_percent": 78.4,
                     "below_percent": 3.1, "above_percent": 18.5, "low_events_count": 0,
                     "low_events_avg_duration_minutes": None, "data_coverage_percent": 97,
                     "carbs_daily_avg": 120, "rapid_insulin_daily_avg": 18,
                     "basal_insulin_daily_avg": 14, "total_insulin_daily_avg": 32,
                     "coverage_profile": [], "low_events": [], "low_events_truncated": False},
        "meal_profile": [], "daily_pattern": [],
        "weekly_overview": [{"date": d, "avg_sgv": 142, "reading_count": 280, **day}
                            for d in dates],
    }


def answer(method, path, query, role, low):
    if method != "GET":
        if path.endswith(("/ml/train", "/ml/evaluate")):
            return {"job_id": "job1"}
        if path.endswith("/snooze") and method == "POST":
            return {"active": True, "snooze_until": iso(NOW + timedelta(minutes=15))}
        return {"id": 99, "ok": True}
    if path in ("/api/dashboard/history", "/api/dashboard/logs", "/api/log/"):
        start = datetime.fromisoformat(query["start"][0].replace("Z", "+00:00")) \
            if "start" in query else NOW - timedelta(hours=24)
        end = datetime.fromisoformat(query["end"][0].replace("Z", "+00:00")) \
            if "end" in query else NOW
        if path != "/api/dashboard/history":
            return [e for e in LOGS if start <= datetime.fromisoformat(e["created_at"]) <= end]
        hours = (end - start).total_seconds() / 3600
        step = 1 if hours <= 6 else 5 if hours <= 24 else 15 if hours <= 72 else 30
        out, t = [], start
        while t <= min(end, NOW):
            out.append(reading(t, low))
            t += timedelta(minutes=step)
        return out
    if path == "/api/dashboard/predictions":
        m = int(query.get("minutes", ["60"])[0])
        return {"status": "ready", "horizon_minutes": m, "points": points(m),
                "model_mae": 21.0, "baseline_mae": 30.0, "model_version": "test", "run_id": 1,
                "generated_at": iso(NOW), "context_end_at": iso(NOW), "reused": False}
    if path == "/api/dashboard/predictions/history":
        return [{"timestamp": iso(NOW - timedelta(minutes=m)),
                 "predicted_sgv": sgv(NOW - timedelta(minutes=m)) + 12} for m in range(1400, 0, -5)]
    if path == "/api/report":
        return report(query["start"][0], query["end"][0])
    if path.startswith("/api/family/"):
        return {"current": reading(NOW, low), "stats": STATS}
    if "/ml/" in path:
        return {"status": "completed", "kind": "train", "samples": 4200, "duration_s": 93,
                "metrics": [{"horizon": m, "model_mae": 12.0 + m / 6, "baseline_mae": 16.0 + m / 5,
                             "n_splits": 5} for m in (30, 60, 120)],
                "summaries": [{"horizon": m, "mae": 13.0 + m / 6, "model_version": "test",
                               "matched_points": 800, "completed_runs": 90, "run_count": 95}
                              for m in (30, 60, 120)],
                "quality": [], "versions": [], "window_days": 14, "evaluated_runs": 285}
    table = {
        "/api/auth/me": {**USER, "role": role},
        "/api/dashboard/current": reading(NOW, low),
        "/api/dashboard/stats": STATS,
        "/api/dashboard/thresholds": LIMITS,
        "/api/settings/thresholds": LIMITS,
        "/api/settings/global": GLOBAL,
        "/api/settings/preferences": {"snooze_default_minutes": 15, "color_mode": "auto",
                                      "color_bg_light": None, "color_primary_light": None,
                                      "color_bg_dark": None, "color_primary_dark": None,
                                      "dashboard_tiles": None},
        "/api/settings/twilio/numbers": {"numbers": ["+49150000000", "+49173000000"],
                                         "current": "+49150000000"},
        "/api/notifications/profiles": PROFILES,
        "/api/notifications/active": {"profile_id": 1},
        "/api/notifications/snooze": {"active": False, "snooze_until": None},
        "/api/log/carb-factor": {"current": {"factor": 1.3, "unit": "g/IE",
                                             "changed_at": iso(NOW)}, "history": []},
        "/api/users": [{**USER, "role": "patient"},
                        {**USER, "id": 2, "email": "admin@example.org", "role": "admin",
                         "display_name": "Zweite Person"}],
        "/api/dashboard/smart-alerts": {"alerts": []},
        "/api/version": {"version": "test"},
        "/api/alarms/vapid-public-key": {"public_key": ""},
        "/health": {"status": "ok", "version": "test"},
    }
    return table.get(path)


MEASURE = """() => {
  const out = [];
  const width = document.documentElement.clientWidth;
  const root = document.querySelector('.nx') ?? document.body;
  for (const el of root.querySelectorAll('*')) {
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height || el.closest('svg') || el.closest('[aria-hidden=true]')) continue;
    const name = el.tagName.toLowerCase() + '.' + String(el.className).split(' ')[0]
      + ' "' + (el.textContent ?? '').trim().slice(0, 24) + '"';
    if (r.right > width + 1 || r.left < -1) out.push('ragt seitlich heraus: ' + name);
    const tap = el.matches('a, button, select, input:not([type=file]), textarea');
    if (tap && !el.matches('.scrim') && !el.disabled) {
      const box = el.closest('label')?.getBoundingClientRect() ?? r;
      if (Math.max(box.height, r.height) < 43.5) out.push('Tippflaeche zu niedrig ('
        + Math.round(r.height) + 'px): ' + name);
    }
    if (el.matches('input:not([type=checkbox]), select, textarea')
        && parseFloat(getComputedStyle(el).fontSize) < 16) {
      out.push('Schrift unter 16px, iPhone zoomt: ' + name);
    }
  }
  return [...new Set(out)];
}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--base", default="http://127.0.0.1:5199")
    ap.add_argument("--role", default="admin", choices=["admin", "patient"])
    ap.add_argument("--low", action="store_true", help="aktueller Wert kritisch tief")
    ap.add_argument("--dark", action="store_true")
    ap.add_argument("--do", help="Python-Datei mit steps(page, sent)")
    ap.add_argument("--out", default="/tmp/next-check")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    problems = []

    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, (width, height) in SIZES.items():
            sent = []
            ctx = browser.new_context(
                viewport={"width": width, "height": height}, device_scale_factor=2, has_touch=True,
                is_mobile=True, locale="de-DE", timezone_id="Europe/Berlin",
                color_scheme="dark" if args.dark else "light", service_workers="block",
            )
            ctx.add_init_script("localStorage.setItem('bgmon_token', 'test')")
            page = ctx.new_page()

            def handle(route, _request, sent=sent, name=name):
                req = route.request
                url = urlparse(req.url)
                if req.method != "GET":
                    body = json.loads(req.post_data) if req.post_data else None
                    sent.append((req.method, url.path, body))
                data = answer(req.method, url.path, parse_qs(url.query), args.role, args.low)
                if data is None:
                    problems.append(f"{name}: keine Testdaten fuer {req.method} {url.path}")
                    return route.fulfill(status=404, json={"error": "no test data"})
                return route.fulfill(json=data)

            page.route(re.compile(r"^https?://[^/]+/(api/|health)"), handle)
            page.on("pageerror", lambda e, name=name: problems.append(f"{name}: JS-Fehler: {e}"))
            reply = page.goto(args.base + args.path, wait_until="networkidle")
            if reply and reply.status >= 400:
                problems.append(f"{name}: Seite liefert HTTP {reply.status}, falscher Dev-Server?")
            page.wait_for_timeout(1800)
            page.screenshot(path=out / f"{name}.png")
            problems += [f"{name}: {x}" for x in page.evaluate(MEASURE)]
            if args.do:
                try:
                    runpy.run_path(args.do)["steps"](page, sent)
                except Exception as e:
                    problems.append(f"{name}: steps fehlgeschlagen: {type(e).__name__}: {e}")
                page.wait_for_timeout(700)
                page.screenshot(path=out / f"{name}-nachher.png")
                problems += [f"{name} nachher: {x}" for x in page.evaluate(MEASURE)]
            ctx.close()
        browser.close()

    print(f"Bilder: {out}")
    if problems:
        print("\n".join(dict.fromkeys(problems)))
        sys.exit(1)
    print("OK")


if __name__ == "__main__":
    main()
