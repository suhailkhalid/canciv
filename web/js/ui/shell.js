// Atlas shell (UX_SPEC §4 J1, §5, §7): at most five top-level actions — Explore · Councils · Play · Codex · ⋯ —
// with Share, Almanac, keyboard help and power-user switches in the overflow. Landing is the map plus one prompt;
// everything else is revealed by ui/reveal.js as it is earned. Wires trust markers (ui/trust.js) and the Codex
// journal (ui/codex.js) to what the player opens.
import { icon } from "./icon.js";
import * as reveal from "./reveal.js";
import { initTrust, onTrustSeen, trustMark, trustNum, lensTrust, LEVELS } from "./trust.js";
import { initCodex } from "./codex.js";

const BOOK = `<svg class="icon" width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path fill="currentColor" d="M4 4.5C4 3.7 4.7 3 5.5 3H11v16H5.5c-.6 0-1.1.2-1.5.5zM20 4.5c0-.8-.7-1.5-1.5-1.5H13v16h5.5c.6 0 1.1.2 1.5.5zM4 20.5c0-.6.4-1 1-1h6v1.5H5c-.6 0-1-.2-1-.5zm16 0c0-.6-.4-1-1-1h-6v1.5h6c.6 0 1-.2 1-.5z"/></svg>`;
const COMPASS = `<svg class="icon" width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="2"/><path fill="currentColor" d="m15.5 8.5-2 5-5 2 2-5z"/></svg>`;
const DOTS = `<svg class="icon" width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><circle cx="5" cy="12" r="2" fill="currentColor"/><circle cx="12" cy="12" r="2" fill="currentColor"/><circle cx="19" cy="12" r="2" fill="currentColor"/></svg>`;
const NAV = ["btn-explore", "btn-advisors", "btn-play", "btn-codex", "btn-more"];

