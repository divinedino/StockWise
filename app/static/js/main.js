// Progressive enhancement hooks for later phases (charts, live search, dialogs).
document.addEventListener("DOMContentLoaded", () => {
  // Public landing page navigation and sample-dashboard tabs.
  const landingMenuButton = document.querySelector(".landing-menu-button");
  const landingNav = document.getElementById("landing-nav");
  if (landingMenuButton && landingNav) {
    const setLandingMenuOpen = (open) => {
      landingNav.classList.toggle("is-open", open);
      landingMenuButton.setAttribute("aria-expanded", String(open));
      landingMenuButton.setAttribute("aria-label", open ? "Close menu" : "Open menu");
    };
    landingMenuButton.addEventListener("click", () => {
      setLandingMenuOpen(landingMenuButton.getAttribute("aria-expanded") !== "true");
    });
    landingNav.addEventListener("click", (event) => {
      const link = event.target.closest("a");
      if (link) {
        setLandingMenuOpen(false);
        if (link.hash) {
          const target = document.getElementById(link.hash.slice(1));
          if (target) target.focus({ preventScroll: true });
        }
      }
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && landingMenuButton.getAttribute("aria-expanded") === "true") {
        setLandingMenuOpen(false);
        landingMenuButton.focus();
      }
    });
  }

  const landingTabs = Array.from(document.querySelectorAll("[data-landing-tab]"));
  if (landingTabs.length) {
    const selectLandingTab = (selectedTab, moveFocus) => {
      landingTabs.forEach((tab) => {
        const isSelected = tab === selectedTab;
        tab.setAttribute("aria-selected", String(isSelected));
        tab.tabIndex = isSelected ? 0 : -1;
        const panel = document.getElementById(tab.getAttribute("aria-controls"));
        if (panel) panel.hidden = !isSelected;
      });
      if (moveFocus) selectedTab.focus();
    };
    landingTabs.forEach((tab, index) => {
      tab.addEventListener("click", () => selectLandingTab(tab, false));
      tab.addEventListener("keydown", (event) => {
        let nextIndex;
        if (event.key === "ArrowRight") nextIndex = (index + 1) % landingTabs.length;
        else if (event.key === "ArrowLeft") nextIndex = (index - 1 + landingTabs.length) % landingTabs.length;
        else if (event.key === "Home") nextIndex = 0;
        else if (event.key === "End") nextIndex = landingTabs.length - 1;
        if (nextIndex !== undefined) {
          event.preventDefault();
          selectLandingTab(landingTabs[nextIndex], true);
        }
      });
    });
  }

  const revealItems = document.querySelectorAll("[data-reveal]");
  if (
    revealItems.length &&
    "IntersectionObserver" in window &&
    !window.matchMedia("(prefers-reduced-motion: reduce)").matches
  ) {
    const revealObserver = new IntersectionObserver((entries, observer) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target);
        }
      });
    }, { threshold: 0.12 });
    revealItems.forEach((item) => {
      item.classList.add("landing-reveal");
      revealObserver.observe(item);
    });
  }

  // Theme toggle (light / dark).
  const themeBtn = document.getElementById("theme-toggle");
  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      document.documentElement.dataset.theme = next;
      localStorage.setItem("stockwise-theme", next);
      window.dispatchEvent(new CustomEvent("stockwise:theme-change", {
        detail: { theme: next, preference: next },
      }));
    });
  }

  // Auto-hide flash messages after a few seconds.
  document.querySelectorAll(".flash").forEach((el) => {
    setTimeout(() => {
      el.style.transition = "opacity .4s ease";
      el.style.opacity = "0";
      setTimeout(() => el.remove(), 400);
    }, 4000);
  });

  // Sale entry: clone line rows, allow removing extras.
  const lines = document.getElementById("sale-lines");
  const addBtn = document.getElementById("sale-add-line");
  if (lines && addBtn) {
    const template = lines.querySelector(".sale-line");
    const refreshRemoveButtons = () => {
      lines.querySelectorAll(".sale-line").forEach((row, index) => {
        const btn = row.querySelector(".sale-remove");
        if (btn) btn.hidden = index === 0;
      });
    };

    addBtn.addEventListener("click", () => {
      const clone = template.cloneNode(true);
      clone.querySelectorAll("select, input").forEach((el) => {
        if (el.tagName === "SELECT") el.selectedIndex = 0;
        else el.value = el.type === "number" ? "0" : "";
      });
      lines.appendChild(clone);
      refreshRemoveButtons();
      const lastSelect = clone.querySelector("select");
      if (lastSelect) lastSelect.focus();
    });

    lines.addEventListener("click", (event) => {
      const btn = event.target.closest(".sale-remove");
      if (btn) {
        btn.closest(".sale-line").remove();
        refreshRemoveButtons();
      }
    });
    refreshRemoveButtons();
  }

  // Mobile sidebar drawer toggle.
  const sidebar = document.getElementById("app-sidebar");
  const backdrop = document.getElementById("sidebar-backdrop");
  const openBtn = document.getElementById("sidebar-toggle");
  if (sidebar && backdrop && openBtn) {
    const setOpen = (isOpen) => {
      sidebar.classList.toggle("open", isOpen);
      backdrop.hidden = !isOpen;
    };
    openBtn.addEventListener("click", () => setOpen(true));
    backdrop.addEventListener("click", () => setOpen(false));
  }

  // Products page: toggle between table and card grid view.
  const tableView = document.getElementById("products-table-view");
  const gridView = document.getElementById("products-grid-view");
  const viewBtns = document.querySelectorAll(".view-btn[data-view]");
  if (tableView && gridView && viewBtns.length) {
    const setView = (mode) => {
      const isGrid = mode === "grid";
      tableView.hidden = isGrid;
      gridView.hidden = !isGrid;
      viewBtns.forEach((btn) => btn.classList.toggle("active", btn.dataset.view === mode));
    };
    viewBtns.forEach((btn) => {
      btn.addEventListener("click", () => setView(btn.dataset.view));
    });
  }

  // Password visibility toggles.
  document.querySelectorAll(".password-toggle").forEach((btn) => {
    btn.addEventListener("click", () => {
      const input = btn.closest(".password-wrap")?.querySelector("input");
      if (!input) return;
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.setAttribute("aria-pressed", show ? "true" : "false");
      btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
      btn.setAttribute("title", show ? "Hide password" : "Show password");
    });
  });

  document.querySelectorAll("form[data-inline-validation]").forEach((form) => {
    const fields = Array.from(form.querySelectorAll("input[required]"));

    const validateField = (field) => {
      let message = "";
      const isEmpty = field.type === "password"
        ? field.value.length === 0
        : field.value.trim().length === 0;

      if (isEmpty) {
        message = field.dataset.requiredMessage || "This field is required.";
      } else if (field.type === "email" && field.validity.typeMismatch) {
        message = "Enter a valid email address.";
      } else if (field.minLength > 0 && field.value.length < field.minLength) {
        message = `Use at least ${field.minLength} characters.`;
      } else if (field.name === "password_confirm") {
        const password = form.querySelector('input[name="password"]');
        if (password && field.value !== password.value) {
          message = "Passwords do not match.";
        }
      }

      const error = document.getElementById(field.getAttribute("aria-describedby"));
      field.setAttribute("aria-invalid", message ? "true" : "false");
      if (error) {
        error.textContent = message;
        error.hidden = !message;
      }
      return !message;
    };

    fields.forEach((field) => {
      field.addEventListener("input", () => {
        if (field.getAttribute("aria-invalid") === "true") validateField(field);
        if (field.name === "password") {
          const confirmation = form.querySelector('input[name="password_confirm"]');
          if (confirmation?.getAttribute("aria-invalid") === "true") {
            validateField(confirmation);
          }
        }
      });
    });

    form.addEventListener("submit", (event) => {
      const invalidFields = fields.filter((field) => !validateField(field));
      if (invalidFields.length) {
        event.preventDefault();
        invalidFields[0].focus();
      }
    });
  });

  document.querySelectorAll("form[data-loading-form]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (event.defaultPrevented) return;
      const button = form.querySelector("[data-loading-button]");
      if (!button) return;
      button.disabled = true;
      button.classList.add("is-loading");
      button.setAttribute("aria-busy", "true");
      const label = button.querySelector(".button-label");
      if (label && button.dataset.loadingLabel) {
        label.textContent = button.dataset.loadingLabel;
      }
    });
  });

  // Categories page: right-side Add category drawer.
  const catDrawer = document.getElementById("category-drawer");
  const catBackdrop = document.getElementById("category-drawer-backdrop");
  const openCatBtns = [
    document.getElementById("open-category-drawer"),
    document.getElementById("empty-open-category-drawer"),
  ].filter(Boolean);
  const closeCatBtns = [
    document.getElementById("close-category-drawer"),
    document.getElementById("cancel-category-drawer"),
    catBackdrop,
  ].filter(Boolean);
  const catNameInput = document.getElementById("category-name-input");
  if (catDrawer && catBackdrop && openCatBtns.length) {
    const setDrawer = (open) => {
      if (open) {
        document.querySelectorAll(".flash").forEach((el) => el.remove());
      }
      catDrawer.hidden = !open;
      catBackdrop.hidden = !open;
      if (open && catNameInput) catNameInput.focus();
    };
    openCatBtns.forEach((btn) => btn.addEventListener("click", () => setDrawer(true)));
    closeCatBtns.forEach((btn) => btn.addEventListener("click", () => setDrawer(false)));
    const drawerForm = catDrawer.querySelector("form");
    if (drawerForm) {
      drawerForm.addEventListener("submit", () => setDrawer(false));
    }
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !catDrawer.hidden) setDrawer(false);
    });
  }
});
