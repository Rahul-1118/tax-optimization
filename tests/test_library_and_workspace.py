"""Tests for the ChatGPT-style Tax Assistant Workspace & Indian Tax Library."""

from __future__ import annotations

import re

from flask import Flask
from flask.testing import FlaskClient

from app.extensions import db
from app.models.library import ResourceBookmark, TaxResource
from app.services.auth_service import register_user
from app.services.library_service import retrieve_library_documents, seed_default_library_resources

_META_CSRF_RE = re.compile(r'name="csrf-token"\s+content="([^"]+)"')


def _login(app: Flask, client: FlaskClient, email: str, *, is_admin: bool = False) -> int:
    with app.app_context():
        user = register_user(full_name="Lib User", email=email, password="Str0ng!Pass#2026")
        user.is_admin = is_admin
        db.session.commit()
        uid = user.id
    html = client.get("/auth/login").get_data(as_text=True)
    tok = _META_CSRF_RE.search(html).group(1)
    client.post("/auth/login", data={"csrf_token": tok, "email": email, "password": "Str0ng!Pass#2026"})
    return uid


def _csrf(client: FlaskClient, url: str = "/library/") -> str:
    html = client.get(url).get_data(as_text=True)
    return _META_CSRF_RE.search(html).group(1)


def test_chatgpt_workspace_structure_and_exclusions(app: Flask, client: FlaskClient) -> None:
    _login(app, client, "ws@example.com")
    html = client.get("/assistant/").get_data(as_text=True)
    assert "Tax Assistant" in html
    assert "New Chat" in html
    assert "Search Chats" in html
    assert "Indian Tax Library" in html
    assert "Recent Conversations" in html
    assert "Your Personal AI Tax Assistant" in html
    assert "Ask anything about Indian income tax..." in html
    assert "assistant-workspace.css" in html
    # Explicitly excluded ChatGPT clutter must NOT appear
    for forbidden in ("Explore GPTs", "Upgrade", "Plugins"):
        assert forbidden not in html


def test_library_seeded_categories_search_detail_and_bookmarks(app: Flask, client: FlaskClient) -> None:
    _login(app, client, "reader@example.com")
    with app.app_context():
        assert TaxResource.query.count() >= 20
        # Idempotent re-seeding adds zero duplicates
        assert seed_default_library_resources() == 0

    lib_html = client.get("/library/").get_data(as_text=True)
    for cat in (
        "Official Government Websites",
        "Income Tax Acts &amp; Rules",
        "Tax Sections &amp; Concepts",
        "Circulars &amp; Notifications",
        "Books &amp; Study Materials",
        "Tutorials &amp; Learning Resources",
    ):
        assert cat in lib_html

    # Search Section 80C
    srch_html = client.get("/library/?q=80C").get_data(as_text=True)
    assert "Section 80C" in srch_html

    # Detail page + bookmark toggle + recently viewed
    with app.app_context():
        res = TaxResource.query.filter_by(slug="concept-section-80c-80cce").first()
        assert res is not None
        rid = res.id

    detail_html = client.get(f"/library/{rid}").get_data(as_text=True)
    assert "Income-tax Act, 1961" in detail_html
    assert "https://incometaxindia.gov.in" in detail_html

    tok = _csrf(client, f"/library/{rid}")
    bm = client.post(f"/library/{rid}/bookmark", headers={"X-CSRFToken": tok}, json={})
    assert bm.status_code == 200
    assert bm.get_json()["bookmarked"] is True

    saved_html = client.get("/library/?saved=1").get_data(as_text=True)
    assert "Section 80C" in saved_html

    with app.app_context():
        assert ResourceBookmark.query.filter_by(resource_id=rid).count() == 1


def test_library_rag_distinguishes_1961_vs_2025_act(app: Flask) -> None:
    with app.app_context():
        fy25_docs = retrieve_library_documents("standard deduction 80C income tax act", financial_year="2025-26")
        assert any("1961" in d.legal_framework for d in fy25_docs)
        # Income-tax Act, 2025 must NOT silently override FY 2025-26 results
        assert not any(d.slug == "income-tax-act-2025" for d in fy25_docs)

        fy26_docs = retrieve_library_documents("Income-tax Act 2025 new law", financial_year="2026-27")
        assert any(d.slug == "income-tax-act-2025" for d in fy26_docs)


def test_library_admin_access_control_and_pending_default(app: Flask) -> None:
    normal_client = app.test_client()
    admin_client = app.test_client()
    _login(app, normal_client, "normal@example.com", is_admin=False)
    _login(app, admin_client, "admin@example.com", is_admin=True)

    # Ordinary user MUST get 403 on admin routes
    assert normal_client.get("/library/admin").status_code == 403
    assert normal_client.post("/library/admin/reindex", data={"csrf_token": _csrf(normal_client)}).status_code == 403

    # Admin can add a new resource — defaults strictly to pending_verification!
    tok = _csrf(admin_client, "/library/admin")
    add = admin_client.post(
        "/library/admin",
        data={
            "csrf_token": tok,
            "title": "CBDT Test Circular 2026",
            "category": "circulars_notifications",
            "organisation": "CBDT",
            "source_url": "https://incometaxindia.gov.in",
            "applicable_fy": "2025-26",
            "legal_framework": "Income-tax Act, 1961",
            "description": "Verification workflow test entry.",
        },
        follow_redirects=True,
    )
    assert add.status_code == 200
    with app.app_context():
        created = TaxResource.query.filter_by(title="CBDT Test Circular 2026").first()
        assert created is not None
        assert created.verification_status == "pending_verification"
        assert created.is_official is False
        cid = created.id

    # Admin can explicitly verify and trigger re-index
    tok2 = _csrf(admin_client, "/library/admin")
    upd = admin_client.post(
        f"/library/admin/{cid}/status",
        data={"csrf_token": tok2, "verification_status": "verified_official"},
        follow_redirects=True,
    )
    assert upd.status_code == 200
    with app.app_context():
        assert db.session.get(TaxResource, cid).verification_status == "verified_official"

    rx = admin_client.post("/library/admin/reindex", data={"csrf_token": tok2}, follow_redirects=True)
    assert rx.status_code == 200
    assert "re-indexed" in rx.get_data(as_text=True).lower()
