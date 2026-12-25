import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import os
import production
from service import Store, create_app
import stage_api as stage
from fastapi.testclient import TestClient
from isolated_tests import configure
configure()


class StageTests(unittest.TestCase):
    def test_signed_workflow_and_reopen_sqlite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/"lab"
            stage.fixtures(root)
            runtime = root/"tg_runtime"
            with patch.dict(os.environ,
                            TRUSTGUARD_KEY_FILE=str(runtime/"ledger.key"),
                            TRUSTGUARD_PLANNER="local",TRUSTGUARD_ENGINE="native"):
                def app():
                    issuer = production.read_profile(runtime/"identity/issuer.json","staging")
                    store = Store(str(root/"check.db"),tenant="staging",issuer=issuer)
                    return production.protect(create_app(store),stage.HOST)
                def call(path,token=None,body=None,want=200,method=None):
                    headers = {"Authorization":"Bearer "+token} if token else {}
                    response = c.request(method or ("POST" if body is not None else "GET"),
                                         path,headers=headers,json=body)
                    self.assertEqual(response.status_code,want)
                    return response.json()
                with TestClient(app(),base_url="https://"+stage.HOST) as c:
                    self.assertTrue(call("/ready")["ready"])
                    state = stage.workflow(call,root)
                with TestClient(app(),base_url="https://"+stage.HOST) as c:
                    stage.confirm(call,state)

    def test_separate_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/"test"
            stage.fixtures(root)
            for role in ("tg_owner","tg_runtime"):
                folder = root/role
                self.assertFalse((folder/"issuer.pem").exists())
                self.assertEqual(json.loads((folder/"db.json").read_text())["user"],role)
                self.assertEqual((folder/"server.key").exists(),role=="tg_runtime")
                self.assertNotEqual((folder/"pg-ca.pem").read_bytes(),
                                    (root/"tg_runtime/server.crt").read_bytes())

    def test_certificates(self):
        import ssl
        with tempfile.TemporaryDirectory() as tmp:
            for host in (stage.HOST,stage.DB):
                folder=Path(tmp)/host
                folder.mkdir()
                stage.certificate(folder,host)
                ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                ctx.load_verify_locations(cafile=str(folder/"ca.pem"))
                server=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                server.load_cert_chain(folder/"server.crt",folder/"server.key")
                a,b,c,d=[ssl.MemoryBIO() for _ in range(4)]
                left=ctx.wrap_bio(a,b,server_hostname=host)
                right=server.wrap_bio(c,d,server_side=True)
                for _ in range(10):
                    for endpoint,source,target in [(left,b,c),(right,d,a)]:
                        try:
                            endpoint.do_handshake()
                        except ssl.SSLWantReadError:
                            pass
                        target.write(source.read())
                    if left.version() and right.version():
                        break
                self.assertTrue(left.version() and right.version())
                self.assertTrue(left.getpeercert())

    def test_unavailable_engine_stops_before_build(self):
        with patch.object(stage,"docker",side_effect=RuntimeError("No engine")) as call:
            with self.assertRaises(RuntimeError):
                stage.run({})
        self.assertEqual(call.call_count,1)

class BuildIdentityTests(unittest.TestCase):
    image = "sha256:"+"a"*64
    digest = "sha256:"+"b"*64

    def test_standard_build(self):
        self.assertEqual(stage.verify_image({"containerimage.digest":self.digest,
            "containerimage.config.digest":self.image},{"Id":self.image}),
            (self.digest,self.image))

    def test_missing_config_index(self):
        self.assertEqual(stage.verify_image({"containerimage.digest":self.digest},
            {"Id":self.image,"Descriptor":{"digest":self.digest}},self.digest),
            (self.digest,self.image))

    def test_nested_metadata(self):
        self.assertEqual(stage.verify_image({"containerimage.descriptor":{
            "digest":self.digest,"annotations":{"config.digest":self.image}}},
            {"Id":self.image}),(self.digest,self.image))

    def test_missing_manifest(self):
        self.assertEqual(stage.verify_image({"containerimage.config.digest":self.image},
            {"Id":self.image,"RepoDigests":["project@"+self.digest]}),
            (self.digest,self.image))

    def test_iid_and_local_descriptor(self):
        self.assertEqual(stage.verify_image({},{"Id":self.image,
            "Descriptor":{"digest":self.digest}},self.image),(self.digest,self.image))

    def test_reject_conflicts_and_missing_evidence(self):
        for meta,local,iid in [
            ({},{"Id":self.image},None),
            ({},{"Id":self.image},self.image),
            ({"containerimage.digest":self.digest},{"Id":self.image},None),
            ({"containerimage.config.digest":self.digest},{"Id":self.image},self.image),
            ({"containerimage.digest":self.digest},{"Id":self.image,
                "Descriptor":{"digest":self.image}},self.image),
            ({"containerimage.digest":"bad"},{"Id":self.image},self.image),
            ({"containerimage.digest":self.digest},{"Id":self.image},"sha256:"+"c"*64)]:
            with self.subTest(meta=meta,local=local,iid=iid):
                with self.assertRaises(RuntimeError):
                    stage.verify_image(meta,local,iid)
