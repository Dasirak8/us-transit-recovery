import unittest
from fractions import Fraction
from xml.etree import ElementTree

import transit


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.rows = [(agency, mode, year, 12,
                      100 if year == 2019 else (100 if agency == '10003' else 120),
                      10 if year == 2019 else 20)
                     for agency in transit.AGENCIES for mode in transit.MODES for year in transit.YEARS]

    def test_bridge_reconciles_opposing_effects(self):
        self.assertEqual(transit.bridge(100, 10, 120, 20), (Fraction(80), Fraction(-60)))

    def test_cohort_rate_uses_sums_and_benchmark_excludes_nyct(self):
        self.rows[0] = ('10003', 'HR', 2019, 12, 105, 90)
        trends, changes = transit.summarize(self.rows)
        keys = {(r['cohort'], r['mode'], r['year']): r for r in trends}
        baseline = keys['four agencies', 'HR', 2019]
        self.assertEqual(baseline['boardings_per_hour'], Fraction(405, 120))
        self.assertEqual(keys['without NYCT', 'HR', 2025]['boardings_index'], Fraction(34000, 305))
        self.assertEqual(sum(r['boarding_change'] for r in changes if r['mode'] == 'HR'), 55)

    def test_svg_contains_two_mode_panels_and_accessible_title(self):
        trends, _ = transit.summarize(self.rows)
        root = ElementTree.fromstring(transit.chart(trends))
        ns = {'s': 'http://www.w3.org/2000/svg'}
        self.assertIsNotNone(root.find('s:title', ns))
        labels = [node.text for node in root.findall('.//s:text', ns)]
        self.assertIn('Heavy rail', labels)
        self.assertIn('Bus', labels)

    def test_snapshot_rejects_incomplete_calendar(self):
        payload = transit.csv_bytes(transit.ANNUAL_COLUMNS, self.rows[:-1])
        with self.assertRaisesRegex(ValueError, 'calendar'):
            transit.parse_annual(payload)
