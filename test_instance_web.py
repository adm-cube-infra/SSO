from pathlib import Path
import re
import tempfile
import unittest
from uuid import uuid4
from bootstrap.instance import identify
from bootstrap.web_listeners import update, INCLUDE


class Web(unittest.TestCase):
    def test_machine_routes_are_lan_only(self):
        include = (Path(__file__).parent/"bootstrap"/"web.inc").read_text()
        rule = re.search(r'if \(\$cube_extra_path ~\* "([^"]+)"\) \{ return 404;', include)[1]
        for route in ("join", "cube-toolkit", "cube-node", "cube-module", "edge-end", "internal"):
            for suffix in ("", "/", "/register"):
                self.assertRegex("/"+route+suffix, rule)
        self.assertNotRegex("/cube-sessions/api/modules", rule)

    def test_only_requested_server(self):
        def site(host):
            return 'server {\n listen 192.0.2.1:443 ssl;\n server_name '+host+';\n}\n'
        private = site('management.example.org')
        text = private + site('portal.example.org') + site('192.0.2.1')
        spec = {'portal.example.org'}, '192.0.2.1'
        edited = update(text,*spec)
        self.assertEqual(edited,update(edited,*spec))
        self.assertEqual(edited.count(INCLUDE),1)
        self.assertIn(private,edited)
        self.assertIn(site('192.0.2.1'),edited)
        with self.assertRaises(ValueError):
            update(text+text,*spec)
        with self.assertRaises(ValueError):
            update(edited.replace('192.0.2.1:443','192.0.2.9:443'),*spec)

    def test_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/'stamp'
            uid=str(uuid4())
            with self.assertRaises(FileNotFoundError):
                identify(uid,file,True)
            old=identify(uid,file)
            self.assertEqual(old,identify('',file,True))
            with self.assertRaises(ValueError):
                identify(str(uuid4()),file,True)
            self.assertNotEqual(old,identify(uid,Path(tmp)/'other'))
