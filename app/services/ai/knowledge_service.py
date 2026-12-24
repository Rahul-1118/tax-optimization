"""Structured FY 2025–26 Indian Income Tax Knowledge Base & Lexical RAG Retriever.

Uses a pure-Python TF/IDF-style scoring retriever with phrase/section boosts so
no external embedding model downloads are required and retrieval runs reliably
offline. All URLs point strictly to verified official Indian government portals.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Final

_TOKEN_RE = re.compile(r"[a-z0-9()]+")
_STOPWORDS: Final[frozenset[str]] = frozenset({
    "the", "is", "are", "was", "were", "a", "an", "and", "or", "for", "of",
    "to", "in", "on", "at", "by", "with", "what", "how", "can", "i", "my",
    "me", "do", "does", "it", "this", "that", "about", "please", "tell",
    "explain", "give", "example", "examples", "if", "am", "be", "from", "as",
})


@dataclass(frozen=True)
class KnowledgeEntry:
    """Single structured, source-attributed tax reference record."""

    topic: str
    keywords: tuple[str, ...]
    financial_year: str
    kind: str  # "verified_rule" or "educational"
    summary: str
    source_name: str
    source_url: str
    tax_section: str = ""
    applicable_regimes: str = "Both Old & New Regimes"
    eligibility: str = "Individual / eligible taxpayers (verify specific conditions)"
    limits: str = ""
    conditions: str = ""
    effective_date: str = "2025-04-01"
    last_verified_date: str = "2025-04-01"


CURATED_KNOWLEDGE_FY2526: Final[tuple[KnowledgeEntry, ...]] = (
    KnowledgeEntry(
        topic="Income Tax Basics & Five Heads of Income",
        tax_section="Sections 4, 14 — Income-tax Act, 1961",
        keywords=("income tax", "what is income tax", "heads of income", "gross total income", "taxable income", "basics"),
        financial_year="2025-26",
        kind="educational",
        summary=(
            "Income tax is a direct tax levied by the Government of India on annual taxable income "
            "across five heads: (1) Salary, (2) House Property, (3) Profits & Gains from Business or Profession, "
            "(4) Capital Gains, and (5) Income from Other Sources. Gross Total Income minus eligible Chapter VI-A "
            "deductions equals Net Taxable Income (rounded to nearest ₹10 u/s 288A)."
        ),
        applicable_regimes="Both Old & New Regimes",
        source_name="Income Tax Department of India",
        source_url="https://www.incometax.gov.in",
    ),
    KnowledgeEntry(
        topic="New Tax Regime Slabs (Section 115BAC(1A)) — FY 2025–26",
        tax_section="Section 115BAC(1A)",
        keywords=("new regime", "115bac", "slab", "slabs", "rates", "compare", "old and new", "default regime"),
        financial_year="2025-26",
        kind="verified_rule",
        summary=(
            "Default New Tax Regime slabs for FY 2025–26 (AY 2026–27): Up to ₹4,00,000 = 0%; "
            "₹4L–₹8L = 5%; ₹8L–₹12L = 10%; ₹12L–₹16L = 15%; ₹16L–₹20L = 20%; "
            "₹20L–₹24L = 25%; above ₹24L = 30%. Uniform slabs apply to all ages. "
            "Standard deduction for salaried/pensioners is ₹75,000. Surcharge is capped at 25%."
        ),
        applicable_regimes="New Regime (Default)",
        limits="Max surcharge 25%; std deduction ₹75,000",
        conditions="Most Chapter VI-A deductions and HRA are disallowed except 80CCD(2).",
        source_name="Income Tax Department / Finance Act 2025",
        source_url="https://www.incometax.gov.in",
    ),
    KnowledgeEntry(
        topic="Old Tax Regime Slabs — FY 2025–26",
        tax_section="Finance Act 2025 — First Schedule",
        keywords=("old regime", "senior", "super senior", "age", "slab", "compare", "old and new"),
        financial_year="2025-26",
        kind="verified_rule",
        summary=(
            "Old Tax Regime slabs for FY 2025–26: Below 60 yrs (0–₹2.5L 0%, ₹2.5L–₹5L 5%, ₹5L–₹10L 20%, >₹10L 30%); "
            "Senior 60–79 (0–₹3L 0%, ₹3L–₹5L 5%, ₹5L–₹10L 20%, >₹10L 30%); "
            "Super Senior 80+ (0–₹5L 0%, ₹5L–₹10L 20%, >₹10L 30%). Standard deduction is ₹50,000. "
            "Eligible Chapter VI-A deductions, HRA, and self-occupied home-loan interest loss (up to ₹2L) apply."
        ),
        applicable_regimes="Old Regime (Optional Opt-In)",
        limits="Max surcharge 37% above ₹5 Cr; std deduction ₹50,000",
        conditions="Must be explicitly opted in when filing ITR within the applicable due date.",
        source_name="Income Tax India",
        source_url="https://incometaxindia.gov.in",
    ),
    KnowledgeEntry(
        topic="Section 87A Rebate & Marginal Relief — FY 2025–26",
        tax_section="Section 87A",
        keywords=("87a", "rebate", "12 lakh", "12,00,000", "12.75", "60000", "marginal relief", "zero tax"),
        financial_year="2025-26",
        kind="verified_rule",
        summary=(
            "Available strictly to resident individuals. New Regime: rebate up to ₹60,000 if normal taxable income "
            "is up to ₹12,00,000 (effective ₹12,75,000 gross salary after ₹75,000 standard deduction), plus marginal "
            "relief just above ₹12L so normal tax does not exceed income above ₹12L. Old Regime: rebate up to ₹12,500 "
            "if total income is up to ₹5,00,000 (no marginal relief). NEVER applies to special-rate capital gains (111A/112/112A)."
        ),
        applicable_regimes="Both (different limits)",
        eligibility="Resident individuals only (not NRIs or HUFs)",
        limits="₹60,000 (New) / ₹12,500 (Old)",
        source_name="India Budget / Finance Act 2025",
        source_url="https://www.indiabudget.gov.in",
    ),
    KnowledgeEntry(
        topic="Surcharge, Marginal Relief & Health and Education Cess",
        tax_section="Finance Act 2025 / Section 288B",
        keywords=("surcharge", "cess", "4%", "50 lakh", "1 crore", "2 crore", "5 crore", "rounding", "288a", "288b"),
        financial_year="2025-26",
        kind="verified_rule",
        summary=(
            "Surcharge applies above ₹50L (10%), ₹1Cr (15%), ₹2Cr (25%), and ₹5Cr (37% Old / capped at 25% New), "
            "with a 15% cap on dividend income and special-rate capital gains (u/s 111A/112/112A). "
            "Marginal relief prevents extra tax+surcharge from exceeding incremental income above thresholds. "
            "Health & Education Cess of 4% applies on (tax + surcharge). Final tax is rounded to nearest ₹10 u/s 288B."
        ),
        applicable_regimes="Both (25% cap in New)",
        limits="4% cess; 15% surcharge cap on 111A/112/112A/dividends",
        source_name="Income Tax India",
        source_url="https://incometaxindia.gov.in",
    ),
    KnowledgeEntry(
        topic="Standard Deduction (Section 16(ia))",
        tax_section="Section 16(ia)",
        keywords=("standard deduction", "75000", "50000", "salary", "pension"),
        financial_year="2025-26",
        kind="verified_rule",
        summary=(
            "Flat deduction from gross salary or pension income (not exceeding gross salary): "
            "₹75,000 under the New Tax Regime and ₹50,000 under the Old Tax Regime."
        ),
        applicable_regimes="Both (different amounts)",
        eligibility="Salaried employees and pensioners",
        limits="₹75,000 (New) / ₹50,000 (Old)",
        source_name="Income Tax Department",
        source_url="https://www.incometax.gov.in",
    ),
    KnowledgeEntry(
        topic="Section 80C / 80CCE Deductions",
        tax_section="Sections 80C, 80CCC, 80CCE",
        keywords=("80c", "80cce", "80ccc", "ppf", "elss", "epf", "lic", "nsc", "tuition", "principal", "tax saving fd"),
        financial_year="2025-26",
        kind="verified_rule",
        summary=(
            "Old Regime only. Combined maximum deduction of ₹1,50,000 across Section 80C "
            "(EPF, PPF, ELSS, life insurance premiums, NSC, 5-year tax-saving FD, eligible children tuition fees, "
            "home-loan principal repayment), Section 80CCC (pension funds), and Section 80CCD(1) (employee NPS)."
        ),
        applicable_regimes="Old Regime only",
        eligibility="Individuals and HUFs",
        limits="₹1,50,000 combined u/s 80CCE",
        conditions="Investments carry statutory lock-in periods (e.g. ELSS 3 yrs, 5-yr FD, PPF 15 yrs).",
        source_name="Income Tax India",
        source_url="https://incometaxindia.gov.in",
    ),
    KnowledgeEntry(
        topic="Section 80D Health Insurance & Preventive Check-up",
        tax_section="Section 80D",
        keywords=("80d", "health insurance", "medical", "parents", "preventive", "checkup", "mediclaim"),
        financial_year="2025-26",
        kind="verified_rule",
        summary=(
            "Old Regime only. Self/family cap ₹25,000 (₹50,000 if senior 60+); parents cap ₹25,000 "
            "(₹50,000 if senior 60+). Preventive health check-up sub-limit is ₹5,000 aggregate within those caps. "
            "Insurance premiums must be paid in non-cash mode (check-up may be cash)."
        ),
        applicable_regimes="Old Regime only",
        limits="Up to ₹50,000 (self) + ₹50,000 (parents) = ₹1,00,000 max",
        source_name="Income Tax India",
        source_url="https://incometaxindia.gov.in",
    ),
    KnowledgeEntry(
        topic="Section 80CCD NPS Contributions",
        tax_section="Sections 80CCD(1), 80CCD(1B), 80CCD(2)",
        keywords=("80ccd", "nps", "80ccd(1b)", "80ccd(2)", "employer nps", "pension"),
        financial_year="2025-26",
        kind="verified_rule",
        summary=(
            "80CCD(1): employee/self NPS inside ₹1.5L 80CCE limit (Old Regime). "
            "80CCD(1B): extra ₹50,000 self NPS Tier-I (Old Regime only). "
            "80CCD(2): employer NPS contribution allowed in BOTH regimes — up to 14% of Basic+DA in New Regime "
            "(private & govt) and 10% (private) / 14% (govt) in Old Regime."
        ),
        applicable_regimes="80CCD(2) Both; 80CCD(1)/(1B) Old only",
        limits="₹50,000 extra (1B); 10%/14% Basic+DA (2)",
        source_name="Income Tax Department",
        source_url="https://www.incometax.gov.in",
    ),
    KnowledgeEntry(
        topic="Section 80E, 80G, 80U & 80DD Deductions",
        tax_section="Sections 80E, 80G, 80U, 80DD",
        keywords=("80e", "education loan", "80g", "donation", "charity", "80u", "80dd", "disability"),
        financial_year="2025-26",
        kind="verified_rule",
        summary=(
            "Old Regime only. 80E: interest on higher-education loan (no upper cap, up to 8 AYs). "
            "80G: 50%/100% deduction on notified donations (cash above ₹2,000 disallowed). "
            "80U/80DD: ₹75,000 (40%–79% disability) or ₹1,25,000 (severe 80%+) subject to valid medical certificate."
        ),
        applicable_regimes="Old Regime only",
        source_name="Income Tax India",
        source_url="https://incometaxindia.gov.in",
    ),
    KnowledgeEntry(
        topic="Section 24(b) & House Property Income",
        tax_section="Sections 22–24(b), 71(3A)",
        keywords=("24b", "24(b)", "home loan", "house property", "rent", "let out", "self occupied", "nav", "gav"),
        financial_year="2025-26",
        kind="verified_rule",
        summary=(
            "Let-out property: GAV minus municipal taxes = NAV; minus 30% standard deduction u/s 24(a) "
            "and home-loan interest u/s 24(b). Self-occupied property interest loss capped at ₹2,00,000 in Old Regime "
            "and ₹0 in New Regime. Inter-head house-property loss set-off capped at ₹2L (Old) / ₹0 (New)."
        ),
        applicable_regimes="Let-out Both; Self-occupied loss Old only",
        limits="₹2,00,000 self-occupied / loss set-off (Old)",
        source_name="Income Tax India",
        source_url="https://incometaxindia.gov.in",
    ),
    KnowledgeEntry(
        topic="HRA Exemption (Section 10(13A) / Rule 2A)",
        tax_section="Section 10(13A)",
        keywords=("hra", "rent", "10(13a)", "metro", "non-metro", "house rent", "allowance"),
        financial_year="2025-26",
        kind="verified_rule",
        summary=(
            "Old Regime only. Exemption is the least of: (1) Actual HRA received, (2) Rent paid minus 10% of "
            "Basic+DA, (3) 50% of Basic+DA (Delhi, Mumbai, Kolkata, Chennai) or 40% (other cities)."
        ),
        applicable_regimes="Old Regime only",
        conditions="Requires actual rent payment and landlord PAN if annual rent exceeds ₹1,00,000 (not collected by this app).",
        source_name="Income Tax India",
        source_url="https://incometaxindia.gov.in",
    ),
    KnowledgeEntry(
        topic="Capital Gains Taxation (111A, 112A, 112, 50AA) — FY 2025–26",
        tax_section="Sections 111A, 112A, 112, 50AA",
        keywords=("capital gain", "stcg", "ltcg", "111a", "112a", "112", "50aa", "equity", "mutual fund", "property", "gold"),
        financial_year="2025-26",
        kind="verified_rule",
        summary=(
            "Listed equity/equity MF: ≤12 months STCG u/s 111A @ 20%; >12 months LTCG u/s 112A @ 12.5% above "
            "₹1,25,000 annual exemption. Property/gold: >24 months LTCG u/s 112 @ 12.5% (pre-23 Jul 2024 property "
            "has resident grandfathering option to review). Debt MFs bought on/after 1 Apr 2023 are STCG u/s 50AA at slab rates. "
            "87A rebate cannot offset 111A/112/112A tax; surcharge capped at 15%."
        ),
        applicable_regimes="Both Old & New Regimes",
        source_name="Income Tax India / Finance Act 2025",
        source_url="https://incometaxindia.gov.in",
    ),
    KnowledgeEntry(
        topic="Other Sources, Agricultural Income & 80TTA / 80TTB",
        tax_section="Sections 56–57(iia), 80TTA, 80TTB, 10(1)",
        keywords=("other sources", "dividend", "interest", "savings", "fd", "family pension", "80tta", "80ttb", "agricultural"),
        financial_year="2025-26",
        kind="verified_rule",
        summary=(
            "FD/RD/savings interest and dividends are taxed at slab rates (dividend surcharge capped at 15%). "
            "Family pension deduction u/s 57(iia): min(1/3, ₹25,000) New / min(1/3, ₹15,000) Old. "
            "Old Regime only: 80TTA ₹10,000 (below 60 savings interest) or 80TTB ₹50,000 (senior 60+ deposit interest). "
            "Agricultural income is exempt u/s 10(1) but subject to partial integration above ₹5,000 if non-agri income exceeds basic exemption."
        ),
        applicable_regimes="Varies (80TTA/TTB Old only)",
        source_name="Income Tax Department",
        source_url="https://www.incometax.gov.in",
    ),
    KnowledgeEntry(
        topic="Form 16, Form 26AS & Annual Information Statement (AIS)",
        tax_section="Section 203 / Rule 31",
        keywords=("form 16", "26as", "form 26as", "ais", "tis", "tds certificate", "reconcile"),
        financial_year="2025-26",
        kind="educational",
        summary=(
            "Form 16 is issued by employers showing salary paid and TDS deducted (Part A: TDS summary; Part B: salary breakup). "
            "Form 26AS is the annual tax-credit statement of TDS/TCS/advance tax paid. "
            "AIS (Annual Information Statement) adds high-value interest, dividends, mutual fund/equity sales, and property transactions. "
            "Always reconcile salary, interest, and capital gains with AIS & 26AS before filing ITR."
        ),
        applicable_regimes="Both Old & New Regimes",
        source_name="Income Tax Department / TRACES",
        source_url="https://www.tdscpc.gov.in",
    ),
    KnowledgeEntry(
        topic="TDS, Advance Tax & Self-Assessment Tax",
        tax_section="Sections 192–194, 208–211, 140A",
        keywords=("tds", "tax deducted at source", "advance tax", "self assessment", "234b", "234c", "instalment", "deadline"),
        financial_year="2025-26",
        kind="verified_rule",
        summary=(
            "TDS is deducted at source on salary (Sec 192), bank FD interest, rent, etc. "
            "If net tax payable after TDS exceeds ₹10,000, Advance Tax applies in 4 instalments: "
            "15% by 15 Jun, 45% by 15 Sep, 75% by 15 Dec, 100% by 15 Mar (senior citizens without business income are exempt). "
            "Any remaining balance before ITR filing is paid as Self-Assessment Tax u/s 140A."
        ),
        applicable_regimes="Both Old & New Regimes",
        limits="Threshold ₹10,000 net tax payable",
        source_name="Income Tax Department",
        source_url="https://www.incometax.gov.in",
    ),
    KnowledgeEntry(
        topic="Income Tax Return (ITR) Filing, Notices & Refunds",
        tax_section="Sections 139(1), 139(5), 143(1), 237",
        keywords=("itr", "file return", "filing", "notice", "143(1)", "refund", "due date", "belated", "revised", "itr-1", "itr-2"),
        financial_year="2025-26",
        kind="educational",
        summary=(
            "Choose ITR form by income heads (e.g. ITR-1 Sahaj for simple salaried residents ≤₹50L without capital gains; "
            "ITR-2 if capital gains/foreign assets/multiple properties exist; ITR-3/4 for business/profession). "
            "E-verify within 30 days of filing to process refunds. CPC issues intimation u/s 143(1) showing computed tax or refund; "
            "always verify notices directly inside the official e-Filing portal before responding."
        ),
        applicable_regimes="Both Old & New Regimes",
        source_name="Income Tax e-Filing Portal",
        source_url="https://www.incometax.gov.in",
    ),
)


def _tokenize(text: str) -> list[str]:
    tokens = _TOKEN_RE.findall((text or "").lower())
    return [t for t in tokens if len(t) > 1 and t not in _STOPWORDS]


# Precomputed IDF weights across the curated corpus (stdlib RAG index)
def _build_idf() -> dict[str, float]:
    n_docs = len(CURATED_KNOWLEDGE_FY2526)
    doc_freq: Counter[str] = Counter()
    for entry in CURATED_KNOWLEDGE_FY2526:
        blob = " ".join([entry.topic, entry.tax_section, " ".join(entry.keywords), entry.summary])
        for tok in set(_tokenize(blob)):
            doc_freq[tok] += 1
    return {tok: math.log((n_docs + 1) / (df + 1)) + 1.0 for tok, df in doc_freq.items()}


_IDF_INDEX: Final[dict[str, float]] = _build_idf()


def retrieve_relevant_knowledge(
    question: str,
    max_items: int = 4,
    *,
    financial_year: str = "2025-26",
    context_hint: str = "",
) -> list[KnowledgeEntry]:
    """Retrieve the top verified entries using keyword, section & TF/IDF scoring.

    ``context_hint`` lets follow-up questions (e.g. "give me an example") inherit
    the topic from the immediately preceding turn.
    """
    primary_q = (question or "").strip().lower()
    combined_q = f"{primary_q} {context_hint.strip().lower()}".strip()
    if not combined_q:
        return list(CURATED_KNOWLEDGE_FY2526[:2])

    q_tokens = _tokenize(primary_q)
    hint_tokens = _tokenize(context_hint)
    scored: list[tuple[float, KnowledgeEntry]] = []

    for entry in CURATED_KNOWLEDGE_FY2526:
        if entry.financial_year != financial_year and entry.financial_year != "2025-26":
            continue

        score = 0.0
        # Exact keyword/phrase boosts on current question (high weight)
        for kw in entry.keywords:
            if kw in primary_q:
                score += 6.0 if " " in kw else 4.0
            elif context_hint and kw in context_hint.lower():
                score += 2.2

        # Tax section mention boost (e.g. "80c", "115bac", "24(b)")
        sec_low = entry.tax_section.lower()
        for tok in q_tokens:
            if tok in sec_low:
                score += 3.0

        # TF/IDF lexical overlap
        doc_blob = " ".join([entry.topic, entry.tax_section, " ".join(entry.keywords), entry.summary])
        doc_tf = Counter(_tokenize(doc_blob))
        for tok in q_tokens:
            if doc_tf[tok] > 0:
                score += _IDF_INDEX.get(tok, 1.0) * (1.0 + math.log(doc_tf[tok]))
        for tok in hint_tokens:
            if doc_tf[tok] > 0:
                score += 0.35 * _IDF_INDEX.get(tok, 1.0)

        if score > 0:
            scored.append((score, entry))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    if scored:
        return [entry for _, entry in scored[:max_items]]

    return list(CURATED_KNOWLEDGE_FY2526[:2])
