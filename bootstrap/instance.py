"""Seal the standalone SSO database before Portal joins it. Run from auth/."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
from uuid import UUID, uuid4


def identify(wanted, file, verify=False):
    if not file.exists() and not verify:
        uid = wanted or str(uuid4())
        with file.open("x") as fp:
            json.dump(dict(instance=uid, key=secrets.token_hex(32)), fp)
    record = json.loads(file.read_text())
    uid = str(UUID(record["instance"]))
    if (wanted and wanted != uid) or UUID(uid).int in (0, 2**128-1):
        raise ValueError("SSO instance does not match the existing deployment")
    key = bytes.fromhex(record["key"])
    if len(key) != 32:
        raise ValueError("invalid SSO recovery key")
    return uid, hashlib.sha256(key + UUID(uid).bytes).hexdigest()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--init", action="store_true", help="first installation or verified legacy DB only")
    args = parser.parse_args()
    wanted = json.loads(Path(__file__).resolve().parents[1].joinpath("instance.json").read_text())["sso"]
    uid, proof = identify(wanted, Path("cube-instance.json"), not args.init)
    sql = "BEGIN;\n"
    if args.init:
        sql += f"""CREATE TABLE IF NOT EXISTS cube_sso_identity (
          singleton boolean PRIMARY KEY CHECK(singleton), instance uuid UNIQUE NOT NULL, proof text NOT NULL);
          INSERT INTO cube_sso_identity VALUES(true,'{uid}','{proof}') ON CONFLICT DO NOTHING;"""
    sql += f"""DO $$ BEGIN
        IF NOT EXISTS (SELECT FROM cube_sso_identity WHERE instance='{uid}' AND proof='{proof}')
        THEN RAISE EXCEPTION 'SSO instance mismatch'; END IF;
        END $$; COMMIT;"""
    subprocess.run(["docker","compose","-p","auth","exec","-T","postgresql","sh","-ec",
                    'exec psql -Xq -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'],
                   input=sql,text=True,check=True)
    print(uid)


if __name__ == "__main__":
    main()
