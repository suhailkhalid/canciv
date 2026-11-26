"""Polygon helpers shared by the Canadian polygon sources (moved from usaciv's mirta.py) and the xlsx reader."""

import io
import unittest
import zipfile

from pipeline.sources import _ca_util as u


def square(x, y, d):
    return [[x, y], [x + d, y], [x + d, y + d], [x, y + d], [x, y]]


class PolygonTest(unittest.TestCase):
    def test_area(self):
        one = u.polygon_area_km2({"type": "Polygon", "coordinates": [square(-100, 50, 1)]})
        self.assertTrue(7000 < one < 8000, one)  # 1° x 1° at 50°N ≈ 7,960 km²
        holed = u.polygon_area_km2({"type": "Polygon", "coordinates": [square(-100, 50, 1), square(-99.75, 50.25, 0.5)]})
        self.assertAlmostEqual(holed / one, 0.75, delta=0.01)
        multi = u.polygon_area_km2({"type": "MultiPolygon", "coordinates": [[square(-100, 50, 1)], [square(-90, 50, 1)]]})
        self.assertAlmostEqual(multi / one, 2, delta=0.01)
        self.assertIsNone(u.polygon_area_km2(None))

    def test_simplify_drops_tiny_rings(self):
        ring = [[0, 0], [0.5, 0.0001], [1, 0], [1, 1], [0, 1], [0, 0]]
        rings = u.simplify_rings({"type": "Polygon", "coordinates": [ring, square(5, 5, 0.0001)]}, tol=0.01)
        self.assertEqual(len(rings), 1)
        self.assertEqual(len(rings[0]), 5)

    def test_dguid(self):
        self.assertEqual(u.dguid_uid("2021A00033520")[1], "3520")


class XlsxTest(unittest.TestCase):
    def test_rows(self):
        ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{ns}"><si><t>Toronto</t></si></sst>')
            z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="{ns}"><sheetData><row r="1">'
                       '<c r="A1" t="s"><v>0</v></c><c r="C1"><v>535</v></c></row></sheetData></worksheet>')
        self.assertEqual(u.xlsx_rows(buf), [["Toronto", "", "535"]])


if __name__ == "__main__":
    unittest.main()
