import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bootstrap import pki


class IssuerTest(unittest.TestCase):
    def test_initialize(self):
        previous = os.umask(0o077)
        self.addCleanup(os.umask, previous)
        with tempfile.TemporaryDirectory() as d, patch.object(
            pki, "BASE", Path(d)
        ), patch.dict(os.environ, ID="id.example.org", M="192.0.2.12"):
            pki.initialize()
            original = {p: p.read_bytes() for p in Path(d).iterdir()}
            self.assertEqual(len(original), 4)
            for name, years in [("ca", 20), ("tls", 10)]:
                cert, _ = pki.unpack(
                    [
                        (Path(d) / (name + suffix)).read_text()
                        for suffix in [".crt", ".key"]
                    ]
                )
                self.assertAlmostEqual(
                    (cert.not_valid_after_utc - cert.not_valid_before_utc).days,
                    365.25 * years,
                    delta=2,
                )
            pki.initialize()
            self.assertEqual(original, {p: p.read_bytes() for p in Path(d).iterdir()})
            (Path(d) / "tls.key").unlink()
            with self.assertRaises(SystemExit):
                pki.initialize()
