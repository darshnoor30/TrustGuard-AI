"""Local-only issuer for development. Never mount the private key in the gateway."""

import argparse, json, secrets, time
from pathlib import Path
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization as fmt


def provision(root):
    root.mkdir(mode=0o700)
    identity = root / "identity"
    identity.mkdir()
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    (root / "issuer.pem").write_bytes(
        key.private_bytes(fmt.Encoding.PEM, fmt.PrivateFormat.PKCS8, fmt.NoEncryption())
    )
    (identity / "lab.pem").write_bytes(
        key.public_key().public_bytes(
            fmt.Encoding.PEM, fmt.PublicFormat.SubjectPublicKeyInfo
        )
    )
    profiles = {
        r: dict(role=r, tools=t)
        for r, t in {
            "agent": ["create_ticket", "read_document"],
            "reviewer": ["create_ticket"],
            "auditor": [],
        }.items()
    }
    (identity / "issuer.json").write_text(
        json.dumps(
            dict(
                issuer="https://lab.invalid",
                audience="trustguard",
                tenant="lab",
                keys={"lab": "lab.pem"},
                principals=profiles,
            ),
            indent=2,
        ),
        encoding="utf8",
    )
    (root / "ledger.key").write_bytes(secrets.token_bytes(32))
    (root / "admin_password").write_text(secrets.token_hex(32))
    pw = secrets.token_hex(32)
    (root / "app_password").write_text(pw)
    (root / "gateway.dsn").write_text(
        "dbname=trustguard user=gateway host=db password=" + pw
    )


def mint(root, role):
    now = int(time.time())
    return jwt.encode(
        dict(
            iss="https://lab.invalid",
            aud="trustguard",
            tenant="lab",
            sub=role,
            iat=now,
            nbf=now,
            exp=now + 600,
            jti=secrets.token_hex(16),
        ),
        (root / "issuer.pem").read_bytes(),
        algorithm="RS256",
        headers={"kid": "lab", "typ": "at+jwt"},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "agent", "reviewer", "auditor"])
    action = parser.parse_args().action
    root = Path("secrets")
    if action == "init":
        provision(root)
    else:
        print(mint(root, action))
