import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_transit import monthly_fixture, source_bytes
from transit import ROOT, parse_source


class RebuildTests(unittest.TestCase):
    def test_tampered_existing_cache_is_not_replaced(self):
        import rebuild

        original = source_bytes(monthly_fixture())
        rows = monthly_fixture()
        rows[0] = (*rows[0][:4], '21', *rows[0][5:])
        tampered = source_bytes(rows)
        _, digest = parse_source(original)
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / 'fta.csv'
            file.write_bytes(tampered)
            with self.assertRaisesRegex(ValueError, 'revision'):
                rebuild.acquire(file, {'rows': 672, 'scoped_sha256': digest})
            self.assertEqual(file.read_bytes(), tampered)

    def test_cli_rebuilds_three_artifacts_and_detects_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            cmd = [sys.executable, str(ROOT / 'rebuild.py'), '--output', tmp]
            done = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            directory = Path(tmp)
            expected = {'recovery.csv', 'agency_change.csv', 'recovery.svg'}
            self.assertEqual({p.name for p in directory.iterdir()}, expected)
            (directory / 'recovery.csv').write_text('drift', encoding='utf-8')
            checked = subprocess.run([*cmd, '--check'], capture_output=True, text=True)
            self.assertNotEqual(checked.returncode, 0)
            self.assertIn('recovery.csv', checked.stderr)
            self.assertEqual((directory / 'recovery.csv').read_text(encoding='utf-8'), 'drift')
