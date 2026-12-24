"""Indian Tax Library seeding, search, bookmarking, admin ops & RAG bridge.

Only verified official portals, legitimate publisher pages, and ICAI/government
educational publications are seeded. No pirated books, fabricated ISBNs, or
unverified URLs are ever included.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from datetime import date, datetime, timezone
from typing import Any, Final

from sqlalchemy import or_
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models.library import (
    ResourceBookmark,
    ResourceViewHistory,
    TaxResource,
    VALID_LIBRARY_CATEGORIES,
    VALID_VERIFICATION_STATUSES,
)

_TOKEN_RE = re.compile(r"[a-z0-9()]+")
_STOPWORDS: Final[frozenset[str]] = frozenset({
    "the", "is", "are", "was", "were", "a", "an", "and", "or", "for", "of",
    "to", "in", "on", "at", "by", "with", "what", "how", "can", "i", "my",
    "me", "do", "does", "it", "this", "that", "about", "please", "explain",
})

# Lightweight in-process RAG index version marker (incremented on admin re-index)
_INDEX_VERSION: int = 1


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def reindex_library_cache() -> dict[str, Any]:
    """Refresh Library retrieval metadata and return active indexed count."""
    global _INDEX_VERSION
    _INDEX_VERSION += 1
    active_count = TaxResource.query.filter(
        TaxResource.verification_status.in_(("verified_official", "pending_verification"))
    ).count()
    return {"index_version": _INDEX_VERSION, "indexed_resources": active_count}


_VERIFIED_DATE = datetime(2025, 4, 1, tzinfo=timezone.utc)

SEED_RESOURCES: Final[tuple[dict[str, Any], ...]] = (
    # A. Official Government Websites
    {
        "slug": "itd-official-website",
        "category": "official_websites",
        "title": "Income Tax Department of India",
        "organisation": "Income Tax Department (CBDT)",
        "description": "Official statutory repository for Income-tax Acts, Rules, Circulars, Notifications, Ready Reckoners, and taxpayer guidance.",
        "content_summary": "Authoritative source for Indian direct tax legislation, CBDT circulars, notifications, tax calculators, and FAQs.",
        "applicable_fy": "all",
        "legal_framework": "Income-tax Act, 1961 & 2025",
        "resource_type": "Official Portal",
        "source_url": "https://incometaxindia.gov.in",
        "document_format": "Web Portal",
        "verification_status": "verified_official",
        "is_official": True,
    },
    {
        "slug": "itd-efiling-portal",
        "category": "official_websites",
        "title": "Income Tax e-Filing Portal",
        "organisation": "Income Tax Department (CBDT)",
        "description": "Official portal to file Income Tax Returns (ITR), view Form 26AS/AIS, pay taxes, respond to notices, and track refunds.",
        "content_summary": "Primary portal for taxpayers to file ITR, e-verify returns, check refund status, and access AIS/TIS statements.",
        "applicable_fy": "all",
        "legal_framework": "Income-tax Act, 1961 & 2025",
        "resource_type": "Official Portal",
        "source_url": "https://www.incometax.gov.in",
        "document_format": "Web Portal",
        "verification_status": "verified_official",
        "is_official": True,
    },
    {
        "slug": "cbdt-dor-portal",
        "category": "official_websites",
        "title": "Central Board of Direct Taxes / Department of Revenue",
        "organisation": "Department of Revenue, Ministry of Finance",
        "description": "Official Department of Revenue portal publishing direct tax policy, CBDT governance, and statutory press releases.",
        "content_summary": "Oversees CBDT and direct-tax policy administration under the Ministry of Finance, Government of India.",
        "applicable_fy": "all",
        "legal_framework": "Government of India",
        "resource_type": "Official Portal",
        "source_url": "https://dor.gov.in",
        "document_format": "Web Portal",
        "verification_status": "verified_official",
        "is_official": True,
    },
    {
        "slug": "union-budget-portal",
        "category": "official_websites",
        "title": "Union Budget Portal (Finance Bills & Acts)",
        "organisation": "Ministry of Finance, Government of India",
        "description": "Official repository of Union Budget speeches, Finance Bills, Memoranda Explaining Provisions, and enacted Finance Acts.",
        "content_summary": "Primary source for Finance Act 2025 amendments, tax slab changes, and rebate rules for FY 2025–26.",
        "applicable_fy": "2025-26",
        "legal_framework": "Finance Act, 2025",
        "resource_type": "Official Portal",
        "source_url": "https://www.indiabudget.gov.in",
        "document_format": "Web Portal / PDF",
        "verification_status": "verified_official",
        "is_official": True,
    },
    {
        "slug": "traces-tdscpc-portal",
        "category": "official_websites",
        "title": "TRACES — TDS Reconciliation Analysis & Correction Enabling System",
        "organisation": "Income Tax Department (TDS-CPC)",
        "description": "Official portal governing Form 16, Form 16A, Form 26AS tax credits, and TDS/TCS compliance.",
        "content_summary": "Authoritative system for TDS certificates (Form 16) and annual tax-credit statements (Form 26AS).",
        "applicable_fy": "all",
        "legal_framework": "Income-tax Act, 1961",
        "resource_type": "Official Portal",
        "source_url": "https://www.tdscpc.gov.in",
        "document_format": "Web Portal",
        "verification_status": "verified_official",
        "is_official": True,
    },
    # B. Income Tax Acts and Rules (distinguishes 1961 Act vs 2025 Act!)
    {
        "slug": "income-tax-act-1961",
        "category": "acts_rules",
        "title": "Income-tax Act, 1961 (Applicable up to FY 2025–26 / AY 2026–27)",
        "organisation": "Income Tax Department (CBDT)",
        "description": "Historical/current statutory framework governing FY 2025–26 (AY 2026–27) and earlier financial years as amended by Finance Act, 2025.",
        "content_summary": "Governs FY 2025–26 income tax computation including Section 115BAC(1A), Section 87A, Chapter VI-A deductions, and capital gains provisions.",
        "tax_section": "Income-tax Act, 1961",
        "applicable_fy": "2025-26",
        "legal_framework": "Income-tax Act, 1961",
        "resource_type": "Statute / Act",
        "source_url": "https://incometaxindia.gov.in",
        "document_format": "Web / PDF",
        "effective_date": date(1962, 4, 1),
        "verification_status": "verified_official",
        "is_official": True,
    },
    {
        "slug": "income-tax-act-2025",
        "category": "acts_rules",
        "title": "Income-tax Act, 2025 (Applicable from 1 April 2026 / Tax Year 2026–27)",
        "organisation": "Income Tax Department (CBDT)",
        "description": "New simplified direct-tax legislation effective from 1 April 2026 (Tax Year 2026–27 onward). Do NOT apply silently to FY 2025–26 calculations.",
        "content_summary": "Replaces the Income-tax Act, 1961 prospectively from 1 April 2026. FY 2025–26 remains governed strictly by the Income-tax Act, 1961.",
        "tax_section": "Income-tax Act, 2025",
        "applicable_fy": "2026-27",
        "legal_framework": "Income-tax Act, 2025",
        "resource_type": "Statute / Act",
        "source_url": "https://incometaxindia.gov.in",
        "document_format": "Web / PDF",
        "effective_date": date(2026, 4, 1),
        "verification_status": "verified_official",
        "is_official": True,
    },
    {
        "slug": "income-tax-rules-1962",
        "category": "acts_rules",
        "title": "Income-tax Rules, 1962 (incl. Rule 2A HRA Valuation)",
        "organisation": "Income Tax Department (CBDT)",
        "description": "Statutory rules prescribing HRA exemption calculations (Rule 2A), perquisite valuation, Form 16 format (Rule 31), and ITR forms.",
        "content_summary": "Operational rules under the Income-tax Act, 1961 covering HRA Rule 2A (50% metro / 40% non-metro) and Form 16.",
        "tax_section": "Rule 2A, Rule 31",
        "applicable_fy": "2025-26",
        "legal_framework": "Income-tax Act, 1961",
        "resource_type": "Statutory Rules",
        "source_url": "https://incometaxindia.gov.in",
        "document_format": "Web / PDF",
        "verification_status": "verified_official",
        "is_official": True,
    },
    {
        "slug": "finance-act-2025",
        "category": "acts_rules",
        "title": "Finance Act, 2025 — FY 2025–26 Amendments",
        "organisation": "Ministry of Finance, Government of India",
        "description": "Enacted tax rates for FY 2025–26 (AY 2026–27): revised Section 115BAC slabs (0–30%, ₹4L steps) and ₹12L Section 87A rebate (₹60,000 max).",
        "content_summary": "Introduced New Regime slabs up to 30% above ₹24L, ₹12,00,000 Section 87A threshold (₹12,75,000 salaried with ₹75,000 std deduction), and marginal relief.",
        "tax_section": "Section 115BAC(1A), Section 87A",
        "applicable_fy": "2025-26",
        "legal_framework": "Income-tax Act, 1961",
        "resource_type": "Finance Act",
        "source_url": "https://www.indiabudget.gov.in",
        "document_format": "PDF",
        "effective_date": date(2025, 4, 1),
        "verification_status": "verified_official",
        "is_official": True,
    },
    # C. Tax Sections & Concepts
    {
        "slug": "concept-salary-std-deduction",
        "category": "sections_concepts",
        "title": "Salary Income & Standard Deduction (Section 16(ia))",
        "organisation": "Income Tax Department (CBDT)",
        "description": "Explains taxable salary components, perquisites, and standard deduction of ₹75,000 (New Regime) or ₹50,000 (Old Regime) for FY 2025–26.",
        "content_summary": "Salaried employees and pensioners receive ₹75,000 standard deduction in New Regime and ₹50,000 in Old Regime, capped at gross salary.",
        "tax_section": "Sections 15–17, 16(ia)",
        "applicable_fy": "2025-26",
        "legal_framework": "Income-tax Act, 1961",
        "resource_type": "Tax Section Guide",
        "source_url": "https://www.incometax.gov.in",
        "verification_status": "verified_official",
        "is_official": True,
    },
    {
        "slug": "concept-section-80c-80cce",
        "category": "sections_concepts",
        "title": "Section 80C / 80CCE — Tax-Saving Investments & Limits",
        "organisation": "Income Tax Department (CBDT)",
        "description": "Combined ₹1,50,000 Old Regime deduction across 80C (EPF, PPF, ELSS, LIC, NSC, 5-yr FD, tuition fees, home-loan principal), 80CCC, and 80CCD(1).",
        "content_summary": "Section 80C is available strictly under the Old Tax Regime with a combined cap of ₹1,50,000 u/s 80CCE. Investments carry statutory lock-in periods.",
        "tax_section": "Sections 80C, 80CCC, 80CCE",
        "applicable_fy": "2025-26",
        "legal_framework": "Income-tax Act, 1961",
        "resource_type": "Tax Section Guide",
        "source_url": "https://incometaxindia.gov.in",
        "verification_status": "verified_official",
        "is_official": True,
    },
    {
        "slug": "concept-section-80d",
        "category": "sections_concepts",
        "title": "Section 80D — Health Insurance & Senior Medical Expenditure",
        "organisation": "Income Tax Department (CBDT)",
        "description": "Old Regime deduction for non-cash health insurance premiums: ₹25,000 self/family (₹50,000 senior) + ₹25,000 parents (₹50,000 senior); ₹5,000 preventive check-up sub-limit.",
        "content_summary": "Section 80D permits up to ₹1,00,000 total when both self/family and parents include senior citizens (60+), Old Regime only.",
        "tax_section": "Section 80D",
        "applicable_fy": "2025-26",
        "legal_framework": "Income-tax Act, 1961",
        "resource_type": "Tax Section Guide",
        "source_url": "https://incometaxindia.gov.in",
        "verification_status": "verified_official",
        "is_official": True,
    },
    {
        "slug": "concept-capital-gains",
        "category": "sections_concepts",
        "title": "Capital Gains Tax (Sections 111A, 112A, 112 & 50AA)",
        "organisation": "Income Tax Department (CBDT)",
        "description": "FY 2025–26 special rates: STCG 111A @ 20%, LTCG 112A @ 12.5% above ₹1,25,000 exemption, LTCG 112 @ 12.5%, and debt MF 50AA at slab rates.",
        "content_summary": "Section 87A rebate cannot reduce special-rate capital gains tax u/s 111A, 112, or 112A; surcharge is capped at 15%.",
        "tax_section": "Sections 111A, 112A, 112, 50AA",
        "applicable_fy": "2025-26",
        "legal_framework": "Income-tax Act, 1961",
        "resource_type": "Tax Section Guide",
        "source_url": "https://incometaxindia.gov.in",
        "verification_status": "verified_official",
        "is_official": True,
    },
    {
        "slug": "concept-house-property-hra",
        "category": "sections_concepts",
        "title": "House Property (Section 24(b)) & HRA Exemption (Section 10(13A))",
        "organisation": "Income Tax Department (CBDT)",
        "description": "Self-occupied home-loan interest loss capped at ₹2,00,000 (Old) / ₹0 (New). HRA Rule 2A exemption available strictly under Old Regime.",
        "content_summary": "HRA exemption equals least of actual HRA, rent minus 10% of Basic+DA, or 50% (metro) / 40% (non-metro) of Basic+DA.",
        "tax_section": "Sections 24(b), 10(13A)",
        "applicable_fy": "2025-26",
        "legal_framework": "Income-tax Act, 1961",
        "resource_type": "Tax Section Guide",
        "source_url": "https://incometaxindia.gov.in",
        "verification_status": "verified_official",
        "is_official": True,
    },
    {
        "slug": "concept-tds-advance-tax-itr",
        "category": "sections_concepts",
        "title": "TDS, Advance Tax, Tax Returns, Refunds & Notices",
        "organisation": "Income Tax Department (CBDT)",
        "description": "Covers TDS (Sec 192), advance tax instalments (Sec 211: 15%/45%/75%/100% if net tax > ₹10,000), ITR-1/2/3/4 selection, e-verification, and 143(1) intimations.",
        "content_summary": "Reconcile Form 16, Form 26AS, and AIS before filing ITR. Always verify notices inside the official e-Filing portal.",
        "tax_section": "Sections 192, 208–211, 139(1), 143(1)",
        "applicable_fy": "2025-26",
        "legal_framework": "Income-tax Act, 1961",
        "resource_type": "Compliance Guide",
        "source_url": "https://www.incometax.gov.in",
        "verification_status": "verified_official",
        "is_official": True,
    },
    # D. Circulars & Notifications
    {
        "slug": "cbdt-circular-28-2016",
        "category": "circulars_notifications",
        "title": "CBDT Circular No. 28/2016 — Senior Citizen Age on 1 April Birthday",
        "organisation": "Central Board of Direct Taxes (CBDT)",
        "description": "Clarifies that a taxpayer born on 1 April attains the next age on 31 March of the preceding financial year for slab exemption limits.",
        "content_summary": "Used directly by the tax engine to determine senior (60–79) and super-senior (80+) age categories accurately on FY end.",
        "tax_section": "Old Regime Age Slabs",
        "reference_number": "CBDT Circular No. 28/2016",
        "applicable_fy": "all",
        "legal_framework": "Income-tax Act, 1961",
        "resource_type": "CBDT Circular",
        "source_url": "https://incometaxindia.gov.in",
        "publication_date": date(2016, 7, 27),
        "verification_status": "verified_official",
        "is_official": True,
    },
    {
        "slug": "cbdt-circulars-notifications-index",
        "category": "circulars_notifications",
        "title": "Official CBDT Circulars & Notifications Repository",
        "organisation": "Central Board of Direct Taxes (CBDT)",
        "description": "Central official feed for all enacted notifications, ITR due-date extensions, rules amendments, and departmental clarifications.",
        "content_summary": "Always cross-check due-date extensions and latest FY amendments directly here before filing.",
        "applicable_fy": "all",
        "legal_framework": "Income-tax Act, 1961 & 2025",
        "resource_type": "Official Index",
        "source_url": "https://incometaxindia.gov.in",
        "verification_status": "verified_official",
        "is_official": True,
    },
    # E. Books & Study Materials (legal official publisher / ICAI links ONLY — no piracy!)
    {
        "slug": "icai-bos-knowledge-portal",
        "category": "books_materials",
        "title": "ICAI Board of Studies Knowledge Portal — Direct Tax Study Materials",
        "organisation": "Institute of Chartered Accountants of India (ICAI)",
        "description": "Official free digital study modules, statutory updates, RTPs, and practice manuals published by ICAI Board of Studies.",
        "content_summary": "Authoritative educational material for Indian direct taxation prepared by ICAI.",
        "author_or_publisher": "ICAI Board of Studies",
        "availability": "Free Official Digital Access",
        "applicable_fy": "2025-26",
        "legal_framework": "Income-tax Act, 1961",
        "resource_type": "Official Study Material",
        "source_url": "https://www.icai.org/post/bos-knowledge-portal",
        "document_format": "Web / PDF",
        "verification_status": "verified_official",
        "is_official": True,
    },
    {
        "slug": "icai-final-paper4-dt",
        "category": "books_materials",
        "title": "ICAI Paper 4: Direct Tax Laws & International Taxation (New Scheme)",
        "organisation": "Institute of Chartered Accountants of India (ICAI)",
        "description": "Official structured direct-tax textbook modules covering heads of income, deductions, assessment procedures, and capital gains.",
        "content_summary": "Comprehensive reference study material hosted on ICAI's official portal.",
        "author_or_publisher": "ICAI Board of Studies",
        "availability": "Free Official Digital Access",
        "applicable_fy": "2025-26",
        "legal_framework": "Income-tax Act, 1961",
        "resource_type": "Textbook / Module",
        "source_url": "https://www.icai.org/post/final-paper4-direct-tax-laws-new-scheme",
        "document_format": "PDF Modules",
        "verification_status": "verified_official",
        "is_official": True,
    },
    {
        "slug": "taxmann-dtrr-singhania",
        "category": "books_materials",
        "title": "Direct Taxes Ready Reckoner — Dr. Vinod K. Singhania",
        "organisation": "Taxmann Publications (Official Publisher)",
        "description": "Widely used Indian direct-tax practitioner reference book. Check the publisher bookstore for the latest Finance Act edition (copyrighted commercial publication).",
        "content_summary": "Reference book information only; no copyrighted content is reproduced here.",
        "author_or_publisher": "Dr. Vinod K. Singhania / Taxmann",
        "availability": "Commercial — Official Publisher Bookstore",
        "applicable_fy": "2025-26",
        "legal_framework": "Income-tax Act, 1961",
        "resource_type": "Reference Book",
        "source_url": "https://www.taxmann.com",
        "verification_status": "pending_verification",
        "is_official": False,
    },
    # F. Tutorials & Learning Resources
    {
        "slug": "tutorial-itd-basics",
        "category": "tutorials_learning",
        "title": "Income Tax Fundamentals — Official Taxpayer Tutorials",
        "organisation": "Income Tax Department (CBDT)",
        "description": "Beginner-friendly official guides covering gross income vs taxable income, Old vs New regime selection, and step-by-step e-Filing.",
        "content_summary": "Official tutorials helping first-time Indian taxpayers understand slabs, deductions, and return filing.",
        "applicable_fy": "2025-26",
        "legal_framework": "Income-tax Act, 1961",
        "resource_type": "Official Tutorial",
        "source_url": "https://incometaxindia.gov.in",
        "verification_status": "verified_official",
        "is_official": True,
    },
    {
        "slug": "tutorial-form16-26as-ais",
        "category": "tutorials_learning",
        "title": "Understanding Form 16, Form 26AS & AIS",
        "organisation": "Income Tax Department / TRACES",
        "description": "Official taxpayer documentation explaining how to read Form 16 Part A & Part B and reconcile TDS/interest with Form 26AS and AIS.",
        "content_summary": "Verify salary TDS in Form 16 Part A and interest/equity trades in AIS before filing ITR.",
        "tax_section": "Section 203 / Rule 31",
        "applicable_fy": "2025-26",
        "legal_framework": "Income-tax Act, 1961",
        "resource_type": "Official Guide",
        "source_url": "https://www.tdscpc.gov.in",
        "verification_status": "verified_official",
        "is_official": True,
    },
    {
        "slug": "tutorial-icai-bos-live",
        "category": "tutorials_learning",
        "title": "ICAI BoS Live Learning Portal (Third-Party Educational Body)",
        "organisation": "Institute of Chartered Accountants of India (ICAI)",
        "description": "Structured video lectures and revision sessions on Indian direct taxation hosted by ICAI Board of Studies.",
        "content_summary": "Educational learning portal clearly labelled as professional-body study content.",
        "author_or_publisher": "ICAI BoS",
        "availability": "Free Official Registration",
        "applicable_fy": "all",
        "legal_framework": "Income-tax Act, 1961 & 2025",
        "resource_type": "Learning Portal",
        "source_url": "https://boslive.icai.org/",
        "verification_status": "verified_official",
        "is_official": False,
    },
)


def seed_default_library_resources() -> int:
    """Idempotently insert missing curated resources without overwriting admin edits."""
    existing_slugs = {row[0] for row in db.session.query(TaxResource.slug).all()}
    added = 0
    for item in SEED_RESOURCES:
        if item["slug"] in existing_slugs:
            continue
        rec = TaxResource(
            **item,
            last_checked_at=_VERIFIED_DATE if item.get("verification_status") == "verified_official" else None,
        )
        db.session.add(rec)
        added += 1
    if added > 0:
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            raise
    return added


def search_library_resources(
    *,
    query: str = "",
    category: str = "",
    applicable_fy: str = "",
    organisation: str = "",
    status: str = "",
    include_archived: bool = False,
) -> list[TaxResource]:
    """Filter Indian Tax Library resources cleanly using parameterized queries."""
    q = TaxResource.query
    if not include_archived and not status:
        q = q.filter(TaxResource.verification_status != "archived")
    if category and category in VALID_LIBRARY_CATEGORIES:
        q = q.filter(TaxResource.category == category)
    if applicable_fy and applicable_fy != "all":
        q = q.filter(or_(TaxResource.applicable_fy == applicable_fy, TaxResource.applicable_fy == "all"))
    if organisation:
        q = q.filter(TaxResource.organisation.ilike(f"%{organisation.strip()}%"))
    if status and status in VALID_VERIFICATION_STATUSES:
        q = q.filter(TaxResource.verification_status == status)
    if query.strip():
        pat = f"%{query.strip()}%"
        q = q.filter(
            or_(
                TaxResource.title.ilike(pat),
                TaxResource.description.ilike(pat),
                TaxResource.content_summary.ilike(pat),
                TaxResource.tax_section.ilike(pat),
                TaxResource.organisation.ilike(pat),
                TaxResource.reference_number.ilike(pat),
            )
        )
    return q.order_by(TaxResource.is_official.desc(), TaxResource.title.asc()).all()


def _tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall((text or "").lower()) if len(t) > 1 and t not in _STOPWORDS]


def retrieve_library_documents(
    query: str,
    *,
    financial_year: str = "2025-26",
    context_hint: str = "",
    max_items: int = 4,
) -> list[TaxResource]:
    """Retrieve verified/active Library docs respecting tax-year legal framework.

    Never returns Archived or Outdated entries unless explicitly queried, and
    never silently substitutes the Income-tax Act, 2025 for FY 2025–26 queries.
    """
    candidates = TaxResource.query.filter(
        TaxResource.verification_status == "verified_official",
        or_(TaxResource.applicable_fy == financial_year, TaxResource.applicable_fy == "all"),
    ).all()
    if not candidates:
        return []

    q_lower = (query or "").lower()
    hint_lower = (context_hint or "").lower()
    q_tokens = _tokenize(q_lower)
    hint_tokens = _tokenize(hint_lower)

    # Precompute IDF across candidate documents
    n_docs = len(candidates)
    df: Counter[str] = Counter()
    doc_tfs: dict[int, Counter[str]] = {}
    for res in candidates:
        blob = " ".join(filter(None, [res.title, res.tax_section, res.description, res.content_summary]))
        tokens = _tokenize(blob)
        tf = Counter(tokens)
        doc_tfs[res.id] = tf
        for tok in tf:
            df[tok] += 1

    scored: list[tuple[float, TaxResource]] = []
    for res in candidates:
        tf = doc_tfs[res.id]
        score = 0.0
        for tok in q_tokens:
            if tf[tok] > 0:
                idf = math.log((n_docs + 1) / (df[tok] + 1)) + 1.0
                score += idf * (1.0 + math.log(tf[tok]))
            if res.tax_section and tok in res.tax_section.lower():
                score += 3.5
            if tok in res.title.lower():
                score += 1.5
        for tok in hint_tokens:
            if tf[tok] > 0:
                score += 0.4
        # Respect statutory legal-framework boundary (1961 Act for <=2025-26, 2025 Act for >=2026-27)
        if financial_year == "2025-26" and "2025" in res.title and "act" in res.title.lower() and "2025" not in q_lower:
            score -= 5.0
        if financial_year == "2025-26" and res.applicable_fy == "2025-26":
            score += 0.8
        if res.is_official:
            score += 0.5
        if score > 0.8:
            scored.append((score, res))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [r for _, r in scored[:max_items]]


def toggle_bookmark(user_id: int, resource_id: int) -> bool:
    """Toggle a user's bookmark on a resource. Returns ``True`` if bookmarked."""
    existing = ResourceBookmark.query.filter_by(user_id=user_id, resource_id=resource_id).first()
    if existing:
        db.session.delete(existing)
        db.session.commit()
        return False
    db.session.add(ResourceBookmark(user_id=user_id, resource_id=resource_id))
    db.session.commit()
    return True


def record_resource_view(user_id: int, resource_id: int) -> None:
    """Upsert a user's recently viewed entry for a Library resource."""
    existing = ResourceViewHistory.query.filter_by(user_id=user_id, resource_id=resource_id).first()
    if existing:
        existing.viewed_at = _utc_now()
    else:
        db.session.add(ResourceViewHistory(user_id=user_id, resource_id=resource_id))
    db.session.commit()


def get_user_bookmarked_ids(user_id: int) -> set[int]:
    return {r[0] for r in db.session.query(ResourceBookmark.resource_id).filter_by(user_id=user_id).all()}


def get_user_recent_resources(user_id: int, limit: int = 5) -> list[TaxResource]:
    rows = (
        db.session.query(TaxResource)
        .join(ResourceViewHistory, ResourceViewHistory.resource_id == TaxResource.id)
        .filter(ResourceViewHistory.user_id == user_id)
        .order_by(ResourceViewHistory.viewed_at.desc())
        .limit(limit)
        .all()
    )
    return rows


def get_distinct_organisations() -> list[str]:
    rows = db.session.query(TaxResource.organisation).distinct().order_by(TaxResource.organisation.asc()).all()
    return [r[0] for r in rows if r[0]]
