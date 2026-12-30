import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bootstrap import recovery


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "smtp"

    @patch("bootstrap.recovery.subprocess.run")
    def test_server_credentials_only_on_stdin(self, run):
        smtp = dict(mode="starttls", password="unpublished-value")
        self.path.write_text(json.dumps(smtp))
        recovery.configure(self.path)
        self.assertNotIn(smtp["password"], str(run.call_args.args))
        self.assertEqual(json.loads(run.call_args.kwargs["input"]), smtp)
        with self.assertRaises(ValueError):
            recovery.configure(self.path, "172.18.0.1")

    @patch("bootstrap.recovery.subprocess.run")
    def test_isolated_sink(self, run):
        self.path.write_text(json.dumps(dict(mode="sink", host="127.0.0.1")))
        with self.assertRaises(ValueError):
            recovery.configure(self.path)
        recovery.configure(self.path, "172.18.0.1")
        self.assertEqual(json.loads(run.call_args.kwargs["input"])["host"], "172.18.0.1")
        self.path.write_text(json.dumps(dict(mode="sink", password="not-allowed")))
        with self.assertRaises(ValueError):
            recovery.configure(self.path, "172.18.0.1")
