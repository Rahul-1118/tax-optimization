# Design System Documentation — Phase 8

Original **Premium FinTech SaaS** visual identity built exclusively for the **AI-Powered Indian Tax Planning and Optimisation System**. Zero layouts, colors, components, or stylesheets were copied from any external project.

---

## 1. Brand Identity
- **Logo Mark:** [logo-mark.svg](app/static/images/logo-mark.svg) — geometric Deep Teal (`#102D35`) shield/ledger frame, Emerald (`#176B5B`) rising curve, and Warm Gold (`#D6A85F`) accent node.
- **Tone:** Trustworthy, calm, financial precision, beginner-friendly clarity.

## 2. Colour Token System (`design-tokens.css` & `themes.css`)
| Role | Token | Light Value |
| --- | --- | --- |
| Primary Brand | `--brand-deep-teal` | `#102D35` |
| Secondary / Accent | `--brand-emerald` | `#176B5B` |
| Soft Highlight | `--brand-soft-mint` | `#E8F2EF` |
| Canvas Background | `--color-bg` | `#F5F7F8` |
| Surface / Card | `--color-surface` | `#FFFFFF` |
| Accent Gold | `--brand-warm-gold` | `#D6A85F` |
| Primary Text | `--color-text` | `#172B32` |
| Secondary Text | `--color-text-secondary` | `#64747A` |
| Muted Text | `--color-text-muted` | `#5E6D73` |

Dark theme semantic tokens activate via `<html data-theme="dark">` (persisted cleanly in `localStorage`). Status colors (success, warning, error, info) are always paired with descriptive text — never color alone.

## 3. Typography (`typography.css`)
- **Primary font:** `Inter` with system sans-serif fallback (`--font-sans`).
- **Tabular financial numbers:** `.money`, `.kpi-value`, `.num-col`, `.live-summary-value` use `font-variant-numeric: tabular-nums`.
- **Scale:** `12px` (`--text-xs`), `14px` (`--text-sm`), `15px` (`--text-base`), `16px` (`--text-md`), `18px` (`--text-lg`), `22px` (`--text-xl`), `28px` (`--text-2xl`), `34px` (`--text-3xl`).

## 4. Spacing, Radii & Elevation
- **Spacing baseline:** 4px increments (`--space-1` = 4px through `--space-10` = 64px).
- **Border radii:** Restrained SaaS geometry (`4px`, `6px`, `8px`, `12px`, `pill`).
- **Shadows:** Subtle teal-tinted elevation (`--shadow-xs`, `--shadow-sm`, `--shadow-md`).

## 5. Modular CSS Architecture (`app/static/css/`)
Loaded in deterministic cascade order via `style.css`:
1. `design-tokens.css` — palette, typography, spacing, radii, shadows, z-index
2. `themes.css` — dark theme overrides
3. `typography.css` — hierarchy & tabular numerals
4. `base.css` — reset, focus-visible, skip link, `prefers-reduced-motion`
5. `layout.css` — header, navigation, containers, grids
6. `components.css` — buttons, cards, badges, forms, alerts, tables, chat, skeletons, progress bars
7. `utilities.css` — minimal spacing/accessibility helpers

## 6. Navigation Architecture Standard
Planned 7 logical top-level groups for Phase 9 full rollout:
1. Dashboard
2. My Tax Profile
3. Tax Planning (Income, Deductions, Regime Calculator)
4. AI Tax Assistant
5. Tax Resources
6. Reports & Analytics
7. Settings

## 7. Iconography
- Unified inline Lucide-style SVG macro in [\_icons.html](app/templates/components/_icons.html) (`stroke-width: 1.75`, `currentColor`, `aria-hidden="true"`).

## 8. Chart.js & PDF Visual Alignment
- Chart.js scripts (`analytics.js`, `tax.js`, `income.js`) and ReportLab PDF reports (`pdf_report_service.py`) share the exact `#102D35`, `#176B5B`, `#D6A85F`, `#E8F2EF`, `#64747A` identity.

## 9. Dev-Only Component Showcase
- Accessible at `/design-system` **only when `debug=True` or `testing=True`** (returns `404` in production; never added to public navigation).
