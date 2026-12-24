/**
 * Phase 9 Interactive What-If Tax Simulator (calls Phase 4 backend API; never saves).
 */
(function () {
  "use strict";

  const form = document.getElementById("simulator-form");
  if (!form) return;

  const fy = form.getAttribute("data-fy") || "2025-26";
  const oldOut = document.getElementById("sim-old-tax");
  const newOut = document.getElementById("sim-new-tax");
  const resultBox = document.getElementById("sim-result-box");
  const summaryText = document.getElementById("sim-summary-text");
  const saveBtn = document.getElementById("sim-save-btn");
  const pinnedBody = document.getElementById("sim-pinned-body");
  let lastResult = null;
  let scenarioCount = 0;

  function csrf() {
    return window.AppFoundation && window.AppFoundation.getCsrfToken
      ? window.AppFoundation.getCsrfToken()
      : "";
  }

  function fmtInr(val) {
    return "\u20B9" + Number(val || 0).toLocaleString("en-IN", { maximumFractionDigits: 0 });
  }

  async function runSimulation(event) {
    if (event) event.preventDefault();
    const payload = { financial_year: fy };
    new FormData(form).forEach((v, k) => {
      payload[k] = String(v || "0");
    });

    try {
      const resp = await fetch("/tax/api/simulate", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
        body: JSON.stringify(payload),
      });
      if (!resp.ok) return;
      const data = await resp.json();
      lastResult = data;
      if (oldOut) oldOut.textContent = fmtInr(data.old_tax_liability);
      if (newOut) newOut.textContent = fmtInr(data.new_tax_liability);
      if (summaryText && resultBox) {
        summaryText.textContent =
          "Temporary scenario (not saved): Lower in " +
          String(data.lower_tax_regime).toUpperCase() +
          " Regime (difference: " +
          fmtInr(data.tax_difference) +
          "). " +
          data.explanation;
        resultBox.hidden = false;
      }
    } catch (_err) {
      if (summaryText && resultBox) {
        summaryText.textContent = "Unable to run simulation right now.";
        resultBox.hidden = false;
      }
    }
  }

  form.addEventListener("submit", runSimulation);

  if (saveBtn) {
    saveBtn.addEventListener("click", async function () {
      if (!lastResult) {
        await runSimulation();
      }
      if (!lastResult || !pinnedBody) return;
      scenarioCount += 1;
      const name = "Scenario " + scenarioCount;
      const emptyRow = document.getElementById("sim-pinned-empty");
      if (emptyRow) emptyRow.remove();

      const tr = document.createElement("tr");
      const tdName = document.createElement("td");
      tdName.textContent = name;
      const tdOld = document.createElement("td");
      tdOld.className = "num-col";
      tdOld.textContent = fmtInr(lastResult.old_tax_liability);
      const tdNew = document.createElement("td");
      tdNew.className = "num-col";
      tdNew.textContent = fmtInr(lastResult.new_tax_liability);
      const tdLow = document.createElement("td");
      tdLow.textContent = String(lastResult.lower_tax_regime).toUpperCase();
      const tdAct = document.createElement("td");
      const del = document.createElement("button");
      del.type = "button";
      del.className = "btn btn-danger-ghost";
      del.textContent = "Remove";
      del.addEventListener("click", function () { tr.remove(); });
      tdAct.appendChild(del);

      tr.append(tdName, tdOld, tdNew, tdLow, tdAct);
      pinnedBody.appendChild(tr);
    });
  }
})();
