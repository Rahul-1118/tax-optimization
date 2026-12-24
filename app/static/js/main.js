/**
 * Frontend JavaScript Entry Point (Phase 1 + Phase 2 Auth Enhancements)
 * Keeps global helpers minimal, accessible, and dependency-free.
 */
(function () {
  "use strict";

  /**
   * Read the CSRF token rendered in the base template meta tag.
   * @returns {string}
   */
  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
  }

  /**
   * Initialise responsive navigation menu toggle.
   */
  function initNavigationToggle() {
    const toggle = document.querySelector("[data-nav-toggle]");
    const menu = document.querySelector("[data-nav-menu]");
    if (!toggle || !menu) {
      return;
    }

    toggle.addEventListener("click", function () {
      const isExpanded = toggle.getAttribute("aria-expanded") === "true";
      toggle.setAttribute("aria-expanded", String(!isExpanded));
      menu.classList.toggle("is-open", !isExpanded);
    });
  }

  /**
   * Initialise accessible dismiss controls for flashed alert banners.
   */
  function initAlertDismiss() {
    document.addEventListener("click", function (event) {
      const closeBtn = event.target.closest("[data-alert-close]");
      if (!closeBtn) {
        return;
      }
      const alertBox = closeBtn.closest("[data-alert]");
      if (alertBox) {
        alertBox.classList.add("is-dismissing");
        window.setTimeout(function () {
          alertBox.remove();
        }, 200);
      }
    });
  }

  /**
   * Initialise password visibility toggles for auth and security forms.
   */
  function initPasswordToggles() {
    document.addEventListener("click", function (event) {
      const button = event.target.closest("[data-password-toggle]");
      if (!button) {
        return;
      }
      const wrapper = button.closest(".password-field");
      if (!wrapper) {
        return;
      }
      const input = wrapper.querySelector("input");
      if (!input) {
        return;
      }

      const showPlain = input.type === "password";
      input.type = showPlain ? "text" : "password";
      button.textContent = showPlain ? "Hide" : "Show";
      button.setAttribute("aria-pressed", String(showPlain));
      button.setAttribute("aria-label", showPlain ? "Hide password" : "Show password");
    });
  }

  /**
   * Provide lightweight client-side password strength feedback.
   * Server-side validation remains authoritative.
   */
  function initPasswordStrengthMeters() {
    const inputs = document.querySelectorAll("[data-password-strength]");
    inputs.forEach(function (input) {
      const targetId = input.getAttribute("data-password-strength");
      const meter = targetId ? document.getElementById(targetId) : null;
      if (!meter) {
        return;
      }
      const label = meter.querySelector("[data-strength-label]");
      const bar = meter.querySelector("[data-strength-bar]");
      if (!label || !bar) {
        return;
      }

      input.addEventListener("input", function () {
        const value = input.value || "";
        if (!value) {
          meter.hidden = true;
          return;
        }

        let score = 0;
        if (value.length >= 8) score += 1;
        if (/[A-Z]/.test(value)) score += 1;
        if (/[a-z]/.test(value)) score += 1;
        if (/\d/.test(value)) score += 1;
        if (/[^A-Za-z0-9\s]/.test(value)) score += 1;

        meter.hidden = false;
        if (score <= 2) {
          label.textContent = "Password strength: Weak";
          bar.setAttribute("data-level", "weak");
          bar.style.width = "33%";
        } else if (score <= 4) {
          label.textContent = "Password strength: Almost there";
          bar.setAttribute("data-level", "fair");
          bar.style.width = "66%";
        } else {
          label.textContent = "Password strength: Strong";
          bar.setAttribute("data-level", "strong");
          bar.style.width = "100%";
        }
      });
    });
  }

  /**
   * Prevent double submissions and show clear loading feedback on form submit.
   */
  function initLoadingForms() {
    document.querySelectorAll("form[data-loading-form]").forEach(function (form) {
      form.addEventListener("submit", function () {
        const submitBtn = form.querySelector('button[type="submit"], input[type="submit"]');
        if (!submitBtn || submitBtn.disabled) {
          return;
        }
        const loadingText = submitBtn.getAttribute("data-loading-text");
        submitBtn.disabled = true;
        submitBtn.setAttribute("aria-disabled", "true");
        if (loadingText) {
          if (submitBtn.tagName === "INPUT") {
            submitBtn.value = loadingText;
          } else {
            submitBtn.textContent = loadingText;
          }
        }
      });
    });
  }

  /**
   * Initialise light/dark theme toggle persisted in localStorage.
   */
  function initThemeToggle() {
    const html = document.documentElement;
    try {
      const saved = window.localStorage.getItem("tax-planner-theme");
      if (saved === "dark" || saved === "light") {
        html.setAttribute("data-theme", saved);
      }
    } catch (_err) {
      // Ignore storage errors in restricted contexts
    }

    const buttons = document.querySelectorAll("[data-theme-toggle]");
    if (!buttons.length) {
      return;
    }

    function syncButtonLabels(theme) {
      buttons.forEach(function (btn) {
        btn.setAttribute("aria-pressed", String(theme === "dark"));
        if (!btn.classList.contains("btn-icon")) {
          btn.textContent =
            theme === "dark" ? "Switch to Light Theme" : "Switch to Dark Theme";
        }
      });
    }

    syncButtonLabels(html.getAttribute("data-theme") === "dark" ? "dark" : "light");

    buttons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        const current = html.getAttribute("data-theme") === "dark" ? "dark" : "light";
        const next = current === "dark" ? "light" : "dark";
        html.setAttribute("data-theme", next);
        try {
          window.localStorage.setItem("tax-planner-theme", next);
        } catch (_err) {
          // Ignore storage errors
        }
        syncButtonLabels(next);
        if (btn.classList.contains("btn-icon")) {
          btn.classList.remove("is-spinning");
          void btn.offsetWidth;
          btn.classList.add("is-spinning");
          window.setTimeout(function () {
            btn.classList.remove("is-spinning");
          }, 380);
        }
      });
    });
  }

  /**
   * Accessible mobile/tablet sidebar drawer with backdrop, scroll lock,
   * Escape handling, close-on-navigation, and focus restoration.
   */
  function initSidebarToggle() {
    const toggle = document.querySelector("[data-sidebar-toggle]");
    const sidebar = document.getElementById("app-sidebar");
    const backdrop = document.querySelector("[data-sidebar-backdrop]");
    const closeBtn = document.querySelector("[data-sidebar-close]");
    if (!toggle || !sidebar) {
      return;
    }

    function openDrawer() {
      sidebar.classList.add("is-open");
      if (backdrop) backdrop.hidden = false;
      document.body.classList.add("has-drawer-open");
      toggle.setAttribute("aria-expanded", "true");
      if (closeBtn) closeBtn.focus();
    }

    function closeDrawer(restoreFocus) {
      if (!sidebar.classList.contains("is-open")) return;
      sidebar.classList.remove("is-open");
      if (backdrop) backdrop.hidden = true;
      document.body.classList.remove("has-drawer-open");
      toggle.setAttribute("aria-expanded", "false");
      if (restoreFocus) toggle.focus();
    }

    toggle.addEventListener("click", function () {
      if (sidebar.classList.contains("is-open")) {
        closeDrawer(true);
      } else {
        openDrawer();
      }
    });

    if (closeBtn) {
      closeBtn.addEventListener("click", function () {
        closeDrawer(true);
      });
    }

    if (backdrop) {
      backdrop.addEventListener("click", function () {
        closeDrawer(true);
      });
    }

    sidebar.addEventListener("click", function (event) {
      if (event.target.closest("a") && window.innerWidth <= 1023) {
        closeDrawer(false);
      }
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && sidebar.classList.contains("is-open")) {
        closeDrawer(true);
      }
    });
  }

  /**
   * Make horizontally scrollable data table wrappers keyboard accessible.
   */
  function initAccessibleTables() {
    document.querySelectorAll(".table-responsive").forEach(function (wrapper, idx) {
      if (!wrapper.hasAttribute("tabindex")) {
        wrapper.setAttribute("tabindex", "0");
      }
      if (!wrapper.hasAttribute("role")) {
        wrapper.setAttribute("role", "region");
      }
      if (!wrapper.hasAttribute("aria-label")) {
        wrapper.setAttribute("aria-label", "Scrollable financial data table " + (idx + 1));
      }
    });
  }

  /**
   * Subtle scroll progress hairline along top edge of viewport.
   */
  function initScrollProgress() {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return;
    }
    const bar = document.createElement("div");
    bar.className = "scroll-progress-bar";
    bar.setAttribute("aria-hidden", "true");
    document.body.prepend(bar);

    let ticking = false;
    function update() {
      const scrollTop = window.scrollY || document.documentElement.scrollTop || 0;
      const docHeight = document.documentElement.scrollHeight - window.innerHeight;
      const pct = docHeight > 0 ? Math.min(100, (scrollTop / docHeight) * 100) : 0;
      bar.style.width = pct.toFixed(2) + "%";
      ticking = false;
    }

    window.addEventListener("scroll", function () {
      if (!ticking) {
        ticking = true;
        window.requestAnimationFrame(update);
      }
    }, { passive: true });
    update();
  }

  /**
   * Progressive scroll-reveal animations using IntersectionObserver.
   * Elements are only hidden when JS is active and reduced-motion is off.
   */
  function initScrollReveals() {
    if (
      window.matchMedia("(prefers-reduced-motion: reduce)").matches ||
      !("IntersectionObserver" in window)
    ) {
      return;
    }

    const targets = document.querySelectorAll(
      ".feature-index-row, .slab-cell, .editorial-cta-band, .panel-card, .timeline-item, .kpi-card, .metrics-strip .metric-cell"
    );
    if (!targets.length) {
      return;
    }

    document.documentElement.classList.add("js-animations");

    targets.forEach(function (el) {
      el.classList.add("al-reveal");
      const parent = el.parentElement;
      if (parent) {
        const siblings = Array.prototype.slice.call(parent.children).filter(function (c) {
          return c.matches(
            ".feature-index-row, .slab-cell, .panel-card, .timeline-item, .kpi-card, .metric-cell"
          );
        });
        const idx = siblings.indexOf(el);
        if (idx >= 0) {
          el.style.setProperty("--reveal-delay", Math.min(idx * 55, 330) + "ms");
        }
      }
    });

    const observer = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-revealed");
            observer.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.08, rootMargin: "0px 0px -30px 0px" }
    );

    targets.forEach(function (el) {
      observer.observe(el);
    });
  }

  /**
   * Smooth count-up animation for prominent INR & percentage figures.
   */
  function initNumberCounters() {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return;
    }

    const els = document.querySelectorAll(
      ".dossier-amount, .briefing-metric-value, .briefing-ring-inner strong"
    );
    const formatter = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });

    els.forEach(function (el) {
      const rawText = (el.textContent || "").trim();
      const match = rawText.match(/^([^\d\-]*)(-?[\d,]+(?:\.\d+)?)(.*)$/);
      if (!match) {
        return;
      }
      const prefix = match[1];
      const numeric = parseFloat(match[2].replace(/,/g, ""));
      const suffix = match[3];
      if (!Number.isFinite(numeric) || numeric === 0) {
        return;
      }

      const duration = 850;
      const startTime = performance.now();

      function step(now) {
        const progress = Math.min(1, (now - startTime) / duration);
        // easeOutExpo
        const eased = progress === 1 ? 1 : 1 - Math.pow(2, -10 * progress);
        const current = Math.round(numeric * eased);
        el.textContent = prefix + formatter.format(current) + suffix;
        if (progress < 1) {
          window.requestAnimationFrame(step);
        } else {
          el.textContent = rawText;
        }
      }

      window.requestAnimationFrame(step);
    });
  }

  /**
   * Close open desktop <details class="ribbon-group"> dropdowns on outside click / Escape.
   */
  function initRibbonDropdowns() {
    const groups = document.querySelectorAll("details.ribbon-group");
    if (!groups.length) {
      return;
    }
    document.addEventListener("click", function (event) {
      groups.forEach(function (g) {
        if (g.open && !g.contains(event.target)) {
          g.open = false;
        }
      });
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        groups.forEach(function (g) {
          g.open = false;
        });
      }
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    initThemeToggle();
    initSidebarToggle();
    initRibbonDropdowns();
    initAccessibleTables();
    initNavigationToggle();
    initAlertDismiss();
    initPasswordToggles();
    initPasswordStrengthMeters();
    initLoadingForms();
    initScrollProgress();
    initScrollReveals();
    initNumberCounters();
  });

  window.AppFoundation = Object.freeze({
    getCsrfToken: getCsrfToken,
  });
})();
