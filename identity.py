"""Exchange a signed, audience-restricted access token for a short local grant."""

import hashlib, json, os, secrets
from pathlib import Path
from integrity import sign


class Issuer:
    def __init__(self, issuer, audience, tenant, keys, principals, token_profile='standard'):
        import jwt
        from cryptography.hazmat.primitives.serialization import load_pem_public_key
        from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey

        self.jwt = jwt
        if (
            not issuer.startswith("https://")
            or not audience
            or not keys
            or not principals
        ):
            raise ValueError("Incomplete issuer profile")
        self.issuer, self.audience, self.tenant = issuer, audience, tenant
        self.keys = {k: load_pem_public_key(v) for k, v in keys.items()}
        if any(
            not isinstance(k, RSAPublicKey) or k.key_size < 2048
            for k in self.keys.values()
        ):
            raise ValueError("Expected RSA verification keys of at least 2048 bits")
        if token_profile not in ("standard", "keycloak"):
            raise ValueError("Unknown token profile")
        self.token_profile = token_profile
        self.principals = principals
        for subject, profile in principals.items():
            if (
                not subject
                or profile["role"] not in ("agent", "reviewer", "auditor")
                or not isinstance(profile["tools"], list)
                or not set(profile["tools"]) <= set(["create_ticket", "read_document"])
            ):
                raise ValueError("Invalid identity mapping")
            if token_profile == "keycloak":
                client = profile.get("client_id")
                if (not isinstance(client, str) or not client.strip() or client == audience
                        or profile["role"] == "auditor" and profile["tools"]
                        or profile["role"] == "reviewer" and set(profile["tools"]) != {"create_ticket"}):
                    raise ValueError("Invalid Keycloak client or role scope")
        self.binding = hashlib.sha256(
            json.dumps([issuer, audience, tenant]).encode()
        ).hexdigest()
        self.revision = hashlib.sha256(
            json.dumps(
                [
                    *([token_profile] if token_profile != 'standard' else []),
                    principals,
                    {k: hashlib.sha256(v).hexdigest() for k, v in keys.items()},
                ],
                sort_keys=True,
            ).encode()
        ).hexdigest()

    @classmethod
    def from_file(cls, path):
        p = Path(path)
        conf = json.loads(p.read_text(encoding="utf8"))
        conf["keys"] = {
            kid: (p.parent / name).read_bytes() for kid, name in conf["keys"].items()
        }
        return cls(**conf)

    def verify(self, encoded):
        jwt = self.jwt
        try:
            if not encoded.isascii() or not 1 <= len(encoded) <= 8192:
                raise ValueError
            keycloak = self.token_profile == "keycloak"
            h = jwt.get_unverified_header(encoded)
            if (
                set(h) != {"kid", "alg", "typ"}
                or h["typ"] != ("JWT" if keycloak else "at+jwt")
                or h["alg"] != "RS256"
            ):
                raise ValueError
            key = self.keys[h["kid"]]
            d = jwt.decode(
                encoded,
                key,
                algorithms=["RS256"],
                issuer=self.issuer,
                audience=self.audience,
                options={
                    "strict_aud": not keycloak,
                    "require": [
                        "iss",
                        "sub",
                        "aud",
                        "exp",
                        *(["typ", "azp"] if keycloak else ["nbf"]),
                        "iat",
                        "jti",
                        "tenant",
                    ],
                },
            )
            if (
                any(type(d[k]) is not int for k in ["iat", "nbf", "exp"] if k in d)
                or not 0 < d["exp"] - d["iat"] <= 3600
            ):
                raise ValueError
            if (d["tenant"] != self.tenant or not isinstance(d["jti"], str)
                    or not 1 <= len(d["jti"]) <= 256):
                raise ValueError
            profile = self.principals[d["sub"]]
            if keycloak:
                # Client roles can restrict a local mapping, never expand one.
                roles = d["resource_access"][self.audience]["roles"]
                if (d["typ"] != "Bearer" or d["azp"] != profile["client_id"]
                        or roles != [profile["role"]]):
                    raise ValueError
            return d, profile
        except (
            jwt.InvalidTokenError,
            KeyError,
            ValueError,
            TypeError,
            OverflowError,
            RecursionError,
        ):
            raise PermissionError("Invalid access token") from None

    def exchange(self, store, encoded):
        claims, profile = self.verify(encoded)
        if store.tenant != self.tenant or store.issuer is not self:
            raise PermissionError()
        actor = sign(store.key, "subject", self.issuer, claims["sub"])[:32]
        nonce = sign(store.key, "exchange", self.issuer, claims["jti"])
        secret = secrets.token_urlsafe(32)
        with store.tx() as c:
            now = store.clock()
            fence = c.execute("SELECT cutoff FROM recovery_epoch WHERE id=1").fetchone()
            if fence and claims["iat"] <= fence[0]:
                raise PermissionError()
            expires = min(now + 600, claims["exp"])
            if expires <= now:
                raise PermissionError()
            c.execute("DELETE FROM exchanges WHERE until_time<=?", (now,))
            if c.execute("SELECT 1 FROM exchanges WHERE nonce=?", (nonce,)).fetchone():
                raise PermissionError()
            store.charge(c, actor, "session")
            c.execute(
                "INSERT INTO exchanges VALUES(?,?,?,?)",
                (nonce, store.digest(secret), claims["exp"], self.revision),
            )
            store.save_grant(
                c, secret, actor, profile["role"], expires, profile["tools"]
            )
            store.record(
                c,
                actor,
                "session",
                "ALLOW",
                "signed access token exchanged",
                role=profile["role"],
            )
        return dict(token=secret, expires_at=expires, role=profile["role"])
