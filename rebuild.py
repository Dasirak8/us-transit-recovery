"""Build or verify the checkout's CSV and SVG outputs."""

import argparse
import csv
import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from transit import (ANNUAL_COLUMNS, ROOT, Fraction, annualize, chart, csv_bytes,
                     parse_annual, summarize, verify_source)

MAX_BYTES = 1_000_000


def acquire(cache, lock):
    """Use only verified records and never replace a pre-existing cache."""
    if cache.exists():
        with cache.open('rb') as saved:
            return verify_source(saved.read(MAX_BYTES + 1), lock)
    request = Request(lock['url'], headers={'User-Agent': 'us-transit-recovery/1.0', 'Accept': 'text/csv'})
    for attempt in range(3):
        try:
            with urlopen(request, timeout=20) as response:
                blob = response.read(MAX_BYTES + 1)
            break
        except (URLError, TimeoutError) as error:
            retryable = not isinstance(error, HTTPError) or error.code in (408, 429, 500, 502, 503, 504)
            if not retryable or attempt == 2:
                raise
            time.sleep(2 ** attempt)
    if len(blob) > MAX_BYTES:
        raise ValueError('FTA response exceeds byte bound')
    rows = verify_source(blob, lock)
    cache.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=cache.parent, delete=False) as output:
        temporary = Path(output.name)
        try:
            output.write(blob)
        except OSError:
            output.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        # Publish a verified cache atomically without replacing a concurrent writer.
        cache.hardlink_to(temporary)
    except FileExistsError:
        with cache.open('rb') as saved:
            return verify_source(saved.read(MAX_BYTES + 1), lock)
    finally:
        temporary.unlink(missing_ok=True)
    return rows


def report_csv(records):
    return csv_bytes(records[0], ([f'{float(v):.6f}' if isinstance(v, Fraction) else v
                                   for v in record.values()] for record in records))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--from-source', action='store_true', help='replay the pinned monthly FTA data')
    parser.add_argument('--cache', type=Path, default=ROOT / '.cache/fta.csv')
    parser.add_argument('--output', type=Path, default=ROOT / 'artifacts')
    parser.add_argument('--check', action='store_true', help='compare output bytes without writing reports')
    args = parser.parse_args()
    try:
        lock = json.loads((ROOT / 'data/source_lock.json').read_text(encoding='utf-8'))
        snapshot = (ROOT / 'data/annual_snapshot.csv').read_bytes()
        if hashlib.sha256(snapshot).hexdigest() != lock['annual_sha256']:
            raise ValueError('Annual snapshot hash mismatch')
        annual = parse_annual(snapshot)
        if len(annual) != lock['annual_rows']:
            raise ValueError('Annual snapshot row count mismatch')
        if args.from_source:
            annual = annualize(acquire(args.cache, lock))
            if csv_bytes(ANNUAL_COLUMNS, annual) != snapshot:
                raise ValueError('Full replay disagrees with the committed annual snapshot')
        trends, changes = summarize(annual)
        files = {'recovery.csv': report_csv(trends), 'agency_change.csv': report_csv(changes),
                 'recovery.svg': chart(trends)}
        if not args.check:
            args.output.mkdir(parents=True, exist_ok=True)
        for name, content in files.items():
            path = args.output / name
            if args.check:
                if not path.is_file() or path.read_bytes() != content:
                    raise ValueError(f'Output missing or different: {name}')
            else:
                path.write_bytes(content)
    except (OSError, ValueError, csv.Error) as error:
        print(f'Build failed: {error}', file=sys.stderr)
        return 1
    source = 'pinned monthly FTA extract' if args.from_source else 'annual snapshot (offline)'
    print(f'{"Verified" if args.check else "Built"} {len(files)} artifacts from {source}; {len(annual)} agency-mode-years.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
