"""Statutory deduction eligibility and limit computation for FY 2025–26.

All calculations use Python ``Decimal`` strictly. Never invents eligibility
and enforces Old vs New Regime restrictions aligned with the Income-tax Act,
1961 (amended by Finance Act, 2025).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Final

from app.services.tax_engine import DeductionInputs, determine_age_category
from app.utils.financial_year import ZERO_MONEY, to_decimal

# ---------------------------------------------------------------------------
# Centralised FY 2025–26 Deduction Caps (Verified Official Limits)
# ---------------------------------------------------------------------------

LIMIT_80CCE: Final[Decimal] = Decimal("150000.00")  # 80C + 80CCC + 80CCD(1)
LIMIT_80CCD_1B: Final[Decimal] = Decimal("50000.00")
LIMIT_80D_SELF_BELOW_60: Final[Decimal] = Decimal("25000.00")
LIMIT_80D_SELF_SENIOR: Final[Decimal] = Decimal("50000.00")
LIMIT_80D_PARENTS_BELOW_60: Final[Decimal] = Decimal("25000.00")
LIMIT_80D_PARENTS_SENIOR: Final[Decimal] = Decimal("50000.00")
LIMIT_80D_PREVENTIVE_SUBLIMIT: Final[Decimal] = Decimal("5000.00")
LIMIT_80TTA: Final[Decimal] = Decimal("10000.00")
LIMIT_80TTB: Final[Decimal] = Decimal("50000.00")
LIMIT_80U_NORMAL: Final[Decimal] = Decimal("75000.00")
LIMIT_80U_SEVERE: Final[Decimal] = Decimal("125000.00")
LIMIT_80DD_NORMAL: Final[Decimal] = Decimal("75000.00")
LIMIT_80DD_SEVERE: Final[Decimal] = Decimal("125000.00")
LIMIT_80G_CASH_MAX: Final[Decimal] = Decimal("2000.00")
PCT_80CCD2_NEW_ALL: Final[Decimal] = Decimal("0.14")
PCT_80CCD2_OLD_GOVT: Final[Decimal] = Decimal("0.14")
PCT_80CCD2_OLD_PRIVATE: Final[Decimal] = Decimal("0.10")
EMPLOYER_CONTRIB_AGG_CAP: Final[Decimal] = Decimal("750000.00")
FY_2025_26_END: Final[date] = date(2026, 3, 31)


@dataclass(frozen=True)
class SectionSummary:
    """Breakdown of claimed vs eligible vs remaining limits for one section."""

    section: str
    label: str
    claimed: Decimal
    eligible_old: Decimal
    eligible_new: Decimal
    limit_old: Decimal | None
    remaining_old: Decimal | None
    new_regime_allowed: bool
    note: str


@dataclass(frozen=True)
class AggregatedDeductions:
    """Result of aggregating all user deductions for both Old and New Regimes."""

    old_inputs: DeductionInputs
    new_inputs: DeductionInputs
    total_claimed: Decimal
    total_eligible_old: Decimal
    total_eligible_new: Decimal
    sec_80cce_claimed: Decimal
    sec_80cce_eligible: Decimal
    sec_80cce_remaining: Decimal
    sec_80d_self_limit: Decimal
    sec_80d_parents_limit: Decimal
    sec_80d_preventive_eligible: Decimal
    sec_80d_total_eligible: Decimal
    sec_80d_remaining: Decimal
    hra_exempt_old: Decimal
    section_summaries: tuple[SectionSummary, ...]
    warnings: tuple[str, ...]
    missing_info_notes: tuple[str, ...]


def compute_hra_exemption(
    *,
    basic_plus_da: Decimal,
    hra_received: Decimal,
    rent_paid: Decimal,
    is_metro: bool,
) -> Decimal:
    """Compute Section 10(13A) / Rule 2A HRA exemption (Old Regime only).

    Least of:
    1. Actual HRA received
    2. Rent paid minus 10% of salary (Basic + DA)
    3. 50% of salary (Metro) or 40% of salary (Non-Metro)
    """
    salary = max(to_decimal(basic_plus_da), ZERO_MONEY)
    hra = max(to_decimal(hra_received), ZERO_MONEY)
    rent = max(to_decimal(rent_paid), ZERO_MONEY)

    if salary <= ZERO_MONEY or hra <= ZERO_MONEY or rent <= ZERO_MONEY:
        return ZERO_MONEY

    excess_rent = max(rent - to_decimal(salary * Decimal("0.10")), ZERO_MONEY)
    pct = Decimal("0.50") if is_metro else Decimal("0.40")
    city_cap = to_decimal(salary * pct)
    return to_decimal(min(hra, excess_rent, city_cap))


def compute_single_entry_eligibility(
    *,
    section: str,
    category: str,
    amount_paid: Decimal,
    metadata: dict[str, Any],
    date_of_birth: date | None = None,
    residential_status: str = "resident",
    salary_basic_da: Decimal = ZERO_MONEY,
) -> tuple[Decimal, list[str]]:
    """Compute the standalone backend-validated eligible amount for one record.

    Note: Cross-entry aggregate caps (such as ₹1.5L 80CCE or ₹5,000 preventive
    health check-up) are additionally enforced in ``aggregate_deductions()``.
    """
    paid = max(to_decimal(amount_paid), ZERO_MONEY)
    warnings: list[str] = []
    age_cat = determine_age_category(date_of_birth, FY_2025_26_END) if date_of_birth else None
    is_resident = residential_status in ("resident", "rnor")

    if section in ("80C", "80CCC", "80CCD_1"):
        return to_decimal(min(paid, LIMIT_80CCE)), warnings

    if section == "80CCD_1B":
        return to_decimal(min(paid, LIMIT_80CCD_1B)), warnings

    if section == "80CCD_2":
        if salary_basic_da <= ZERO_MONEY:
            warnings.append(
                "Basic Salary + DA is not recorded yet; Section 80CCD(2) statutory "
                "10%/14% cap cannot be verified until salary income is entered."
            )
            return paid, warnings
        max_cap = to_decimal(salary_basic_da * PCT_80CCD2_NEW_ALL)
        if max_cap > EMPLOYER_CONTRIB_AGG_CAP:
            warnings.append(
                "Note aggregate ₹7.5L employer contribution ceiling across PF, NPS, and Superannuation."
            )
        return to_decimal(min(paid, max_cap)), warnings

    if section == "80D":
        if category == "preventive_checkup":
            return to_decimal(min(paid, LIMIT_80D_PREVENTIVE_SUBLIMIT)), warnings
        if category == "parents_insurance":
            is_senior = metadata.get("insured_age_group") == "senior"
            cap = LIMIT_80D_PARENTS_SENIOR if is_senior else LIMIT_80D_PARENTS_BELOW_60
            return to_decimal(min(paid, cap)), warnings
        is_senior_self = (
            metadata.get("insured_age_group") == "senior"
            or age_cat in ("senior", "super_senior")
        )
        cap = LIMIT_80D_SELF_SENIOR if is_senior_self else LIMIT_80D_SELF_BELOW_60
        return to_decimal(min(paid, cap)), warnings

    if section == "80E":
        loan_start_str = metadata.get("loan_start_date")
        if loan_start_str:
            try:
                start_dt = date.fromisoformat(str(loan_start_str))
                years_elapsed = FY_2025_26_END.year - start_dt.year
                if years_elapsed >= 8:
                    warnings.append(
                        "Section 80E deduction is limited to 8 assessment years starting "
                        "from the year repayment begins."
                    )
                    return ZERO_MONEY, warnings
            except ValueError:
                warnings.append("Invalid loan start date in metadata; verify 8-year eligibility.")
        return paid, warnings

    if section == "80G":
        payment_mode = str(metadata.get("payment_mode") or "").lower()
        if payment_mode == "cash" and paid > LIMIT_80G_CASH_MAX:
            warnings.append(
                "Cash donations above ₹2,000 do not qualify for deduction under Section 80G."
            )
            return ZERO_MONEY, warnings
        if category == "donation_100_no_limit":
            return paid, warnings
        if category == "donation_50_no_limit":
            return to_decimal(paid * Decimal("0.50")), warnings
        if category == "donation_100_limit":
            warnings.append(
                "100% Section 80G donation is subject to the 10% Adjusted Gross Total Income limit "
                "(verify qualifying limit before filing)."
            )
            return paid, warnings
        if category == "donation_50_limit":
            warnings.append(
                "50% Section 80G donation is subject to the 10% Adjusted Gross Total Income limit "
                "(verify qualifying limit before filing)."
            )
            return to_decimal(paid * Decimal("0.50")), warnings
        return ZERO_MONEY, warnings

    if section == "80TTA":
        if age_cat in ("senior", "super_senior"):
            warnings.append(
                "Senior citizens (60+) should claim Section 80TTB instead of Section 80TTA."
            )
            return ZERO_MONEY, warnings
        return to_decimal(min(paid, LIMIT_80TTA)), warnings

    if section == "80TTB":
        if not is_resident:
            warnings.append("Section 80TTB is restricted to resident senior citizens.")
            return ZERO_MONEY, warnings
        if age_cat not in ("senior", "super_senior"):
            warnings.append(
                "Section 80TTB requires the taxpayer to be 60 years or older in FY 2025–26."
            )
            return ZERO_MONEY, warnings
        return to_decimal(min(paid, LIMIT_80TTB)), warnings

    if section == "80U":
        if not is_resident:
            warnings.append("Section 80U applies only to resident individuals.")
            return ZERO_MONEY, warnings
        if not metadata.get("disability_certified"):
            warnings.append(
                "Section 80U requires self-certification confirmation of a valid medical certificate "
                "(do not upload medical documents)."
            )
            return ZERO_MONEY, warnings
        return (
            LIMIT_80U_SEVERE if category == "self_severe_disability" else LIMIT_80U_NORMAL
        ), warnings

    if section == "80DD":
        if not is_resident:
            warnings.append("Section 80DD applies only to resident individuals.")
            return ZERO_MONEY, warnings
        if not metadata.get("disability_certified"):
            warnings.append(
                "Section 80DD requires confirmation of dependent disability eligibility "
                "(do not upload medical documents)."
            )
            return ZERO_MONEY, warnings
        return (
            LIMIT_80DD_SEVERE if category == "dependent_severe_disability" else LIMIT_80DD_NORMAL
        ), warnings

    if section == "24B":
        warnings.append(
            "Section 24(b) home-loan interest is computed directly from your House Property "
            "records to prevent double-counting. This entry is kept as a reference note only."
        )
        return ZERO_MONEY, warnings

    if section == "10_13A_HRA":
        basic_da = to_decimal(metadata.get("basic_plus_da"))
        hra_rec = to_decimal(metadata.get("hra_received"))
        rent_paid = to_decimal(metadata.get("rent_paid"))
        is_metro = str(metadata.get("city_type") or "non_metro").lower() == "metro"
        if basic_da <= ZERO_MONEY or hra_rec <= ZERO_MONEY or rent_paid <= ZERO_MONEY:
            warnings.append(
                "HRA exemption requires Basic + DA, actual HRA received, and actual rent paid."
            )
            return ZERO_MONEY, warnings
        return (
            compute_hra_exemption(
                basic_plus_da=basic_da,
                hra_received=hra_rec,
                rent_paid=rent_paid,
                is_metro=is_metro,
            ),
            warnings,
        )

    return ZERO_MONEY, warnings


def aggregate_deductions(
    records: list[Any],
    *,
    date_of_birth: date | None,
    residential_status: str,
    employment_type: str,
    salary_basic_da: Decimal = ZERO_MONEY,
    savings_interest_income: Decimal = ZERO_MONEY,
    senior_deposit_interest_income: Decimal = ZERO_MONEY,
) -> AggregatedDeductions:
    """Aggregate all user deduction records into Old & New Regime ``DeductionInputs``."""
    warnings: list[str] = []
    missing_notes: list[str] = []

    age_cat = determine_age_category(date_of_birth, FY_2025_26_END) if date_of_birth else None
    is_senior = age_cat in ("senior", "super_senior")
    is_resident = residential_status in ("resident", "rnor")

    if date_of_birth is None:
        missing_notes.append(
            "Add your Date of Birth in Profile to verify senior-citizen limits for 80D and 80TTB."
        )

    by_section_claimed: dict[str, Decimal] = {}
    raw_80cce = ZERO_MONEY
    raw_80ccd_1b = ZERO_MONEY
    raw_80ccd_2 = ZERO_MONEY
    employer_sector = "private"

    raw_80d_self = ZERO_MONEY
    raw_80d_parents = ZERO_MONEY
    raw_80d_preventive = ZERO_MONEY
    parents_are_senior = False
    self_is_senior = is_senior

    raw_80e = ZERO_MONEY
    raw_80g = ZERO_MONEY
    raw_80tta = ZERO_MONEY
    raw_80ttb = ZERO_MONEY
    raw_80u = ZERO_MONEY
    raw_80dd = ZERO_MONEY
    raw_hra = ZERO_MONEY

    for rec in records:
        sec = rec.section
        cat = rec.deduction_category
        meta = rec.get_metadata() if hasattr(rec, "get_metadata") else {}
        paid = max(to_decimal(rec.amount_paid), ZERO_MONEY)
        by_section_claimed[sec] = by_section_claimed.get(sec, ZERO_MONEY) + paid

        single_elig, item_warns = compute_single_entry_eligibility(
            section=sec,
            category=cat,
            amount_paid=paid,
            metadata=meta,
            date_of_birth=date_of_birth,
            residential_status=residential_status,
            salary_basic_da=salary_basic_da,
        )
        warnings.extend(item_warns)

        if sec in ("80C", "80CCC", "80CCD_1"):
            raw_80cce += paid
        elif sec == "80CCD_1B":
            raw_80ccd_1b += paid
        elif sec == "80CCD_2":
            raw_80ccd_2 += paid
            if str(meta.get("employer_sector") or "").lower() == "government":
                employer_sector = "government"
        elif sec == "80D":
            if cat == "preventive_checkup":
                raw_80d_preventive += paid
            elif cat == "parents_insurance":
                raw_80d_parents += paid
                if meta.get("insured_age_group") == "senior":
                    parents_are_senior = True
            else:
                raw_80d_self += paid
                if meta.get("insured_age_group") == "senior":
                    self_is_senior = True
        elif sec == "80E":
            raw_80e += single_elig
        elif sec == "80G":
            raw_80g += single_elig
        elif sec == "80TTA":
            raw_80tta += paid
        elif sec == "80TTB":
            raw_80ttb += paid
        elif sec == "80U":
            raw_80u = max(raw_80u, single_elig)
        elif sec == "80DD":
            raw_80dd = max(raw_80dd, single_elig)
        elif sec == "10_13A_HRA":
            raw_hra += single_elig

    # 1. Section 80CCE combined cap (80C + 80CCC + 80CCD(1))
    elig_80cce = to_decimal(min(raw_80cce, LIMIT_80CCE))
    rem_80cce = to_decimal(max(LIMIT_80CCE - elig_80cce, ZERO_MONEY))

    # 2. Section 80CCD(1B)
    elig_80ccd_1b = to_decimal(min(raw_80ccd_1b, LIMIT_80CCD_1B))

    # 3. Section 80CCD(2) (Old vs New percentage cap)
    if salary_basic_da > ZERO_MONEY:
        old_pct = PCT_80CCD2_OLD_GOVT if employer_sector == "government" else PCT_80CCD2_OLD_PRIVATE
        elig_80ccd_2_old = to_decimal(min(raw_80ccd_2, to_decimal(salary_basic_da * old_pct)))
        elig_80ccd_2_new = to_decimal(
            min(raw_80ccd_2, to_decimal(salary_basic_da * PCT_80CCD2_NEW_ALL))
        )
    else:
        elig_80ccd_2_old = to_decimal(raw_80ccd_2)
        elig_80ccd_2_new = to_decimal(raw_80ccd_2)

    # 4. Section 80D (with ₹5,000 preventive check-up sub-limit INSIDE overall caps)
    self_limit = LIMIT_80D_SELF_SENIOR if self_is_senior else LIMIT_80D_SELF_BELOW_60
    parents_limit = LIMIT_80D_PARENTS_SENIOR if parents_are_senior else LIMIT_80D_PARENTS_BELOW_60
    prev_elig = to_decimal(min(raw_80d_preventive, LIMIT_80D_PREVENTIVE_SUBLIMIT))
    self_with_prev = to_decimal(min(raw_80d_self + prev_elig, self_limit))
    leftover_prev = to_decimal(max((raw_80d_self + prev_elig) - self_limit, ZERO_MONEY))
    # Only unused portion of preventive check-up (within ₹5k cap) spills to parents cap
    spill_prev = to_decimal(min(leftover_prev, prev_elig))
    parents_elig = to_decimal(min(raw_80d_parents + spill_prev, parents_limit))
    elig_80d = to_decimal(self_with_prev + parents_elig)
    rem_80d = to_decimal(max((self_limit + parents_limit) - elig_80d, ZERO_MONEY))

    # 5. Section 80TTA / 80TTB (mutually exclusive)
    elig_80tta = ZERO_MONEY
    elig_80ttb = ZERO_MONEY
    if is_senior and is_resident:
        cap_base = (
            min(raw_80ttb, senior_deposit_interest_income)
            if senior_deposit_interest_income > ZERO_MONEY
            else raw_80ttb
        )
        elig_80ttb = to_decimal(min(cap_base, LIMIT_80TTB))
    else:
        cap_base = (
            min(raw_80tta, savings_interest_income)
            if savings_interest_income > ZERO_MONEY
            else raw_80tta
        )
        elig_80tta = to_decimal(min(cap_base, LIMIT_80TTA))

    elig_80tta_ttb = to_decimal(elig_80tta + elig_80ttb)
    elig_other = to_decimal(raw_80u + raw_80dd)
    elig_hra = to_decimal(raw_hra)

    old_inputs = DeductionInputs(
        sec_80c=elig_80cce,
        sec_80d=elig_80d,
        sec_80ccd_1b=elig_80ccd_1b,
        sec_80ccd_2=elig_80ccd_2_old,
        sec_80e=to_decimal(raw_80e),
        sec_80g=to_decimal(raw_80g),
        sec_80tta_80ttb=elig_80tta_ttb,
        hra_exemption=elig_hra,
        other_deductions=elig_other,
    )
    # New Tax Regime (u/s 115BAC): ONLY Section 80CCD(2) is permitted!
    new_inputs = DeductionInputs(
        sec_80ccd_2=elig_80ccd_2_new,
    )

    total_claimed = to_decimal(sum(by_section_claimed.values(), ZERO_MONEY))
    total_elig_old = to_decimal(
        old_inputs.chapter_vi_a_total + old_inputs.sec_80ccd_2 + old_inputs.hra_exemption
    )
    total_elig_new = to_decimal(new_inputs.sec_80ccd_2)

    summaries = (
        SectionSummary(
            section="80CCE",
            label="80C + 80CCC + 80CCD(1) (Combined)",
            claimed=to_decimal(raw_80cce),
            eligible_old=elig_80cce,
            eligible_new=ZERO_MONEY,
            limit_old=LIMIT_80CCE,
            remaining_old=rem_80cce,
            new_regime_allowed=False,
            note="Old Regime only. Combined statutory cap ₹1,50,000.",
        ),
        SectionSummary(
            section="80CCD_1B",
            label="Section 80CCD(1B) (Additional NPS)",
            claimed=to_decimal(raw_80ccd_1b),
            eligible_old=elig_80ccd_1b,
            eligible_new=ZERO_MONEY,
            limit_old=LIMIT_80CCD_1B,
            remaining_old=to_decimal(max(LIMIT_80CCD_1B - elig_80ccd_1b, ZERO_MONEY)),
            new_regime_allowed=False,
            note="Old Regime only. Over and above ₹1,50,000 limit.",
        ),
        SectionSummary(
            section="80CCD_2",
            label="Section 80CCD(2) (Employer NPS)",
            claimed=to_decimal(raw_80ccd_2),
            eligible_old=elig_80ccd_2_old,
            eligible_new=elig_80ccd_2_new,
            limit_old=to_decimal(salary_basic_da * (PCT_80CCD2_OLD_GOVT if employer_sector == "government" else PCT_80CCD2_OLD_PRIVATE)) if salary_basic_da > ZERO_MONEY else None,
            remaining_old=None,
            new_regime_allowed=True,
            note="Allowed in BOTH regimes (up to 14% Basic+DA in New Regime; 10%/14% in Old).",
        ),
        SectionSummary(
            section="80D",
            label="Section 80D (Health Insurance)",
            claimed=to_decimal(raw_80d_self + raw_80d_parents + raw_80d_preventive),
            eligible_old=elig_80d,
            eligible_new=ZERO_MONEY,
            limit_old=to_decimal(self_limit + parents_limit),
            remaining_old=rem_80d,
            new_regime_allowed=False,
            note="Old Regime only. ₹5,000 preventive check-up sub-limit included inside cap.",
        ),
        SectionSummary(
            section="80E",
            label="Section 80E (Education Loan Interest)",
            claimed=by_section_claimed.get("80E", ZERO_MONEY),
            eligible_old=to_decimal(raw_80e),
            eligible_new=ZERO_MONEY,
            limit_old=None,
            remaining_old=None,
            new_regime_allowed=False,
            note="Old Regime only. Up to 8 assessment years.",
        ),
        SectionSummary(
            section="80G",
            label="Section 80G (Eligible Donations)",
            claimed=by_section_claimed.get("80G", ZERO_MONEY),
            eligible_old=to_decimal(raw_80g),
            eligible_new=ZERO_MONEY,
            limit_old=None,
            remaining_old=None,
            new_regime_allowed=False,
            note="Old Regime only. Cash > ₹2,000 ineligible.",
        ),
        SectionSummary(
            section="80TTA_TTB",
            label="Section 80TTA / 80TTB (Interest)",
            claimed=by_section_claimed.get("80TTA", ZERO_MONEY) + by_section_claimed.get("80TTB", ZERO_MONEY),
            eligible_old=elig_80tta_ttb,
            eligible_new=ZERO_MONEY,
            limit_old=LIMIT_80TTB if (is_senior and is_resident) else LIMIT_80TTA,
            remaining_old=to_decimal(
                max((LIMIT_80TTB if (is_senior and is_resident) else LIMIT_80TTA) - elig_80tta_ttb, ZERO_MONEY)
            ),
            new_regime_allowed=False,
            note="Old Regime only. 80TTA (₹10k) for <60; 80TTB (₹50k) for resident seniors.",
        ),
        SectionSummary(
            section="80U_DD",
            label="Section 80U / 80DD (Disability)",
            claimed=by_section_claimed.get("80U", ZERO_MONEY) + by_section_claimed.get("80DD", ZERO_MONEY),
            eligible_old=elig_other,
            eligible_new=ZERO_MONEY,
            limit_old=None,
            remaining_old=None,
            new_regime_allowed=False,
            note="Old Regime only. Fixed ₹75k / ₹1.25L on certified eligibility.",
        ),
        SectionSummary(
            section="10_13A_HRA",
            label="Section 10(13A) (HRA Exemption)",
            claimed=by_section_claimed.get("10_13A_HRA", ZERO_MONEY),
            eligible_old=elig_hra,
            eligible_new=ZERO_MONEY,
            limit_old=None,
            remaining_old=None,
            new_regime_allowed=False,
            note="Old Regime only. Least of HRA, Rent−10% Basic+DA, 50%/40% Basic+DA.",
        ),
    )

    return AggregatedDeductions(
        old_inputs=old_inputs,
        new_inputs=new_inputs,
        total_claimed=total_claimed,
        total_eligible_old=total_elig_old,
        total_eligible_new=total_elig_new,
        sec_80cce_claimed=to_decimal(raw_80cce),
        sec_80cce_eligible=elig_80cce,
        sec_80cce_remaining=rem_80cce,
        sec_80d_self_limit=self_limit,
        sec_80d_parents_limit=parents_limit,
        sec_80d_preventive_eligible=prev_elig,
        sec_80d_total_eligible=elig_80d,
        sec_80d_remaining=rem_80d,
        hra_exempt_old=elig_hra,
        section_summaries=summaries,
        warnings=tuple(dict.fromkeys(warnings)),
        missing_info_notes=tuple(dict.fromkeys(missing_notes)),
    )
