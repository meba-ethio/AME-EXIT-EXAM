(() => {
  const KEY = "exitExamTheme";
  const apply = (mode) => {
    document.documentElement.setAttribute("data-theme", mode);
    const button = document.getElementById("theme-toggle");
    if (button) {
      button.textContent = mode === "dark" ? "☀ Light mode" : "☾ Dark mode";
      button.setAttribute("aria-label", mode === "dark" ? "Switch to light mode" : "Switch to dark mode");
    }
  };
  const saved = localStorage.getItem(KEY);
  const preferred = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  apply(saved || preferred);
  const addButton = () => {
    if (document.getElementById("theme-toggle")) return;
    const button = document.createElement("button");
    button.type = "button";
    button.id = "theme-toggle";
    button.className = "theme-toggle";
    button.addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      localStorage.setItem(KEY, next);
      apply(next);
    });
    document.body.appendChild(button);
    apply(document.documentElement.getAttribute("data-theme") || "light");
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", addButton);
  else addButton();
})();