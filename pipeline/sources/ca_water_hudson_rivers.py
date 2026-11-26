"""Rivers flowing into Hudson Bay / James Bay: monthly and annual mean discharge (Water Survey of Canada, HYDAT).

Data: MSC GeoMet OGC API (api.weather.gc.ca), collections hydrometric-stations and hydrometric-monthly-mean
(the HYDAT archive; m3/s). One gauge per major river, the lowest (closest to the coast) with a long record.
Annual mean is computed by canciv only for years with all 12 monthly means present (else null, not estimated).
Caveats: Nelson and Churchill are heavily regulated by Manitoba Hydro (Churchill River Diversion, 1976-77,
sends most of the Churchill's flow into the Nelson), La Grande (Québec) by Hydro-Québec since ~1979 — the gauges
record managed flows. Many northern gauges are discontinued; their series stop.
Interim: {unit: "m3/s", stations: {STATION_NUMBER: {river, name, prov, lat, lon, drainage_km2, status,
          monthly: {"YYYY-MM": v}, annual: {YYYY: v}, first, last, mean_annual}}}
"""

from __future__ import annotations

import json

from ..core.source import Source, SourceInfo

API = "https://api.weather.gc.ca/collections/"
STATIONS = {  # station -> river label
    "05UF007": "Nelson", "06FD001": "Churchill", "04AB001": "Hayes", "06GD001": "Seal",
    "04CC001": "Severn", "04DC001": "Winisk", "04FC001": "Attawapiskat", "04HA001": "Albany",
    "04LG004": "Moose", "06MA006": "Thelon", "06LC001": "Kazan", "03ED001": "Grande rivière de la Baleine",
    "03DF001": "La Grande", "03AD001": "Nottaway",
}


class CaWaterHudsonRivers(Source):
    info = SourceInfo(
        id="ca_water_hudson_rivers",
        title="Hudson Bay and James Bay rivers: monthly mean discharge",
        publisher="Environment and Climate Change Canada, Water Survey of Canada (HYDAT, via MSC GeoMet OGC API)",
        homepage="https://wateroffice.ec.gc.ca/",
        license="Open Government Licence – Canada (ECCC Data Servers End-use Licence is OGL-based)",
        description="Monthly mean river flow (cubic metres per second) at the lowest long-record gauge on 14 major "
        "rivers draining to Hudson Bay and James Bay (Nelson, Churchill, Hayes, Seal, Severn, Winisk, Attawapiskat, "
        "Albany, Moose, Thelon, Kazan, Grande rivière de la Baleine, La Grande, Nottaway). Annual means are "
        "averaged by canciv only for years with all 12 months. Nelson, Churchill and La Grande flows are "
        "regulated by hydro dams; several gauges are discontinued.",
        used_for=["Hudson Bay panel: river inflows", "River tooltips"],
    )

    def fetch(self, force=False):
        for s in STATIONS:
            self.download(f"{API}hydrometric-stations/items?STATION_NUMBER={s}&f=json", f"st_{s}.json", force=force)
            self.download(f"{API}hydrometric-monthly-mean/items?STATION_NUMBER={s}&f=json&limit=10000"
                          "&properties=DATE,MONTHLY_MEAN_DISCHARGE", f"mm_{s}.json", force=force)

    def process(self) -> dict:
        out, files = {}, []
        for s, river in STATIONS.items():
            st = json.loads((self.raw_dir / f"st_{s}.json").read_text())["features"][0]
            mm = json.loads((self.raw_dir / f"mm_{s}.json").read_text())
            assert mm.get("numberReturned", 0) == mm.get("numberMatched", 0), s  # no truncation
            monthly = {f["properties"]["DATE"]: f["properties"]["MONTHLY_MEAN_DISCHARGE"] for f in mm["features"]
                       if f["properties"].get("MONTHLY_MEAN_DISCHARGE") is not None}
            by_y: dict[str, list] = {}
            for d, v in monthly.items():
                by_y.setdefault(d[:4], []).append(v)
            annual = {y: round(sum(v) / 12, 1) for y, v in sorted(by_y.items()) if len(v) == 12}
            p = st["properties"]
            out[s] = {"river": river, "name": p["STATION_NAME"], "prov": p["PROV_TERR_STATE_LOC"],
                      "lon": st["geometry"]["coordinates"][0], "lat": st["geometry"]["coordinates"][1],
                      "drainage_km2": p.get("DRAINAGE_AREA_GROSS"), "status": p.get("STATUS_EN"),
                      "monthly": dict(sorted(monthly.items())), "annual": annual,
                      "first": min(monthly) if monthly else None, "last": max(monthly) if monthly else None,
                      "mean_annual": round(sum(annual.values()) / len(annual), 1) if annual else None}
            files += [f"st_{s}.json", f"mm_{s}.json"]
            print(f"  {s} {river}: {len(monthly)} months {out[s]['first']}..{out[s]['last']}, "
                  f"{len(annual)} full years, mean {out[s]['mean_annual']}")
        return {"unit": "m3/s", "stations": out, "vintage": "HYDAT via GeoMet (retrieved 2026-11)", "_files": files}
