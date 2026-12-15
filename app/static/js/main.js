// Progressive enhancement hooks for later phases (charts, live search, dialogs).
document.addEventListener("DOMContentLoaded", () => {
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
});
