import unittest
from unittest.mock import patch
from wait_ready import ready


class LoginReadiness(unittest.TestCase):
    def check(self, flow=302, redirect="/if/flow/default-authentication-flow/", active=True):
        with patch("wait_ready.http.client.HTTPSConnection") as client:
            response = client.return_value.getresponse.return_value
            response.status = 200
            response.getheader.side_effect = ["", redirect, "", ""]
            response.read.return_value = b'{"results":[{"username":"akadmin","is_active":true,"is_superuser":true}]}'
            if not active:
                response.read.return_value = b'{"results":[]}'
            from unittest.mock import PropertyMock
            type(response).status = PropertyMock(side_effect=[200, flow, 200, 200])
            result = ready("https://id.campus.invalid", "test-token")
            for call in client.return_value.request.call_args_list:
                self.assertEqual(bool(call.kwargs["headers"]), call.args[1].startswith("/api/"))
            return result

    def test_first_boot(self):
        self.assertFalse(self.check(flow=404))
        self.assertFalse(self.check(active=False))
        self.assertFalse(self.check(redirect="https://wrong.invalid/if/flow/other/"))
        self.assertTrue(self.check())
