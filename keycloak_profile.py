"""Build an offline verification profile from operator-reviewed public realm keys."""
import argparse
import json
from pathlib import Path
import re
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from jwt.algorithms import RSAAlgorithm
from provider import unique


def provision(settings, jwks, output):
    if set(settings) != {"issuer","audience","tenant","principals"}:
        raise ValueError("Unexpected identity settings")
    keys = {}
    for item in jwks["keys"]:
        if not isinstance(item,dict):
            raise ValueError("Invalid key")
        if item.get("use") != "sig" or item.get("alg") != "RS256" or item.get("kty") != "RSA":
            continue
        kid = item["kid"]
        if (not re.fullmatch(r"[A-Za-z0-9_-]{1,160}",kid) or kid in keys
                or any(k in item for k in ("d","p","q","dp","dq","qi","oth"))):
            raise ValueError("Invalid or duplicate public key")
        public = RSAAlgorithm.from_jwk(json.dumps(item))
        if public.key_size < 2048:
            raise ValueError("Weak public key")
        keys[kid] = public.public_bytes(Encoding.PEM,PublicFormat.SubjectPublicKeyInfo)
    if not keys:
        raise ValueError("No RS256 signing keys")
    from identity import Issuer
    Issuer(**settings,keys=keys,token_profile="keycloak")
    output.mkdir(mode=0o700)
    names = {}
    for n,(kid,data) in enumerate(keys.items()):
        names[kid] = f"signer-{n}.pem"
        (output/names[kid]).write_bytes(data)
    profile = dict(settings, keys=names, token_profile="keycloak")
    path = output/"issuer.json"
    path.write_text(json.dumps(profile,indent=2),encoding="utf8")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("settings","jwks","output"):
        parser.add_argument(arg,type=Path)
    args = parser.parse_args()
    def read(path):
        return json.loads(path.read_text("utf-8-sig"),object_pairs_hook=unique)
    print(provision(read(args.settings),read(args.jwks),args.output))
