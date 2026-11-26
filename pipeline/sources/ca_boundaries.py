"""Statistics Canada 2021 cartographic boundary files (provinces/territories, census divisions, CMAs/CAs).

Fetched from StatCan's ArcGIS REST MapServer as generalised GeoJSON (outSR 4326) because the www12 bulk
downloads are blocked from this machine. Keys follow the canciv convention: PRUID (2 digits), CDUID (4),
CMAUID (3; CMAPUID = PRUID + CMAUID for the provincial part of a CMA/CA that crosses a border).
"""

import json
import os
import ssl

from ..core.geo import geojson_rings
from ..core.source import Source, SourceInfo

BASE = "https://geo.statcan.gc.ca/geo_wa/rest/services/2021/Cartographic_boundary_files/MapServer"
PAGE = 25
# layer id, out fields, generalisation tolerance in degrees (~1-2 km; plenty for 25 km hexes)
LAYERS = {
    "provinces": (0, "PRUID,PRNAME,PRENAME,PREABBR", 0.01),
    "cds": (4, "CDUID,CDNAME,CDTYPE,PRUID", 0.01),
    "cmas": (6, "CMAUID,CMAPUID,CMANAME,CMATYPE,PRUID", 0.005),
}
# geo.statcan.gc.ca chains to "Sectigo Public Server Authentication Root R46", a public root that macOS trusts but
# OpenSSL's /etc/ssl/cert.pem (used by python.org/uv Pythons) lacks. We add it to a CA bundle for this fetch only.
# SHA-256 fingerprint 7B:B6:47:A6:2A:EE:AC:88:BF:25:7A:A5:22:D0:1F:FE:A3:95:E0:AB:45:C7:3F:93:F6:56:54:EC:38:F2:5A:06
SECTIGO_R46 = """\
-----BEGIN CERTIFICATE-----
MIIFijCCA3KgAwIBAgIQdY39i658BwD6qSWn4cetFDANBgkqhkiG9w0BAQwFADBf
MQswCQYDVQQGEwJHQjEYMBYGA1UEChMPU2VjdGlnbyBMaW1pdGVkMTYwNAYDVQQD
Ey1TZWN0aWdvIFB1YmxpYyBTZXJ2ZXIgQXV0aGVudGljYXRpb24gUm9vdCBSNDYw
HhcNMjEwMzIyMDAwMDAwWhcNNDYwMzIxMjM1OTU5WjBfMQswCQYDVQQGEwJHQjEY
MBYGA1UEChMPU2VjdGlnbyBMaW1pdGVkMTYwNAYDVQQDEy1TZWN0aWdvIFB1Ymxp
YyBTZXJ2ZXIgQXV0aGVudGljYXRpb24gUm9vdCBSNDYwggIiMA0GCSqGSIb3DQEB
AQUAA4ICDwAwggIKAoICAQCTvtU2UnXYASOgHEdCSe5jtrch/cSV1UgrJnwUUxDa
ef0rty2k1Cz66jLdScK5vQ9IPXtamFSvnl0xdE8H/FAh3aTPaE8bEmNtJZlMKpnz
SDBh+oF8HqcIStw+KxwfGExxqjWMrfhu6DtK2eWUAtaJhBOqbchPM8xQljeSM9xf
iOefVNlI8JhD1mb9nxc4Q8UBUQvX4yMPFF1bFOdLvt30yNoDN9HWOaEhUTCDsG3X
ME6WW5HwcCSrv0WBZEMNvSE6Lzzpng3LILVCJ8zab5vuZDCQOc2TZYEhMbUjUDM3
IuM47fgxMMxF/mL50V0yeUKH32rMVhlATc6qu/m1dkmU8Sf4kaWD5QazYw6A3OAS
VYCmO2a0OYctyPDQ0RTp5A1NDvZdV3LFOxxHVp3i1fuBYYzMTYCQNFu31xR13NgE
SJ/AwSiItOkcyqex8Va3e0lMWeUgFaiEAin6OJRpmkkGj80feRQXEgyDet4fsZfu
+Zd4KKTIRJLpfSYFplhym3kT2BFfrsU4YjRosoYwjviQYZ4ybPUHNs2iTG7sijbt
8uaZFURww3y8nDnAtOFr94MlI1fZEoDlSfB1D++N6xybVCi0ITz8fAr/73trdf+L
HaAZBav6+CuBQug4urv7qv094PPK306Xlynt8xhW6aWWrL3DkJiy4Pmi1KZHQ3xt
zwIDAQABo0IwQDAdBgNVHQ4EFgQUVnNYZJX5khqwEioEYnmhQBWIIUkwDgYDVR0P
AQH/BAQDAgGGMA8GA1UdEwEB/wQFMAMBAf8wDQYJKoZIhvcNAQEMBQADggIBAC9c
mTz8Bl6MlC5w6tIyMY208FHVvArzZJ8HXtXBc2hkeqK5Duj5XYUtqDdFqij0lgVQ
YKlJfp/imTYpE0RHap1VIDzYm/EDMrraQKFz6oOht0SmDpkBm+S8f74TlH7Kph52
gDY9hAaLMyZlbcp+nv4fjFg4exqDsQ+8FxG75gbMY/qB8oFM2gsQa6H61SilzwZA
Fv97fRheORKkU55+MkIQpiGRqRxOF3yEvJ+M0ejf5lG5Nkc/kLnHvALcWxxPDkjB
JYOcCj+esQMzEhonrPcibCTRAUH4WAP+JWgiH5paPHxsnnVI84HxZmduTILA7rpX
DhjvLpr3Etiga+kFpaHpaPi8TD8SHkXoUsCjvxInebnMMTzD9joiFgOgyY9mpFui
TdaBJQbpdqQACj7LzTWb4OE4y2BThihCQRxEV+ioratF4yUQvNs+ZUH7G6aXD+u5
dHn5HrwdVw1Hr8Mvn4dGp+smWg9WY7ViYG4A++MnESLn/pmPNPW56MORcr3Ywx65
LvKRRFHQV80MNNVIIb/bE/FmJUNS0nAiNs2fxBx1IK1jcmMGDw4nztJqDby1ORrp
0XZ60Vzk50lJLVU3aPAaOpg+VBeHVOmmJ1CJeyAvP/+/oYtKR5j/K3tJPsMpRmAY
QqszKbrAKbkTidOIijlBO8n9pu0f9GBj39ItVQGL
-----END CERTIFICATE-----
"""

