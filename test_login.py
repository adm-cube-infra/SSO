import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


class LoginTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(__file__).parent / "bootstrap/login.py"
        spec = importlib.util.spec_from_file_location("cube_login", path)
        self.login = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, identity=Mock(H=Path(folder.name))):
            spec.loader.exec_module(self.login)
        self.ident = dict(pk="i", password_stage=None, flow_set=[dict(pk="flow")],
                          user_fields=["email", "username"])
        self.active = [
            dict(target="flow", pk="identify", stage="i", order=10),
            dict(target="flow", pk="separate", stage="p", order=20),
            dict(target="flow", pk="mfa", stage="a", order=30),
            dict(target="other", pk="other", stage="p", order=20),
        ]
        self.policy = []
        self.login.find = lambda path, name: self.ident.copy() if name == self.login.IDENT else {"pk": "p"}
        self.login.bindings = lambda path: self.active if path == "flows" else self.policy
        self.login.request = Mock(side_effect=self.handle)

    def handle(self, method, path, status, **kwargs):
        if method == "GET":
            return Mock(text="entries: default-authentication-password", content=b"backup")
        if method == "PATCH":
            self.assertEqual(path, "stages/identification/i/")
            self.ident.update(kwargs["json"])
        elif method == "DELETE":
            self.assertEqual(self.ident["password_stage"], "p")
            self.assertEqual(path, "flows/bindings/separate/")
            self.active.pop(1)

    def run_login(self):
        self.login.configure_login({"pk": "flow"})

    def test_mfa_and_other_flows_are_preserved(self):
        self.run_login()
        self.run_login()
        self.assertEqual(self.login.request.call_count, 3)
        self.assertEqual(self.ident["user_fields"], ["email", "username"])
        self.assertEqual([b["pk"] for b in self.active], ["identify", "mfa", "other"])
        self.assertEqual((self.login.H / "login-before.yaml").read_bytes(), b"backup")

    def test_resume_after_embedding(self):
        self.ident["password_stage"] = "p"
        (self.login.H / "login-before.yaml").write_bytes(b"original")
        self.run_login()
        self.login.request.assert_called_once_with("DELETE", "flows/bindings/separate/", 204)

    def test_never_remove_before_password_verified(self):
        self.login.request.side_effect = lambda m, p, status, **kw: self.handle(m, p, status, **kw) if m == "GET" else None
        with self.assertRaises(RuntimeError):
            self.run_login()
        self.assertEqual([c.args[0] for c in self.login.request.call_args_list], ["GET", "PATCH"])

    def test_custom_policy_stops_before_changes(self):
        self.policy.append(dict(target="separate", policy_obj={"name": "local"}))
        with self.assertRaises(ValueError):
            self.run_login()
        self.login.request.assert_not_called()
