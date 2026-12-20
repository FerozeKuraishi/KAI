// Local line icons. Dynamic labels and help messages are assigned as text.
const iconPaths = {
  panes: "M3 4h18v16H3zM10 4v16",
  tests: "M9 5h12M9 12h12M9 19h12M2 5l1.5 1.5L6 3M2 12l1.5 1.5L6 10M2 19l1.5 1.5L6 17",
  box: "M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5m-9 5v10M7.5 4.5l9 5",
  chart: "M3 3v18h18M8 16v-5m5 5V5m5 11V9",
  arch: "M3 5h6v5H3zm12 0h6v5h-6zM9 14h6v5H9zM9 7.5h6M12 10v4",
  refresh: "M20 5v5h-5M4 19v-5h5M5 9a8 8 0 0115 1M4 14a8 8 0 0015 1",
  menu: "M3 5h18M3 12h18M3 19h18",
  right: "M9 6l6 6-6 6", down: "M6 9l6 6 6-6", close: "M6 6l12 12M18 6L6 18",
  book: "M12 6C9 4 6 4 2 4v15c4 0 7 0 10 2 3-2 6-2 10-2V4c-4 0-7 0-10 2v15",
  moon: "M21 14A9 9 0 1110 3a9 9 0 0011 11Z",
  sun: "M17 12a5 5 0 11-10 0 5 5 0 0110 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5",
  swap: "M3 8h17l-4-4M21 16H4l4 4", bookmark: "M5 3h14v18l-7-5-7 5z",
  play: "M6 4l13 8-13 8z", code: "M7 6l-5 6 5 6M17 6l5 6-5 6M14 3l-4 18",
  terminal: "M4 5l7 7-7 7M12 19h9",
  openjml: "M3 10h14v5a6 6 0 01-6 6H9a6 6 0 01-6-6zm14 1h2a3 3 0 010 6h-2M6 6V3m4 3V2m4 4V3",
  sql: "M3 6a9 3.5 0 1018 0 9 3.5 0 10-18 0v12a9 3.5 0 0018 0V6M3 12a9 3.5 0 0018 0",
  orm_capture: "M9 3h6v6H9zM2 16h6v6H2zm14 0h6v6h-6zM12 9v4M5 16v-3h14v3",
  configuration: "M3 6h4m4 0h10M3 12h11m4 0h3M3 18h6m4 0h8M7 4h4v4H7zm7 6h4v4h-4zm-5 6h4v4H9z",
  terraform: "M2 3l6 3v7l-6-3zM10 7l6 3v6l-6-3zM18 10l4-2v6l-4 2zM10 15l6 3v5l-6-3z",
  rego: "M12 2l8 3v6q0 7-8 11-8-4-8-11V5zM8.5 12l2.5 2.5L16 9",
  z3_constraints: "M18 6V4H6l7 8-7 8h12v-2",
  clock: "M22 12a10 10 0 11-20 0 10 10 0 0120 0M12 6v6l4 2",
  check: "M4 12l5 5L20 6", warning: "M12 3L2 21h20zM12 9v5m0 3v.2",
  info: "M21 12a9 9 0 11-18 0 9 9 0 0118 0M12 11v5m0-9v.2",
};

function icon(name) {
  return `<svg class="icon" aria-hidden="true" viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-width="1.75" stroke-linejoin="round" stroke-linecap="round"><path d="${iconPaths[name]}"/></svg>`;
}

document.querySelectorAll("[data-icon]").forEach(el => {
  el.outerHTML = icon(el.dataset.icon);
});

// One floating tooltip for both static controls and newly rendered reports.
(() => {
  const tip = document.getElementById("tooltip");
  let target, pinned, timer;

  function position() {
    if (!target) return;
    if (!target.isConnected || !target.getClientRects().length) return hide();
    const r = target.getBoundingClientRect();
    const x = r.left + (r.width - tip.offsetWidth) / 2;
    const y = r.bottom + tip.offsetHeight + 12 < innerHeight ? r.bottom + 6 : r.top - tip.offsetHeight - 6;
    tip.style.left = Math.max(8, Math.min(x, document.documentElement.clientWidth - tip.offsetWidth - 8)) + "px";
    tip.style.top = Math.max(8, y) + "px";
  }

  function hide() {
    clearTimeout(timer);
    target?.removeAttribute("aria-describedby");
    target = null;
    pinned = false;
    tip.hidden = true;
  }

  function show(el) {
    clearTimeout(timer);
    if (target === el) return;
    hide();
    target = el;
    tip.textContent = el.dataset.help;
    el.setAttribute("aria-describedby", tip.id);
    tip.hidden = false;
    position();
  }

  function leave() {
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (!pinned && !tip.matches(":hover") && target !== document.activeElement) hide();
    }, 160);
  }

  document.addEventListener("pointerover", e => {
    const el = e.target.closest("[data-help]");
    if (el && e.pointerType === "mouse" && !pinned) show(el);
  });
  document.addEventListener("pointerout", e => {
    if (target?.contains(e.target) && !target.contains(e.relatedTarget)) leave();
  });
  tip.addEventListener("pointerenter", () => clearTimeout(timer));
  tip.addEventListener("pointerleave", leave);
  document.addEventListener("focusin", e => {
    if (e.target.matches("[data-help]")) show(e.target);
    else hide();
  });
  document.addEventListener("focusout", e => { if (e.target === target) hide(); });
  document.addEventListener("click", e => {
    const el = e.target.closest("[data-help]");
    if (el && !(pinned && target === el)) {
      show(el);
      pinned = true;
    } else if (!tip.contains(e.target)) hide();
  });
  document.addEventListener("keydown", e => { if (e.key === "Escape") hide(); });
  window.addEventListener("resize", position);
  window.addEventListener("scroll", position, true);
})();
