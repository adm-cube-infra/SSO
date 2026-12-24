import os
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch
from bootstrap import pki


class MachineTLS(TestCase):
    def test_management_san_and_existing_pair(self):
        for suffix in ("", "-blue"):
            with self.subTest(suffix=suffix), tempfile.TemporaryDirectory() as d, \
                    patch.object(pki, "BASE", Path(d)), \
                    patch.dict(os.environ, ID=f"id{suffix}.example.net", M="198.51.100.34"):
                mask = os.umask(0o077)
                try:
                    pki.initialize()
                    tls = Path(d, "tls.crt").read_bytes()
                    pki.initialize()
                    self.assertEqual(tls, Path(d, "tls.crt").read_bytes())
                finally:
                    os.umask(mask)