# Short postal-style abbreviations (PREABBR is "N.L.", "Que." ...); the app uses 2-letter abbrs as US states did.
ABBR = {"10": "NL", "11": "PE", "12": "NS", "13": "NB", "24": "QC", "35": "ON", "46": "MB", "47": "SK",
        "48": "AB", "59": "BC", "60": "YT", "61": "NT", "62": "NU"}


class CaBoundaries(Source):
    info = SourceInfo(
        id="ca_boundaries",
        title="2021 Census cartographic boundary files (provinces, census divisions, CMAs/CAs)",
        publisher="Statistics Canada",
        homepage="https://www12.statcan.gc.ca/census-recensement/2021/geo/sip-pis/boundary-limites/index2021-eng.cfm",
        license="Statistics Canada Open Licence",
        description="Province/territory, census division (293) and census metropolitan area / census agglomeration "
        "outlines from the 2021 Census cartographic (shoreline-clipped) boundary files, served by StatCan's ArcGIS "
        "REST service and generalised there (~1 km tolerance). Used to decide which province and census division "
        "each hex belongs to.",
        used_for=["Map: land vs. water", "Province borders", "Census-division lookup for lenses", "CMA/CA lookup"],
    )

    def _file(self, name, offset):
        return f"{name}_{offset:04d}.geojson"

    def _url(self, layer, fields, tol, offset):
        return (f"{BASE}/{layer}/query?where=1%3D1&outFields={fields}&outSR=4326&maxAllowableOffset={tol}"
                f"&geometryPrecision=4&orderByFields=OBJECTID&resultOffset={offset}&resultRecordCount={PAGE}&f=geojson")

    def _trust_statcan(self):
        """Point urllib at a CA bundle = default bundle + Sectigo R46 (restored afterwards)."""
        paths = ssl.get_default_verify_paths()
        base = os.environ.get("SSL_CERT_FILE") or paths.cafile or paths.openssl_cafile
        bundle = self.raw_dir / "_ca_bundle.pem"
        bundle.parent.mkdir(parents=True, exist_ok=True)
        extra = open(base, encoding="ascii", errors="ignore").read() if base and os.path.exists(base) else ""
        bundle.write_text(extra + "\n" + SECTIGO_R46, encoding="ascii")
        return os.environ.get("SSL_CERT_FILE"), str(bundle)

    def fetch(self, force=False):
        old, bundle = self._trust_statcan()
        os.environ["SSL_CERT_FILE"] = bundle
        try:
            self._fetch(force)
        finally:
            if old is None:
                os.environ.pop("SSL_CERT_FILE", None)
            else:
                os.environ["SSL_CERT_FILE"] = old

    def _fetch(self, force=False):
        for name, (layer, fields, tol) in LAYERS.items():
            offset = 0
            while True:
                path = self.download(self._url(layer, fields, tol, offset), self._file(name, offset), force=force)
                n = len(json.loads(path.read_text(encoding="utf-8")).get("features", []))
                if n < PAGE:
                    break
                offset += PAGE

    def _features(self, name):
        files, offset = [], 0
        while (self.raw_dir / self._file(name, offset)).exists():
            files.append(self._file(name, offset))
            offset += PAGE
        feats = []
        for fn in files:
            feats += json.loads((self.raw_dir / fn).read_text(encoding="utf-8"))["features"]
        return files, feats

    def process(self):
        out, used = {}, []
        for name in LAYERS:
            files, feats = self._features(name)
            used += files
            rows = []
            for f in feats:
                p, g = f["properties"], f.get("geometry")
                rings = geojson_rings(g) if g else []
                if not rings:
                    continue
                if name == "provinces":
                    rows.append({"pruid": p["PRUID"], "abbr": ABBR[p["PRUID"]], "name": p["PRENAME"],
                                 "name_bil": p["PRNAME"], "rings": rings})
                elif name == "cds":
                    rows.append({"cduid": p["CDUID"], "name": p["CDNAME"], "type": p["CDTYPE"],
                                 "pruid": p["PRUID"], "rings": rings})
                else:
                    rows.append({"cmauid": p["CMAUID"], "cmapuid": p["CMAPUID"], "name": p["CMANAME"],
                                 "type": p["CMATYPE"], "pruid": p["PRUID"], "rings": rings})
            out[name] = rows
        counts = {k: len(v) for k, v in out.items()}
        if counts["provinces"] != 13 or counts["cds"] != 293:
            raise ValueError(f"unexpected boundary counts {counts}")
        print(f"    {counts}")
        return {"vintage": "2021 Census cartographic boundary files (generalised)", "_files": used, **out}
