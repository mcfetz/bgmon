"""Endpoint `/api/report/pdf`: Validierung, Auth und Rendering-Vertrag."""

from __future__ import annotations

from datetime import datetime, timedelta

from bgmon_api.routes.report import LOCAL_TZ
from bgmon_api.services import report_pdf as report_pdf_service


def _berlin_today():
    return datetime.now(LOCAL_TZ).date()


def test_report_pdf_requires_authentication(client):
    response = client.get("/api/report/pdf")
    assert response.status_code == 401


def test_report_pdf_rejects_invalid_date(client, patient_user, auth_headers):
    response = client.get(
        "/api/report/pdf?start=30.12.2026&end=2026-12-30", headers=auth_headers(patient_user)
    )
    assert response.status_code == 400


def test_report_pdf_rejects_future_range(client, patient_user, auth_headers):
    today = _berlin_today()
    response = client.get(
        f"/api/report/pdf?start={today}&end={today + timedelta(days=1)}",
        headers=auth_headers(patient_user),
    )
    assert response.status_code == 400
    assert response.get_json()["error"] == "future_date_not_allowed"


def test_report_pdf_rejects_long_ranges(client, patient_user, auth_headers):
    today = _berlin_today()
    start = today - timedelta(days=90)
    response = client.get(
        f"/api/report/pdf?start={start}&end={today}", headers=auth_headers(patient_user)
    )
    assert response.status_code == 400


def test_report_pdf_streams_the_rendered_pdf(client, patient_user, auth_headers, monkeypatch):
    calls = {}

    def fake_render(start, end, token):
        calls.update(start=start, end=end, token=token)
        return b"%PDF-1.4 fake"

    monkeypatch.setattr(report_pdf_service, "render_report_pdf", fake_render)
    today = _berlin_today()
    start = today - timedelta(days=13)
    response = client.get(
        f"/api/report/pdf?start={start}&end={today}", headers=auth_headers(patient_user)
    )
    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    assert response.data == b"%PDF-1.4 fake"
    assert f"agp-bericht_{start}_{today}.pdf" in response.headers["Content-Disposition"]
    assert calls == {"start": start, "end": today, "token": patient_user._session.token}


def test_report_pdf_returns_502_when_rendering_fails(
    client, patient_user, auth_headers, monkeypatch
):
    def boom(start, end, token):
        raise report_pdf_service.ReportPdfError("chromium missing")

    monkeypatch.setattr(report_pdf_service, "render_report_pdf", boom)
    today = _berlin_today()
    response = client.get(
        f"/api/report/pdf?start={today}&end={today}", headers=auth_headers(patient_user)
    )
    assert response.status_code == 502
    assert response.get_json()["error"] == "report_pdf_failed"
