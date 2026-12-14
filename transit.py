"""Rebuild a matched-agency transit recovery analysis."""

import csv
import hashlib
import io
import json
import re
import sqlite3
from contextlib import closing
from fractions import Fraction
from itertools import product
from math import ceil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
AGENCIES = {'10003': 'MBTA', '20008': 'NYCT', '30030': 'WMATA', '50066': 'CTA'}
MODES = {'HR': 'Heavy rail', 'MB': 'Bus'}
YEARS = tuple(range(2019, 2026))
SOURCE_COLUMNS = ('ntd_id', 'mode', 'tos', 'date', 'upt', 'vrh',
                  'mode_type_of_service_status', 'reporter_type')
MAX_ROWS = 1000


def parse_source(payload):
    """Validate the full monthly grid and hash canonical values and source flags."""
    reader = csv.reader(io.StringIO(payload.decode('utf-8-sig'), newline=''), strict=True)
    if tuple(next(reader, ())) != SOURCE_COLUMNS:
        raise ValueError('Unexpected FTA CSV schema')
    expected = {(agency, mode, f'{year}-{month:02d}')
                for agency, mode, year, month in product(AGENCIES, MODES, YEARS, range(1, 13))}
    records = {}
    for line_no, record in enumerate(reader, 2):
        if line_no > MAX_ROWS:
            raise ValueError('Source response reached the configured row cap')
        if len(record) != len(SOURCE_COLUMNS):
            raise ValueError(f'Wrong number of source fields on line {line_no}')
        agency, mode, tos, date, upt, vrh, status, reporter = record
        key = (agency, mode, date[:7])
        if key not in expected or tos != 'DO' or date != f'{key[2]}-01T00:00:00.000':
            raise ValueError(f'Source row outside scope on line {line_no}')
        if key in records:
            raise ValueError(f'Source duplicate key: {key}')
        if not all(re.fullmatch(r'[0-9]+', n) for n in (upt, vrh)) or int(vrh) == 0:
            raise ValueError(f'Expected integer boardings and positive integer hours: {key}')
        if not status.strip() or not reporter.strip():
            raise ValueError(f'Blank source flag: {key}')
        records[key] = (*key, int(upt), int(vrh), tos, status, reporter)
    if set(records) != expected:
        missing = sorted(expected - records.keys())
        raise ValueError(f'Incomplete source calendar: {len(missing)} missing; first is {missing[0]}')
    canonical = [records[key] for key in sorted(records)]
    digest = hashlib.sha256(json.dumps(canonical, separators=(',', ':')).encode('ascii')).hexdigest()
    return [record[:5] for record in canonical], digest


def verify_source(payload, lock):
    """Refuse in-scope revisions, even when the endpoint still returns a full grid."""
    rows, digest = parse_source(payload)
    if len(rows) != lock['rows'] or digest != lock['scoped_sha256']:
        raise ValueError('FTA scoped data revision detected; use the original cache or offline snapshot')
    return rows


def annualize(rows):
    """Aggregate at the agency, mode, and calendar year grain."""
    with closing(sqlite3.connect(':memory:')) as con:
        con.execute('''CREATE TABLE monthly (
            agency TEXT NOT NULL, mode TEXT NOT NULL, month TEXT NOT NULL,
            boardings INTEGER NOT NULL, hours INTEGER NOT NULL,
            PRIMARY KEY (agency, mode, month)
        )''')
        con.executemany('INSERT INTO monthly VALUES (?, ?, ?, ?, ?)', rows)
        return con.execute((ROOT / 'sql/annual.sql').read_text(encoding='utf-8')).fetchall()


ANNUAL_COLUMNS = ('ntd_id', 'mode', 'year', 'months', 'boardings', 'vehicle_revenue_hours')


def csv_bytes(columns, rows):
    buffer = io.StringIO(newline='')
    writer = csv.writer(buffer, lineterminator='\n')
    writer.writerow(columns)
    writer.writerows(rows)
    return buffer.getvalue().encode('utf-8')


def parse_annual(payload):
    reader = csv.reader(io.StringIO(payload.decode('utf-8'), newline=''), strict=True)
    if tuple(next(reader, ())) != ANNUAL_COLUMNS:
        raise ValueError('Unexpected annual snapshot schema')
    expected = set(product(AGENCIES, MODES, YEARS))
    rows = {}
    for agency, mode, year, count, boardings, hours in reader:
        key = (agency, mode, int(year))
        if key not in expected or key in rows:
            raise ValueError(f'Duplicate or out-of-scope annual key: {key}')
        if int(count) != 12 or min(int(boardings), int(hours)) <= 0:
            raise ValueError(f'Annual key needs 12 months and positive totals: {key}')
        rows[key] = (*key, 12, int(boardings), int(hours))
    if set(rows) != expected:
        raise ValueError('Incomplete annual calendar')
    return [rows[key] for key in sorted(rows)]


def bridge(boardings_0, hours_0, boardings_1, hours_1):
    """Split a change in boardings into exact symmetric accounting effects."""
    rate_0, rate_1 = Fraction(boardings_0, hours_0), Fraction(boardings_1, hours_1)
    hours_effect = (hours_1 - hours_0) * (rate_1 + rate_0) / 2
    rate_effect = (rate_1 - rate_0) * Fraction(hours_1 + hours_0, 2)
    if hours_effect + rate_effect != boardings_1 - boardings_0:
        raise ValueError('Boardings bridge did not reconcile')
    return hours_effect, rate_effect


