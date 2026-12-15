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
});
