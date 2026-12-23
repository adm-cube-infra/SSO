"""Build a minimal override against the exact installed authentik stage."""
import sys,hashlib
from pathlib import Path
src=Path(sys.argv[1]).read_bytes()
if hashlib.sha256(src).hexdigest()!="4f8f47427d98cb3a0622b87a96e08c4a8f5d3049d477891dbf3f323df96e45ea":
    raise SystemExit('Review upstream static setup before enabling rotation')
code=src.decode().replace('from django.http import','from django.db import transaction\nfrom django.http import')
code=code.replace("    def challenge_valid(","    @transaction.atomic\n    def challenge_valid(")
code=code.replace("        device.confirmed = True","""        user = self.get_pending_user()
        if user.pk != device.user_id:
            raise PermissionError
        type(user)._default_manager.select_for_update().get(pk=user.pk)
        StaticDevice.objects.filter(user=user).delete()
        device.confirmed = True""".replace('type(user)._default_manager','StaticDevice._meta.get_field("user").remote_field.model.objects'))
assert "select_for_update()" in code and "@transaction.atomic" in code
compile(code,"stage.py","exec")
Path(sys.argv[2]).write_text(code)