def summarize(annual):
    values = {(agency, mode, year): (boardings, hours)
              for agency, mode, year, _, boardings, hours in annual}
    cohorts = {'four agencies': tuple(AGENCIES), 'without NYCT': tuple(a for a in AGENCIES if a != '20008')}
    trends = []
    for (cohort, ids), mode in product(cohorts.items(), MODES):
        def totals(year):
            return tuple(map(sum, zip(*(values[a, mode, year] for a in ids))))

        base_b, base_h = totals(YEARS[0])
        for year in YEARS:
            boardings, hours = totals(year)
            trends.append(dict(cohort=cohort, mode=mode, year=year, boardings=boardings,
                               vehicle_revenue_hours=hours, boardings_per_hour=Fraction(boardings, hours),
                               boardings_index=Fraction(100 * boardings, base_b),
                               hours_index=Fraction(100 * hours, base_h)))
    changes = []
    for agency, mode in product(AGENCIES, MODES):
        b0, h0 = values[agency, mode, YEARS[0]]
        b1, h1 = values[agency, mode, YEARS[-1]]
        hours_effect, rate_effect = bridge(b0, h0, b1, h1)
        changes.append(dict(ntd_id=agency, agency=AGENCIES[agency], mode=mode, boarding_change=b1 - b0,
                            boardings_recovered_pct=Fraction(100 * b1, b0),
                            hours_recovered_pct=Fraction(100 * h1, h0),
                            boardings_per_hour_2019=Fraction(b0, h0),
                            boardings_per_hour_2025=Fraction(b1, h1),
                            hours_effect_boardings=hours_effect, rate_effect_boardings=rate_effect))
    return trends, changes


def chart(trends):
    """Deterministic, accessible two-panel timeline using a common y-scale."""
    series = {(r['mode'], r['year']): r for r in trends if r['cohort'] == 'four agencies'}
    measures = (('boardings_index', '#00706a', 'Boardings'), ('hours_index', '#965221', 'Service hours'))
    upper = max(125, 25 * ceil(max(r[k] for r in series.values() for k, _, _ in measures) / 25))
    top, bottom = 126, 337

    def y(value):
        return bottom - (bottom - top) * float(value / upper)

    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="920" height="417" viewBox="0 0 920 417" role="img" aria-labelledby="title desc">',
        '<title id="title">Transit ridership and service recovery by mode</title>',
        '<desc id="desc">Annual boardings and vehicle revenue hours for directly operated bus and heavy rail at MBTA, NYCT, WMATA, and CTA. Each series is indexed to its own 2019 total.</desc>',
        '<rect width="920" height="417" rx="14" fill="#f3f7fa"/>',
        '<g font-family="system-ui, sans-serif" fill="#14263a">',
        '<text x="30" y="36" font-size="25" font-weight="700">Did ridership keep up with service?</text>',
        '<text x="30" y="61" font-size="14" fill="#475a6c">Four agencies · directly operated service · 2019 = 100</text>',
    ]
    for i, (_, color, label) in enumerate(measures):
        x = 30 + 137 * i
        dash = ' stroke-dasharray="6 4"' if i else ''
        parts += [f'<path d="M{x} 87h26" stroke="{color}" stroke-width="3"{dash}/>',
                  f'<text x="{x + 33}" y="92" font-size="13">{label}</text>']
    for j, (mode, label) in enumerate(MODES.items()):
        left = 68 + j * 447
        right = left + 346
        xs = [left + (right - left) * i / (len(YEARS) - 1) for i in range(len(YEARS))]
        parts += [f'<rect x="{left - 45}" y="102" width="427" height="274" rx="8" fill="white"/>',
                  f'<text x="{left}" y="120" font-size="15" font-weight="700">{label}</text>']
        for tick in range(0, upper + 1, 25):
            height = y(tick)
            color = '#8797a8' if tick == 100 else '#e0e8ee'
            parts += [f'<path d="M{left} {height:.2f}H{right}" stroke="{color}"/>',
                      f'<text x="{left - 8}" y="{height + 4:.2f}" text-anchor="end" font-size="11">{tick}</text>']
        for x, year in zip(xs, YEARS):
            parts.append(f'<text x="{x:.1f}" y="357" text-anchor="middle" font-size="11">{year}</text>')
        for i, (key, color, _) in enumerate(measures):
            coords = [(x, y(series[mode, year][key])) for x, year in zip(xs, YEARS)]
            points = ' '.join(f'{x:.2f},{h:.2f}' for x, h in coords)
            dash = ' stroke-dasharray="6 4"' if i else ''
            parts.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="3"{dash}/>')
            if not i:
                parts.extend(f'<circle cx="{x:.2f}" cy="{h:.2f}" r="3" fill="{color}"/>' for x, h in coords)
    parts += ['<text x="30" y="399" font-size="12" fill="#475a6c">Source: FTA National Transit Database · Complete Monthly Ridership</text>',
              '</g></svg>']
    return ('\n'.join(parts) + '\n').encode('utf-8')
