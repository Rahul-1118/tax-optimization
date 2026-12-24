/**
 * Phase 3 Income Management JavaScript
 * - Live gross salary calculation using integer paise arithmetic (avoids float drift)
 * - Optional Chart.js income distribution chart on the overview page
 * - Accessible delete confirmation and FY/category filter auto-submit
 */
(function () {
  "use strict";

  /**
   * Format an integer paise value using the Indian numbering system (₹12,34,567.00).
   * @param {number} paise
   * @returns {string}
   */
  function formatInrFromPaise(paise) {
    const sign = paise < 0 ? "-" : "";
    const absPaise = Math.abs(Math.round(paise));
    const rupees = Math.floor(absPaise / 100);
    const cents = String(absPaise % 100).padStart(2, "0");
    const intStr = String(rupees);

    let grouped = intStr;
    if (intStr.length > 3) {
      const lastThree = intStr.slice(-3);
      let rest = intStr.slice(0, -3);
      const parts = [];
      while (rest.length > 2) {
        parts.unshift(rest.slice(-2));
        rest = rest.slice(0, -2);
      }
      if (rest) {
        parts.unshift(rest);
      }
      grouped = parts.join(",") + "," + lastThree;
    }
    return sign + "\u20B9" + grouped + "." + cents;
  }

  /**
   * Parse an input string safely into non-negative integer paise.
   * @param {HTMLInputElement} input
   * @returns {number}
   */
  function parseInputPaise(input) {
    const raw = (input.value || "").trim();
    if (!raw) {
      return 0;
    }
    const parsed = Number(raw);
    if (!Number.isFinite(parsed) || parsed < 0) {
      return 0;
    }
    return Math.round(parsed * 100);
  }

  /**
   * Initialise live gross salary summary on add/edit salary forms.
   */
  function initLiveSalarySummary() {
    const summary = document.querySelector("[data-salary-summary]");
    if (!summary) {
      return;
    }

    const componentInputs = Array.from(
      document.querySelectorAll("[data-salary-component]")
    );
    const empContribInput = document.querySelector("[data-employer-contribution]");
    const grossOut = summary.querySelector("[data-gross-salary-out]");
    const empOut = summary.querySelector("[data-emp-contrib-out]");
    const combinedOut = summary.querySelector("[data-combined-out]");

    function recalculate() {
      const grossPaise = componentInputs.reduce(
        function (acc, input) {
          return acc + parseInputPaise(input);
        },
        0
      );
      const empPaise = empContribInput ? parseInputPaise(empContribInput) : 0;
      const combinedPaise = grossPaise + empPaise;

      if (grossOut) grossOut.textContent = formatInrFromPaise(grossPaise);
      if (empOut) empOut.textContent = formatInrFromPaise(empPaise);
      if (combinedOut) combinedOut.textContent = formatInrFromPaise(combinedPaise);
    }

    componentInputs.forEach(function (input) {
      input.addEventListener("input", recalculate);
    });
    if (empContribInput) {
      empContribInput.addEventListener("input", recalculate);
    }
    recalculate();
  }

  /**
   * Render Chart.js doughnut chart on Income Overview when Chart.js is available.
   */
  function initIncomeChart() {
    const canvas = document.getElementById("incomeDistributionChart");
    if (!canvas || typeof window.Chart === "undefined") {
      return;
    }

    let labels = [];
    let values = [];
    try {
      labels = JSON.parse(canvas.getAttribute("data-chart-labels") || "[]");
      values = JSON.parse(canvas.getAttribute("data-chart-values") || "[]");
    } catch (_err) {
      return;
    }

    const total = values.reduce(function (sum, val) {
      return sum + (Number(val) || 0);
    }, 0);
    if (total <= 0) {
      return;
    }

    new window.Chart(canvas, {
      type: "doughnut",
      data: {
        labels: labels,
        datasets: [
          {
            data: values,
            backgroundColor: ["#141619", "#1d4ed8", "#d97706", "#15803d"],
            borderColor: "#ffffff",
            borderWidth: 2,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {
            position: "bottom",
            labels: {
              boxWidth: 12,
              padding: 14,
            },
          },
          tooltip: {
            callbacks: {
              label: function (ctx) {
                const paise = Math.round((Number(ctx.parsed) || 0) * 100);
                return ctx.label + ": " + formatInrFromPaise(paise);
              },
            },
          },
        },
      },
    });
  }

  /**
   * Require explicit confirmation before submitting destructive delete forms.
   */
  function initDeleteConfirmations() {
    document.addEventListener("submit", function (event) {
      const form = event.target.closest("form[data-confirm-delete]");
      if (!form) {
        return;
      }
      const message =
        form.getAttribute("data-confirm-delete") ||
        "Are you sure you want to delete this record?";
      if (!window.confirm(message)) {
        event.preventDefault();
      }
    });
  }

  /**
   * Auto-submit filter dropdowns on change.
   */
  function initAutoSubmitFilters() {
    document.querySelectorAll("select[data-auto-submit]").forEach(function (select) {
      select.addEventListener("change", function () {
        if (select.form) {
          select.form.submit();
        }
      });
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    initLiveSalarySummary();
    initIncomeChart();
    initDeleteConfirmations();
    initAutoSubmitFilters();
  });
})();
