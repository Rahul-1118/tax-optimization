/**
 * Phase 4 Tax Comparison Chart renderer (gracefully skips if Chart.js is offline).
 */
(function () {
  "use strict";

  function initComparisonChart() {
    const canvas = document.getElementById("regimeComparisonChart");
    if (!canvas || typeof window.Chart === "undefined") {
      return;
    }

    const oldTax = Number(canvas.getAttribute("data-old-tax") || "0");
    const newTax = Number(canvas.getAttribute("data-new-tax") || "0");

    new window.Chart(canvas, {
      type: "bar",
      data: {
        labels: ["Old Tax Regime", "New Tax Regime (u/s 115BAC)"],
        datasets: [
          {
            label: "Estimated Tax Liability (₹)",
            data: [oldTax, newTax],
            backgroundColor: ["#1d4ed8", "#141619"],
            borderRadius: 6,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
        },
        scales: {
          y: {
            beginAtZero: true,
          },
        },
      },
    });
  }

  document.addEventListener("DOMContentLoaded", initComparisonChart);
})();
