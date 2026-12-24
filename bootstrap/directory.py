"""Optional LDAPS directory for a fresh authentik site. Run once as root."""

import os

from identity import H, api, apply, entry, find, rows, sec


def build():
    if any(app.get("slug") == "ldap" for app in rows("core/applications")):
        raise SystemExit("LDAP already configured")
    flows = {row["slug"]: row["pk"] for row in rows("flows/instances")}
    shared = dict(invalidation_flow=flows["default-provider-invalidation-flow"])
    apply(
        "ldap-credentials",
        [
            entry("rbac.role", dict(name="LDAP Search"), dict(permissions=[])),
            entry(
                "crypto.certificatekeypair",
                dict(name="Cube TLS"),
                dict(
                    certificate_data=(H / "tls.crt").read_text().strip() + "\n",
                    key_data=(H / "tls.key").read_text().strip() + "\n",
                ),
            ),
        ],
    )
    reader = find("rbac/roles", "LDAP Search")["pk"]
    a = [
        entry(
            "core.user",
            dict(username="CUBE_LDAP_READER"),
            dict(
                name="LDAP Search",
                type="service_account",
                roles=[reader],
                password=sec("reader"),
            ),
        )
    ]
    a.append(
        entry(
            "providers_ldap.ldapprovider",
            dict(name="Lab LDAP"),
            dict(
                authorization_flow=flows["default-authentication-flow"],
                base_dn="dc=cube,dc=test",
                certificate=find("crypto/certificatekeypairs", "Cube TLS")["pk"],
                tls_server_name=os.environ["ID"],
                search_mode="direct",
                bind_mode="direct",
                **shared,
            ),
            permissions=[
                dict(
                    permission="authentik_providers_ldap.search_full_directory",
                    role=reader,
                )
            ],
        )
    )
    apply(
        "ldap-base",
        [{k: v for k, v in x.items() if k != "permissions"} for x in a],
    )
    apply("ldap-directory", a)
    print("directory ready")
    lp = find("providers/ldap", "Lab LDAP")["pk"]
    a = [
        entry(
            "core.application",
            dict(slug="ldap"),
            dict(name="Lab LDAP", provider=lp, meta_hide=True),
        ),
        entry(
            "policies_expression.expressionpolicy",
            dict(name="ldap access"),
            dict(expression='return request.user.username == "CUBE_LDAP_READER"'),
        ),
    ]
    apply("apps", a)
    app = find("core/applications", "Lab LDAP")
    expr = find("policies/expression", "ldap access")
    apply(
        "outpost",
        [
            entry(
                "policies.policybinding",
                dict(target=app["pk"], order=0),
                dict(policy=expr["pk"]),
            ),
            entry(
                "outposts.outpost",
                dict(name="Lab LDAP"),
                dict(
                    type="ldap",
                    providers=[lp],
                    config=api("outposts/instances/default_settings/")["config"],
                ),
            ),
        ],
    )
    print("outpost ready")

    def token(u):
        return api("core/tokens/" + u + "/view_key/")["key"]

    (H / "ldap.env").write_text(
        "AUTHENTIK_TOKEN="
        + token(find("outposts/instances", "Lab LDAP")["token_identifier"])
        + "\n"
    )


if __name__ == "__main__":
    os.umask(0o077)
    build()
