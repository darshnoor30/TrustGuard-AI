"""Disposable Keycloak client-credentials rehearsal. No existing realm is modified."""
from contextlib import contextmanager
import http.client
import json
from pathlib import Path
import secrets
import ssl
import subprocess
import tempfile
import time
from urllib.parse import urlencode
from uuid import uuid4

from fastapi.testclient import TestClient
from keycloak_profile import provision
from production import read_profile, protect
from service import Store, create_app
from stage_api import certificate, HOST

API = "trustguard-api"
TENANT = "staging"
SCOPES = {"agent":["read_document","create_ticket"],"reviewer":["create_ticket"],"auditor":[]}


def realm():
    data = dict(realm="trustguard", enabled=True, sslRequired="all", accessTokenLifespan=300,
                roles={"client":{API:[{"name":role} for role in SCOPES]}},
                clients=[dict(clientId=API,enabled=True,bearerOnly=True,protocol="openid-connect")],
                users=[])
    principals = {}
    for role, tools in SCOPES.items():
        name = "tg-"+role
        subject = str(uuid4())
        principals[subject] = dict(client_id=name,role=role,tools=tools)
        data["clients"].append(dict(clientId=name,secret=secrets.token_hex(32),
            enabled=True,serviceAccountsEnabled=True,standardFlowEnabled=False,
            publicClient=False,directAccessGrantsEnabled=False,protocol="openid-connect",
            defaultClientScopes=["basic","roles"],fullScopeAllowed=True,
            protocolMappers=[
                dict(name="tenant",protocol="openid-connect",protocolMapper="oidc-hardcoded-claim-mapper",
                     config={"claim.name":"tenant","claim.value":TENANT,
                             "jsonType.label":"String","access.token.claim":"true","id.token.claim":"false"}),
                dict(name="audience",protocol="openid-connect",protocolMapper="oidc-audience-mapper",
                     config={"included.client.audience":API,"access.token.claim":"true","id.token.claim":"false"})]))
        data["users"].append(dict(id=subject,username="service-account-"+name,enabled=True,
                                  serviceAccountClientId=name,clientRoles={API:[role]}))
    return data,principals


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def workflow(root, issuer, tokens):
    store = Store(str(root/"test.db"),tenant=TENANT,issuer=issuer)
    with TestClient(protect(create_app(store),HOST),base_url="https://"+HOST) as client:
        def call(path, token, body=None, expected=200, method="POST"):
            resp = client.request(method,path,json=body,headers={"Authorization":"Bearer "+token})
            check(resp.status_code == expected, f"{path} expected {expected}, received {resp.status_code}")
            return resp.json()
        grants = {}
        for role,token in tokens.items():
            session = call("/sessions",token,{})
            check(session["role"] == role, "Role mismatch")
            grants[role] = session["token"]
            call("/sessions",token,{},403)
        a,r,u = (grants[k] for k in ("agent","reviewer","auditor"))
        result = call("/agent/runs",a,dict(request_id=secrets.token_hex(16),
                      goal="Create a support ticket",authorized_intent="support"))
        check(result["status"]=="pending","Missing review")
        queue = call("/pending",r,method="GET")
        check(len(queue)==1,"Wrong review count")
        approval = {"approval_id":queue[0]["id"]}
        for other in (a,u):
            call("/approvals",other,approval,403)
        check(call("/approvals",r,approval)["decision"]=="ALLOW","Approval failed")
        check(len(call("/tickets",u,method="GET"))==1,"Missing ticket")
        call("/sessions/current",r,method="DELETE")
        call("/pending",r,expected=403,method="GET")
        check(call("/audit",u,method="GET")["chain_valid"],"Invalid ledger")


def docker(*args):
    result = subprocess.run(["docker",*args],capture_output=True,text=True,timeout=600)
    check(result.returncode==0,"Docker "+args[0]+" failed")
    return result.stdout.strip()


@contextmanager
def instance(root, config):
    folder = root/"realm"
    folder.mkdir()
    certificate(folder,HOST)
    (folder/"trustguard-realm.json").write_text(json.dumps(config),encoding="utf8")
    name = "tgidentity"+secrets.token_hex(8)
    cid = docker("run","-d","--name",name,"-p","127.0.0.1::8443",
                 "--mount",f"type=bind,source={folder},target=/opt/keycloak/data/import,readonly",
                 "quay.io/keycloak/keycloak:26.4.7","start-dev","--import-realm","--http-enabled=false",
                 "--https-certificate-file=/opt/keycloak/data/import/server.crt",
                 "--https-certificate-key-file=/opt/keycloak/data/import/server.key")
    try:
        port = int(docker("port",cid,"8443/tcp").rsplit(":",1)[1])
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_verify_locations(cafile=str(folder/"ca.pem"))
        def request(path, form=None):
            conn = http.client.HTTPSConnection("127.0.0.1",port,context=context,timeout=8)
            try:
                conn.request("POST" if form else "GET","/realms/trustguard/"+path,
                             urlencode(form) if form else None,
                             {"Content-Type":"application/x-www-form-urlencoded"})
                response = conn.getresponse()
                check(response.status==200,f"Keycloak {path} returned {response.status}")
                return json.loads(response.read())
            finally:
                conn.close()
        for _ in range(90):
            try:
                discovery = request(".well-known/openid-configuration")
                break
            except ssl.SSLCertVerificationError:
                raise
            except (OSError,http.client.HTTPException,RuntimeError):
                time.sleep(1)
        else:
            raise RuntimeError("Realm did not become ready")
        issuer = f"https://127.0.0.1:{port}/realms/trustguard"
        check(discovery["issuer"]==issuer,"Discovery issuer mismatch")
        yield issuer,request
    finally:
        docker("rm","-fv",cid)


def main():
    import os
    from unittest.mock import patch
    config,subjects = realm()
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,TRUSTGUARD_KEY_FILE="",
            TRUSTGUARD_ENGINE="native",TRUSTGUARD_PLANNER="local"):
        root = Path(tmp)
        with instance(root,config) as (issuer,request):
            settings = dict(issuer=issuer,audience=API,tenant=TENANT,principals=subjects)
            path = provision(settings,request("protocol/openid-connect/certs"),root/"identity")
            auth = read_profile(path,TENANT)
            tokens = {}
            for app in config["clients"][1:]:
                name = app["clientId"]
                response = request("protocol/openid-connect/token",dict(grant_type="client_credentials",
                                   client_id=name,client_secret=app["secret"]))
                tokens[name[3:]] = response["access_token"]
            workflow(root,auth,tokens)
    print("Keycloak service accounts passed, 3 replay refusals, 1 approved ticket, revocation and audit verified")


if __name__=="__main__":
    main()
