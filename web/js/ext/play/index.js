// Play mode entry point (research/08_sim_spec.md §0). This stub only adds the header "Play" button and registers the
// "play" mode; the simulator (web/js/sim/*) and its data (web/data/sim/*) are lazy-loaded on first entry, so the atlas
// stays the default and loads no sim code or data. Route: #play=pm | #play=mayor:<CSDUID> (also accepts #/play).
export function install(app) {
  let mod = null;
  const load = () => (mod ? Promise.resolve(mod) : import("../../sim/ui.js").then((m) => (mod = m)));
  const btn = app.ui.addTopButton({
    id: "btn-play", icon: "🎲", label: "Play", title: "Play: an opt-in policy simulator (educational, not a prediction)",
    onClick: () => (app.mode === "play" ? app.setMode(null) : app.setMode("play", {})),
  });
  app.on("mode", ({ name }) => btn?.setAttribute("aria-pressed", String(name === "play")));
  app.registerMode("play", {
    enter(params) {
      load().then((m) => { if (app.mode === "play") return m.enter(app, params || {}); })
        .catch((e) => { console.error("Play mode failed to load", e); app.ui.toast?.("Play mode failed to load"); });
    },
    exit() { mod?.exit(app); },
    onEscape() { return mod?.onEscape?.() === true; },
  });
  app.hash.register("play", {
    get: () => (app.mode === "play" ? (mod?.hashValue?.() || "1") : null),
    set(v) {
      if (v && app.mode !== "play") app.setMode("play", { v });
      else if (!v && app.mode === "play") app.setMode(null);
    },
  });
  if (location.hash === "#/play") setTimeout(() => app.setMode("play", {}), 0);
}
