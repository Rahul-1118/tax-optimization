# Indian Income Tax Deduction Rules Reference — FY 2025–26 (AY 2026–27)

- **Financial Year:** 1 April 2025 – 31 March 2026 (`FY 2025–26`)
- **Assessment Year:** 1 April 2026 – 31 March 2027 (`AY 2026–27`)
- **Statutory Basis:** Income-tax Act, 1961 (Chapter VI-A & Section 10(13A) / Rule 2A) as amended through Finance Act, 2025
- **Verification Date:** 2026-12-23

## Official Sources
1. Income Tax Department of India — [https://www.incometax.gov.in](https://www.incometax.gov.in)
2. Income Tax India (Act & Rules) — [https://incometaxindia.gov.in](https://incometaxindia.gov.in)
3. Union Budget & Finance Act, 2025 — [https://www.indiabudget.gov.in](https://www.indiabudget.gov.in)

---

## Deduction Sections, Caps & Regime Eligibility

| Section | Description | Maximum Deduction Limit | Old Regime | New Regime (115BAC) | Conditions / Restrictions |
| --- | --- | --- | :---: | :---: | --- |
| **80C + 80CCC + 80CCD(1)** (u/s **80CCE**) | EPF, PPF, ELSS, LIC, NSC, 5-yr Tax-Saving FD, Tuition Fees, Home Loan Principal, Pension Funds, Employee NPS | **₹1,50,000** combined | Allowed | Disallowed | Aggregate cap across all three sections combined. |
| **80CCD(1B)** | Additional self contribution to NPS Tier-I | **₹50,000** | Allowed | Disallowed | Over and above ₹1,50,000 Section 80CCE limit. |
| **80CCD(2)** | Employer contribution to NPS Tier-I | **Old:** 10% (Private) / 14% (Govt) of Basic+DA<br>**New:** **14%** of Basic+DA (All employees) | Allowed | **Allowed** | Subject to aggregate ₹7.5L employer ceiling across PF, NPS & Superannuation. |
| **80D** | Health insurance premium & medical exp. | Self/Family: ₹25,000 (₹50,000 senior)<br>Parents: ₹25,000 (₹50,000 senior) | Allowed | Disallowed | Preventive health check-up sub-limit **₹5,000** aggregate *within* overall caps. |
| **80E** | Interest on higher-education loan | No monetary cap | Allowed | Disallowed | Up to 8 assessment years from repayment start. |
| **80G** | Donations to notified funds/charities | 100% or 50% (with/without 10% AGTI limit) | Allowed | Disallowed | Cash donations > **₹2,000** are ineligible. |
| **80TTA** | Savings account interest | **₹10,000** | Allowed | Disallowed | Below 60 years; capped at actual savings interest. |
| **80TTB** | Bank/PO deposit interest (savings + FD + RD) | **₹50,000** | Allowed | Disallowed | Resident senior citizens (60+) only; mutually exclusive with 80TTA. |
| **80U** | Resident individual with disability | ₹75,000 (40–79%) / ₹1,25,000 (80%+) | Allowed | Disallowed | Requires valid medical certificate confirmation (no file stored). |
| **80DD** | Dependent with disability | ₹75,000 (40–79%) / ₹1,25,000 (80%+) | Allowed | Disallowed | Requires eligibility confirmation (no file stored). |
| **24(b)** | Home-loan interest | Tracked in House Property module | Conditional | Let-out only | Computed in Phase 4 House Property head to prevent double-counting. |
| **10(13A)** / Rule 2A | House Rent Allowance (HRA) exemption | Least of: actual HRA, Rent − 10% Basic+DA, 50% (Metro) / 40% (Non-Metro) Basic+DA | Allowed | Disallowed | Metro = Delhi, Mumbai, Kolkata, Chennai; requires actual rent paid. |

---

## Known Limitations (Phase 5)
- **Section 80G 10% AGTI qualifying limit** flags a warning for manual verification on limit-subject categories (`donation_100_limit` / `donation_50_limit`).
- **Employer ₹7,50,000 aggregate perquisite cap** (PF + NPS + Superannuation) is noted as a warning rather than automatically computing taxable excess perquisites.
- **Section 24(b)** entries inside Deduction Management are stored strictly as reference notes (`eligible_amount = ₹0.00`) so home-loan interest entered in House Property is never double-counted.
- **No document uploads or medical records** are collected or stored.
