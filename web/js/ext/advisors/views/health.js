// Health advisor: life expectancy and premature mortality (StatCan, by province and on the map), and — only in builds
// made with the CIHI flag — CIHI's health-system figures (physicians, nurses, surgical waits, spending), as published.
import { esc } from "../core/util.js";
import { section, mapPicker, sourcesHtml } from "../core/view.js";
import { loadLiving, lifeTableHtml, cihiTableHtml } from "../../../ui/living.js";

export function mount(ctx) {
  const { app, data, el } = ctx;
  const mapRow = document.createElement("div");
  mapRow.className = "adv-sec adv-mapsec";
  el.appendChild(mapRow);
  const has = (id) => !!app.lensById?.get(id);
  mapPicker(ctx, mapRow, {
    value: has("life_expectancy") ? "life_expectancy" : "terrain",
    options: [
      ...(has("life_expectancy") ? [{ value: "life_expectancy", label: "Life expectancy", lens: () => "life_expectancy" }] : []),
      ...(has("premature_mortality") ? [{ value: "premature_mortality", label: "Premature deaths", lens: () => "premature_mortality" }] : []),
      ...(has("amenities") ? [{ value: "amenities", label: "Wellbeing", lens: () => "amenities" }] : []),
      { value: "terrain", label: "Terrain", lens: () => null },
    ],
  });
  const lBody = section(el, { title: "How long people live", note: "Life expectancy at birth (3-year period) and premature mortality by province and territory, StatCan. The map lenses show health regions, assigned to census divisions by an approximate lookup." });
  const cBody = section(el, { title: "The health system", note: "Physicians, nurses, surgical waits and spending by province, from the Canadian Institute for Health Information." });
  lBody.innerHTML = cBody.innerHTML = `<p class="adv-empty">Loading…</p>`;
  loadLiving(app.loadData).then(({ living, cihi }) => {
    if (!lBody.isConnected) return;
    lBody.innerHTML = lifeTableHtml(living, app.data.states);
    cBody.innerHTML = cihi
      ? cihiTableHtml(cihi, app.data.states)
      : `<p class="adv-empty pad">CIHI data are not in this build. CIHI's terms of use require CIHI's written permission to include its data in software, so canciv leaves them out by default. A local build can include them with <code>uv run python -m pipeline build --with-cihi</code> (non-commercial use; see the README for how to request permission at copyright@cihi.ca).</p>`;
  });
  el.insertAdjacentHTML("beforeend", sourcesHtml(data, ["ca_life_expectancy", "ca_health", "ca_cihi"], [
    "Life expectancy and premature mortality are published by health region; they are not computed for municipalities or census divisions.",
    "Health regions are matched to census divisions by name and geography (2023 boundaries), an approximation.",
    `CIHI figures (when present) are reproduced exactly as published; ${esc("years marked “f” are CIHI forecasts")}.`,
  ]));
  return {};
}
