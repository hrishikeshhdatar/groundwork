// Runs before the page is drawn, so a dark screen never flashes white. Without a choice, it follows the device.
(() => {
  const root = document.documentElement, device = matchMedia("(prefers-color-scheme: dark)");
  const chosen = () => { try { const v = localStorage.getItem("groundwork-theme"); return ["dark", "light"].includes(v) ? v : null; } catch { return null; } };
  let now = chosen();
  const show = () => {
    const dark = (now || (device.matches ? "dark" : "light")) === "dark";
    root.dataset.theme = dark ? "dark" : "light";
    const b = document.getElementById("theme");
    if (b) { b.textContent = dark ? "Light mode" : "Dark mode"; b.hidden = false; }
  };
  show();
  device.addEventListener("change", show);
  addEventListener("storage", (e) => { if (e.key === "groundwork-theme") { now = chosen(); show(); } });
  document.addEventListener("DOMContentLoaded", () => {
    show();
    document.getElementById("theme").onclick = () => {
      now = root.dataset.theme === "dark" ? "light" : "dark";
      try { localStorage.setItem("groundwork-theme", now); } catch { /* Blocked. Then it holds until the page closes. */ }
      show();
    };
  });
})();
