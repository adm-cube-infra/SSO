"""Local issuer and authentik adapter for the reference installation."""

import datetime as dt
import ipaddress
import json
import os
import subprocess
import sys
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization as pem
from cryptography.hazmat.primitives.asymmetric import rsa

BASE = Path("/root/lab")
NAMES = {
    "jwt": "authentik Internal JWT Certificate",
    "oidc": "authentik Self-signed Certificate",
    "tls": "Cube TLS",
}
PEM = pem.Encoding.PEM


def unpack(pair):
    cert, key = pair
    c = x509.load_pem_x509_certificate(cert.encode())
    k = pem.load_pem_private_key(key.encode(), None)
    if c.public_key().public_numbers() != k.public_key().public_numbers():
        raise ValueError("key mismatch")
    return c, k


def issue(name, years, issuer=None, ca=False, sans=None, key=None):
    now = dt.datetime.now(dt.timezone.utc)
    key = key or rsa.generate_private_key(public_exponent=65537, key_size=3072)
    subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, name)])
    parent, signing = unpack(issuer) if issuer else (None, key)
    end = now.replace(
        year=now.year + years, day=28 if (now.month, now.day) == (2, 29) else now.day
    )
    if parent and parent.not_valid_after_utc < end:
        end = parent.not_valid_after_utc
        if end < now + dt.timedelta(days=180):
            raise ValueError("renew CA first")
    b = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(parent.subject if parent else subject)
        .serial_number(x509.random_serial_number())
        .public_key(key.public_key())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(end)
        .add_extension(x509.BasicConstraints(ca, 0 if ca else None), True)
        .add_extension(
            x509.KeyUsage(True, False, not ca, False, False, ca, ca, False, False), True
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False
        )
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(signing.public_key()),
            False,
        )
    )
    if sans:
        b = b.add_extension(x509.SubjectAlternativeName(sans), False)
    if issuer:
        purposes = [
            (
                x509.ExtendedKeyUsageOID.CLIENT_AUTH
                if name == "Usage Client"
                else x509.ExtendedKeyUsageOID.SERVER_AUTH
            )
        ]
        b = b.add_extension(x509.ExtendedKeyUsage(purposes), False)
    cert = b.sign(signing, hashes.SHA256())
    return [
        cert.public_bytes(PEM).decode(),
        key.private_bytes(
            PEM, pem.PrivateFormat.TraditionalOpenSSL, pem.NoEncryption()
        ).decode(),
    ]


def management_host(host):
    # ID and the private machine endpoint share the configured site suffix.
    if not host.startswith(("id.", "id-")):
        raise ValueError("expected the configured id hostname")
    return "management" + host.removeprefix("id")


def leaf(host, ip, authority):
    return issue(
        host,
        10,
        authority,
        sans=[
            x509.DNSName(host),
            x509.DNSName(management_host(host)),
            x509.IPAddress(ipaddress.ip_address(ip)),
            x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
        ],
    )


# Keep primary keys and provider associations. ORM saves refresh expiry metadata.
ADAPTER = """
import json,sys,base64
from authentik.root.setup import setup
setup()
import django
django.setup()
from django.db import transaction
from authentik.crypto.models import CertificateKeyPair
names, updates = json.load(sys.stdin)
out = {}
with transaction.atomic():
    for i,name in names.items():
        q = CertificateKeyPair.objects.select_for_update().get(name=name)
        if i in updates:
            q.certificate_data,q.key_data = updates[i]
            q.save()
        out[i] = [q.certificate_data,q.key_data]
print('CUBE_DATA='+base64.b64encode(json.dumps(out).encode()).decode())
"""


def authentik(ids, updates=None):
    import base64

    p = subprocess.run(
        ["docker", "compose", "-p", "auth", "exec", "-T", "server", "python", "-c", ADAPTER],
        input=json.dumps([{i: NAMES[i] for i in ids}, updates or {}]),
        text=True,
        capture_output=True,
        check=True,
        timeout=45,
    )
    return json.loads(
        base64.b64decode(
            next(x[10:] for x in p.stdout.splitlines() if x.startswith("CUBE_DATA="))
        )
    )


def initialize():
    os.umask(0o077)
    paths = [BASE / f"{n}.{e}" for n in ("ca", "tls") for e in ("crt", "key")]
    if not any(p.exists() for p in paths):
        ca = issue("Cube Internal CA", 20, ca=True)
        tls = leaf(os.environ["ID"], os.environ["M"], ca)
        for path, content in zip(paths, ca + tls):
            with path.open("x") as f:
                f.write(content)
    for p in paths:
        if not p.is_file():
            raise SystemExit("Incomplete PKI. Restore original files first.")
    for cert, key in (paths[:2], paths[2:]):
        unpack([cert.read_text(), key.read_text()])
    for option, value in [
        ("-verify_hostname", os.environ["ID"]),
        ("-verify_hostname", management_host(os.environ["ID"])),
        ("-verify_ip", os.environ["M"]),
        ("-verify_ip", "127.0.0.1"),
    ]:
        subprocess.run(
            [
                "openssl",
                "verify",
                "-x509_strict",
                option,
                value,
                "-CAfile",
                paths[0],
                paths[2],
            ],
            check=True,
        )


if __name__ == "__main__":
    if sys.argv[1:] == ["init"]:
        initialize()
    elif sys.argv[1:] == ["signing"]:
        pairs = authentik(["jwt", "oidc"])
        replacements = {}
        for i, pair in pairs.items():
            cert, key = unpack(pair)
            if (cert.not_valid_after_utc - cert.not_valid_before_utc).days <= 370:
                replacements[i] = issue(
                    NAMES[i],
                    10,
                    key=key,
                    sans=(
                        list(
                            cert.extensions.get_extension_for_class(
                                x509.SubjectAlternativeName
                            ).value
                        )
                        if x509.ExtensionOID.SUBJECT_ALTERNATIVE_NAME
                        in [e.oid for e in cert.extensions]
                        else None
                    ),
                )
        if replacements:
            authentik(replacements, replacements)
    else:
        raise SystemExit("pki.py init | signing")
