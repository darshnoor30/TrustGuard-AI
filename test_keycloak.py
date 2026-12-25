"""Keycloak-shaped tokens signed with disposable local keys. No live IdP."""
import json
import os
from pathlib import Path
import secrets
import tempfile
import time
import unittest
from unittest.mock import patch
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm
from keycloak_check import API, TENANT, realm, workflow
from keycloak_profile import provision
from production import read_profile
from service import Store


class KeycloakTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537,key_size=2048)
        cls.other = rsa.generate_private_key(public_exponent=65537,key_size=2048)
        cls.jwk = dict(json.loads(RSAAlgorithm.to_jwk(cls.key.public_key())),
                       kid="test",use="sig",alg="RS256")

    def setUp(self):
        env = patch.dict(os.environ,TRUSTGUARD_KEY_FILE="",TRUSTGUARD_ENGINE="native",
                         TRUSTGUARD_PLANNER="local")
        env.start()
        self.addCleanup(env.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config, subjects = realm()
        self.subjects = {p["role"]:sub for sub,p in subjects.items()}
        self.settings = dict(issuer="https://id.example.test/realms/trustguard",audience=API,
                             tenant=TENANT,principals=subjects)
        path = provision(self.settings,{"keys":[self.jwk]},self.root/"identity")
        self.auth = read_profile(path,TENANT)

    def token(self,role="agent",key=None,**changes):
        now = int(time.time())
        claims = dict(iss=self.settings["issuer"],iat=now,exp=now+300,sub=self.subjects[role],
                      tenant=TENANT,jti=secrets.token_hex(16),typ="Bearer",azp="tg-"+role,
                      aud=[API,"account"],resource_access={API:{"roles":[role]}})
        return jwt.encode(claims | changes,key or self.key,algorithm="RS256",headers={"kid":"test"})

    def test_api_roles_and_replay(self):
        workflow(self.root,self.auth,{role:self.token(role) for role in self.subjects})

    def test_rejected_claims(self):
        for changes in [dict(typ="ID"),dict(typ="Refresh"),dict(azp="tg-reviewer"),
                        dict(aud=["account"]),dict(tenant="other"),dict(sub="unmapped"),
                        dict(iss="https://other.example.test"),dict(exp=1),dict(jti=""),
                        dict(nbf=int(time.time())+50),dict(key=self.other),
                        dict(resource_access={}),dict(resource_access={API:{"roles":["reviewer"]}}),
                        dict(resource_access={API:{"roles":["agent","reviewer"]}})]:
            with self.subTest(fields=list(changes)),self.assertRaises(PermissionError):
                self.auth.verify(self.token(**changes))

    def test_local_authority(self):
        _,profile = self.auth.verify(self.token("auditor",tools=["create_ticket"],aud=API))
        self.assertEqual(profile["tools"],[])

    def test_key_change_invalidates_grants(self):
        path = str(self.root/"gateway.db")
        db = Store(path,tenant=TENANT,issuer=self.auth)
        token = self.auth.exchange(db,self.token("reviewer"))["token"]
        self.assertEqual(db.pending(token),[])
        other = dict(json.loads(RSAAlgorithm.to_jwk(self.other.public_key())),kid="next",use="sig",alg="RS256")
        updated = provision(self.settings,{"keys":[self.jwk,other]},self.root/"next")
        new = Store(path,tenant=TENANT,issuer=read_profile(updated,TENANT))
        with self.assertRaises(PermissionError):
            new.pending(token)

    def test_invalid_jwks(self):
        for keys in [[],[self.jwk,self.jwk],[dict(self.jwk,d="private")],
                     [dict(self.jwk,kid="../path")],[dict(self.jwk,use="enc")]]:
            with self.assertRaises(ValueError):
                provision(self.settings,{"keys":keys},self.root/"bad")

    def test_client_mapping_required(self):
        del self.settings["principals"][self.subjects["agent"]]["client_id"]
        with self.assertRaises(ValueError):
            provision(self.settings,{"keys":[self.jwk]},self.root/"bad")