export function initShell(app, { dock, sources, pedia, help }) {
  reveal.init();
  const host = document.querySelector("#topbar .tb-buttons");
  const menu = document.getElementById("more-menu");
  const codex = initCodex();
  app.codex = codex;
  app.reveal = reveal;
  app.trust = { mark: trustMark, num: trustNum, lens: lensTrust, LEVELS }; // shared formatter for advisors and Play
  initTrust({ sources, onCodex: (id) => codex.open(id) });

  // ---- nav buttons ---------------------------------------------------------------------------------------------
  const mk = (id, html, title, onClick) => {
    const b = document.createElement("button");
    b.id = id; b.type = "button"; b.className = "btn nav-btn"; b.title = title;
    b.setAttribute("aria-label", title);
    b.innerHTML = html;
    b.addEventListener("click", onClick);
    host.appendChild(b);
    return b;
  };
  let pickerWasOpen = false;
  const explore = mk("btn-explore", `${COMPASS}<span class="lbl">Explore</span>`, "Explore: colour the map by one measure, or open the data table", () => {
    reveal.track("explore");
    if (pickerWasOpen) return;
    requestAnimationFrame(() => dock.openPicker());
  });
  explore.setAttribute("aria-haspopup", "dialog");
  explore.addEventListener("pointerdown", () => (pickerWasOpen = dock.pickerOpen), true);
  explore.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") pickerWasOpen = dock.pickerOpen; });
  const codexBtn = mk("btn-codex", `${BOOK}<span class="lbl">Codex</span>`, "Codex: plain-English terms, and the ones you have met", () => codex.toggle());
  const more = mk("btn-more", `${DOTS}<span class="sr-only">More</span>`, "More: share, sources, help", () => toggleMenu());
  more.classList.add("btn-icon");
  more.setAttribute("aria-haspopup", "menu");
  more.setAttribute("aria-expanded", "false");
  more.setAttribute("aria-controls", "more-menu");

  // ---- overflow menu -------------------------------------------------------------------------------------------
  const extra = menu.querySelector(".mm-ext");
  const showAll = menu.querySelector("[data-act=all]");
  const syncMenu = () => {
    const on = reveal.state().all;
    showAll.setAttribute("aria-checked", String(on));
    showAll.querySelector(".mm-state").textContent = on ? "On" : "Off";
  };
  function toggleMenu(force) {
    const open = force ?? menu.hidden;
    if (open) {
      syncMenu();
      menu.hidden = false;
      const r = more.getBoundingClientRect();
      menu.style.top = r.bottom + 6 + "px";
      menu.style.right = Math.max(8, innerWidth - r.right) + "px";
      menu.querySelector("button")?.focus();
    } else menu.hidden = true;
    more.setAttribute("aria-expanded", String(open));
  }
  document.addEventListener("pointerdown", (e) => {
    if (!menu.hidden && !menu.contains(e.target) && !more.contains(e.target)) toggleMenu(false);
  });
  menu.addEventListener("keydown", (e) => {
    const items = [...menu.querySelectorAll("button:not([hidden])")];
    const i = items.indexOf(document.activeElement);
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (step) { e.preventDefault(); items[(i + step + items.length) % items.length]?.focus(); }
    if (e.key === "Escape") { e.stopPropagation(); toggleMenu(false); more.focus(); }
  });
  menu.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    const act = b.dataset.act;
    if (act === "all") { reveal.showAll(!reveal.state().all); syncMenu(); dock.rerender(); return; }
    if (act === "reset") {
      reveal.reset();
      toggleMenu(false);
      app.ui.toast?.("Progress reset: canciv will reveal things again as you explore.");
      dock.rerender();
      return;
    }
    // Share keeps its own popover, anchored where the menu was.
    if (b.id === "btn-share") { setTimeout(() => toggleMenu(false), 0); return; }
    toggleMenu(false);
  });

  // Keep the five doors in order; any other extension button (e.g. Migration) goes into the overflow.
  let arranging = false;
  function arrange() {
    if (arranging) return;
    arranging = true;
    for (const b of [...host.children]) if (!NAV.includes(b.id)) { b.classList.add("mm-item"); extra.appendChild(b); }
    const want = NAV.map((id) => document.getElementById(id)).filter((b) => b && b.parentNode === host);
    if (want.some((b, k) => host.children[k] !== b)) want.forEach((b) => host.appendChild(b));
    const play = document.getElementById("btn-play");
    if (play && !play.dataset.shell) {
      play.dataset.shell = "1";
      play.title = "Play: try a real policy (a simulator, not a prediction)";
      play.setAttribute("aria-label", play.title);
      play.classList.add("nav-btn");
    }
    document.getElementById("btn-advisors")?.classList.add("nav-btn");
    extra.hidden = !extra.children.length;
    reveal.paintDots();
    arranging = false;
  }
  new MutationObserver(arrange).observe(host, { childList: true });
  app.on("extensions", arrange);
  arrange();

  // ---- landing prompt ------------------------------------------------------------------------------------------
  const prompt = document.getElementById("touch-prompt");
  const quietHash = !location.hash || location.hash === "#";
  const fadePrompt = () => { if (prompt && !prompt.hidden) { prompt.classList.remove("in"); setTimeout(() => (prompt.hidden = true), 600); } };
  app.on("lens", fadePrompt);
  app.on("mode", fadePrompt);
  if (prompt && reveal.firstVisit() && quietHash) {
    prompt.hidden = false;
    requestAnimationFrame(() => prompt.classList.add("in"));
    for (const ev of ["pointerdown", "wheel", "keydown"]) addEventListener(ev, fadePrompt, { once: true, passive: true, capture: true });
    setTimeout(fadePrompt, 10000);
  }

  // ---- events → progress, hints and the Codex journal ----------------------------------------------------------
  const panel = document.getElementById("city-panel");
  const later = (fn, ms = 250) => setTimeout(fn, ms);
  app.on("select", (sel) => {
    if (!sel) return;
    fadePrompt();
    const city = sel.city;
    const kind = sel.kind === "state" ? "state" : String(city?.id || "").length === 7 ? "muni" : "city";
    const id = sel.kind === "state" ? sel.index : city?.id;
    const name = sel.kind === "state" ? sel.state?.name || sel.info?.name : city?.name;
    const first = reveal.state().ev.places === 0;
    reveal.track("place", { kind, id });
    later(() => {
      codex.scan(panel, name ? `the ${name} panel` : "a place panel");
      codex.annotate(panel);
      if (first) reveal.hint("first-place", "#city-panel", "Banners show size. Colours show the land. The small marks show where each number comes from.");
      else if (kind === "state") reveal.hint("first-province", "#city-panel", "Provinces set the rules for housing and zoning; Ottawa sets immigration levels; cities apply the zoning locally.");
    }, 400);
  });
  app.on("lens", (lens) => {
    if (!lens) return;
    reveal.track("lens", { id: lens.id });
    codex.learn("lens", `the ${lens.name} lens`);
    later(() => {
      codex.scan(document.getElementById("legend"), `the ${lens.name} lens`);
      reveal.hint("first-lens", "#legend", "Darker = more. Grey = no data. Hover the scale to pick out a range.");
    }, 300);
  });
  app.on("mode", ({ name }) => {
    if (name === "advisor") { reveal.track("councils"); reveal.used("councils"); later(() => codex.scan(document.querySelector(".adv-root"), "a council"), 2500); watchAdvisors(); }
    if (name === "play") { reveal.track("play"); reveal.used("playNudge"); }
  });
  // Advisor views render asynchronously; annotate jargon (CMA, CSD, LIM-AT, …) with Codex links as they settle.
  let advObs = null;
  function watchAdvisors() {
    const root = document.querySelector(".adv-main");
    if (!root || advObs) return;
    let t = 0;
    advObs = new MutationObserver(() => { clearTimeout(t); t = setTimeout(() => { advObs.disconnect(); codex.annotate(root); advObs.observe(root, { childList: true, subtree: true }); }, 300); });
    advObs.observe(root, { childList: true, subtree: true });
    codex.annotate(root);
  }
  codex.on((ev) => { if (ev === "loaded") { const r = document.querySelector(".adv-main"); if (r) codex.annotate(r); if (!panel.hidden) codex.annotate(panel); } });
  // Explorer (the data table) is a tool, not an advisor: it opens from the Explore lens picker.
  const pickerEl = document.getElementById("lens-picker");
  const addExplorerEntry = () => {
    const head = pickerEl?.querySelector(".lp-head");
    if (!head || head.querySelector(".lp-explorer") || !app.advisors) return;
    const b = document.createElement("button");
    b.type = "button"; b.className = "lp-explorer"; b.textContent = "Data table ↗";
    b.title = "Explorer: every number as a table you can sort, filter and chart";
    b.addEventListener("click", (e) => { e.stopPropagation(); dock.closePicker?.(); app.advisors.open("explorer"); });
    head.querySelector(".lp-close")?.before(b);
  };
  if (pickerEl) new MutationObserver(addExplorerEntry).observe(pickerEl, { childList: true });
  explore.addEventListener("click", () => reveal.used("lenses"));
  document.getElementById("btn-lenses")?.addEventListener("click", () => reveal.used("lensDepth"));
  onTrustSeen((level) => {
    if (codex.learn(`trust-${level}`, "a source card")) reveal.used("yields");
  });
  // A quiet dot on the Codex when it has learned something since you last looked.
  let lastSeen = codex.learnedCount;
  codex.on((ev) => {
    if (ev === "open") { reveal.track("codex"); lastSeen = codex.learnedCount; codexBtn.classList.remove("new-dot"); }
    else if (ev === "learn" && !codex.isOpen && codex.learnedCount > lastSeen) codexBtn.classList.add("new-dot");
  });
  reveal.on(() => { dock.rerender(); arrange(); });

  return {
    codex, reveal,
    get menuOpen() { return !menu.hidden; },
    closeMenu: () => toggleMenu(false),
    // Visible top-level actions right now (for the ≤5 rule and QA).
    actions: () => [...host.children].filter((b) => b.offsetParent).map((b) => b.querySelector(".lbl")?.textContent || b.getAttribute("aria-label")),
  };
}

export { icon };
