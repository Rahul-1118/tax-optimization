/**
 * Phase 7 Interactive Tax Analytics Charts (loads real backend API data only).
 */
(function () {
  "use strict";

  const root = document.getElementById("analytics-charts-root");
  if (!root || typeof window.Chart === "undefined") {
    return;
  }

  const fy = root.getAttribute("data-fy") || "2025-26";
  const reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const animOpt = reducedMotion ? false : { duration: 300 };

  function fmtInr(num) {
    return "\u20B9" + Number(num || 0).toLocaleString("en-IN", { maximumFractionDigits: 0 });
  }

  async function loadCharts() {
    let data;
    try {
      const resp = await fetch("/reports/api/analytics?fy=" + encodeURIComponent(fy));
      if (!resp.ok) return;
      data = await resp.json();
    } catch (_err) {
      return;
    }

    const palette = ["#141619", "#1d4ed8", "#d97706", "#15803d", "#64748b"];

    // 1. Income Distribution Doughnut
    const incDoughnut = document.getElementById("chartIncomeDoughnut");
    if (incDoughnut && data.income_analytics && data.income_analytics.has_data) {
      const active = data.income_analytics.series.filter((s) => s.value > 0);
      new window.Chart(incDoughnut, {
        type: "doughnut",
        data: {
          labels: active.map((s) => s.label),
          datasets: [{ data: active.map((s) => s.value), backgroundColor: palette, borderColor: "#fff", borderWidth: 2 }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          animation: animOpt,
          plugins: {
            legend: { position: "bottom" },
            tooltip: { callbacks: { label: (ctx) => ctx.label + ": " + fmtInr(ctx.parsed) } },
          },
        },
      });
    }

    // 2. Old vs New Regime Tax Liability Comparison
    const regCanvas = document.getElementById("chartRegimeComparison");
    if (regCanvas && data.tax_comparison) {
      new window.Chart(regCanvas, {
        type: "bar",
        data: {
          labels: ["Old Tax Regime", "New Tax Regime (u/s 115BAC)"],
          datasets: [
            {
              label: "Estimated Tax Liability",
              data: [data.tax_comparison.old.final_tax_val, data.tax_comparison.new.final_tax_val],
              backgroundColor: ["#1d4ed8", "#141619"],
              borderRadius: 6,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          animation: animOpt,
          plugins: {
            legend: { display: false },
            tooltip: { callbacks: { label: (ctx) => fmtInr(ctx.parsed.y) } },
          },
          scales: { y: { beginAtZero: true } },
        },
      });
    }

    // 3. Income Category Bar Chart
    const incBar = document.getElementById("chartIncomeBar");
    if (incBar && data.income_analytics && data.income_analytics.has_data) {
      new window.Chart(incBar, {
        type: "bar",
        data: {
          labels: data.income_analytics.series.map((s) => s.label),
          datasets: [
            {
              label: "Amount (INR)",
              data: data.income_analytics.series.map((s) => s.value),
              backgroundColor: "#141619",
              borderRadius: 5,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          animation: animOpt,
          plugins: {
            legend: { display: false },
            tooltip: { callbacks: { label: (ctx) => fmtInr(ctx.parsed.y) } },
          },
          scales: { y: { beginAtZero: true } },
        },
      });
    }

    // 4. Deductions: Claimed vs Eligible (Old Regime)
    const dedCanvas = document.getElementById("chartDeductionsBar");
    if (dedCanvas && data.deduction_analytics && data.deduction_analytics.has_data) {
      const items = data.deduction_analytics.series.filter((s) => s.claimed_val > 0 || s.eligible_old_val > 0);
      new window.Chart(dedCanvas, {
        type: "bar",
        data: {
          labels: items.map((s) => s.section),
          datasets: [
            { label: "Claimed", data: items.map((s) => s.claimed_val), backgroundColor: "#7d9aa2", borderRadius: 4 },
            { label: "Eligible (Old)", data: items.map((s) => s.eligible_old_val), backgroundColor: "#1d4ed8", borderRadius: 4 },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          animation: animOpt,
          plugins: {
            legend: { position: "bottom" },
            tooltip: { callbacks: { label: (ctx) => ctx.dataset.label + ": " + fmtInr(ctx.parsed.y) } },
          },
          scales: { y: { beginAtZero: true } },
        },
      });
    }

    // 5. Historical Income Trend Line Chart
    const trendCanvas = document.getElementById("chartIncomeTrend");
    if (trendCanvas && data.income_analytics && data.income_analytics.has_trend) {
      new window.Chart(trendCanvas, {
        type: "line",
        data: {
          labels: data.income_analytics.trend.map((p) => p.label),
          datasets: [
            {
              label: "Recorded Gross Income",
              data: data.income_analytics.trend.map((p) => p.value),
              borderColor: "#141619",
              backgroundColor: "rgba(16, 45, 53, 0.12)",
              tension: 0.25,
              fill: true,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          animation: animOpt,
          plugins: {
            tooltip: { callbacks: { label: (ctx) => fmtInr(ctx.parsed.y) } },
          },
          scales: { y: { beginAtZero: true } },
        },
      });
    }
  }

  document.addEventListener("DOMContentLoaded", loadCharts);
})();
