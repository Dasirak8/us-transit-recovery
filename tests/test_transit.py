import csv
import io
import unittest
from itertools import product

import transit


class AnnualizeTests(unittest.TestCase):
    def test_sql_sums_boardings_and_vehicle_hours_at_series_year_grain(self):
        result = transit.annualize([
            ('10003', 'HR', '2019-01', 60, 10),
            ('10003', 'HR', '2019-02', 40, 30),
            ('10003', 'HR', '2020-01', 8, 7),
            ('10003', 'MB', '2019-01', 31, 9),
        ])
        self.assertEqual(result, [
            ('10003', 'HR', 2019, 2, 100, 40),
            ('10003', 'HR', 2020, 1, 8, 7),
            ('10003', 'MB', 2019, 1, 31, 9),
        ])


def monthly_fixture():
    return [(agency, mode, 'DO', f'{year}-{month:02d}-01T00:00:00.000',
             '20', '10', 'Active', 'Full Reporter')
            for agency, mode, year, month in product(
                ('10003', '20008', '30030', '50066'), ('HR', 'MB'),
                range(2019, 2026), range(1, 13))]


def source_bytes(rows):
    buffer = io.StringIO(newline='')
    writer = csv.writer(buffer, quoting=csv.QUOTE_ALL)
    writer.writerow(('ntd_id', 'mode', 'tos', 'date', 'upt', 'vrh',
                     'mode_type_of_service_status', 'reporter_type'))
    writer.writerows(rows)
    return buffer.getvalue().encode('utf-8')


class SourceTests(unittest.TestCase):
    def test_reordering_and_line_endings_preserve_scope_lock(self):
        fixture = monthly_fixture()
        rows, digest = transit.parse_source(source_bytes(fixture))
        same, same_digest = transit.parse_source(source_bytes(fixture[::-1]).replace(b'\r\n', b'\n'))
        self.assertEqual((rows, digest), (same, same_digest))
        self.assertEqual(len(rows), 672)

    def test_rejects_duplicate_key_and_missing_month(self):
        fixture = monthly_fixture()
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            transit.parse_source(source_bytes(fixture[:-1] + fixture[:1]))
        with self.assertRaisesRegex(ValueError, 'calendar'):
            transit.parse_source(source_bytes(fixture[:-1]))

    def test_rejects_out_of_scope_date_or_blank_measure(self):
        first, *rest = monthly_fixture()
        with self.assertRaisesRegex(ValueError, 'scope'):
            transit.parse_source(source_bytes([(*first[:3], '2026-01-01T00:00:00.000', *first[4:]), *rest]))
        with self.assertRaisesRegex(ValueError, 'integer'):
            transit.parse_source(source_bytes([(*first[:4], '', *first[5:]), *rest]))

    def test_one_boarding_revision_fails_lock(self):
        first, *rest = monthly_fixture()
        _, digest = transit.parse_source(source_bytes([first, *rest]))
        with self.assertRaisesRegex(ValueError, 'revision'):
            transit.verify_source(source_bytes([(*first[:4], '21', *first[5:]), *rest]),
                                  {'scoped_sha256': digest, 'rows': 672})

    def test_status_revision_fails_lock(self):
        first, *rest = monthly_fixture()
        _, digest = transit.parse_source(source_bytes([first, *rest]))
        with self.assertRaisesRegex(ValueError, 'revision'):
            transit.verify_source(source_bytes([(*first[:6], 'Inactive', first[7]), *rest]),
                                  {'scoped_sha256': digest, 'rows': 672})
