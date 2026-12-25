# Keycloak access-token integration

## Verification status

Six profile tests and twelve existing identity tests passed locally with disposable signing keys. These tests exercised the protected FastAPI routes through TestClient. The [user-reported Windows run](evidence/release/windows-keycloak.json) also passed against a temporary Keycloak server. Three replay attempts were refused, one ticket was approved, and local revocation and ledger validation passed. This integration accepts OAuth access tokens and does not provide a browser login or attest that a human approved a ticket.

## Disposable live rehearsal

On Windows with Docker Desktop running in Linux mode, use the project directory and the Python environment created by Start-TrustGuard.cmd.

```powershell
.\Verify-Keycloak.cmd
```

On a Linux Docker runner, activate a Python 3.12 environment with requirements.txt and run `python keycloak_check.py`. The rehearsal downloads the pinned Keycloak test image if needed, imports a temporary realm and uses a randomly assigned loopback HTTPS port. Allow time for the first startup. No external identity account or real credential is required. The generated realm, certificates, client secrets, SQLite store and container are disposable. The image cache can remain. If forcibly interrupted, inspect Docker for the temporary container whose name begins with tgidentity.

The rehearsal obtains three client-credentials tokens over HTTPS and imports the realm's public signing keys. An in-process API client exchanges each token exactly once, verifies that replays fail, opens a support request, refuses agent and auditor approvals, accepts the reviewer, checks the ticket, revokes the reviewer session and verifies the ledger. The three identities are service accounts used for integration testing. Never treat an automated reviewer as evidence of human consent.

## Connect an existing realm

1. Register a dedicated resource audience and assign exactly one client role per authorized subject for that audience. The supported roles are agent, reviewer and auditor. Include the tenant as an administrator-controlled access-token claim. Use the immutable subject identifier, never an email address. The client that obtains a token must differ from the API audience.
2. Prepare a settings file using the following structure. Replace the placeholder subjects with the actual realm identifiers. Use separate interactive clients for human operators. Keep the settings outside source control.

```json
{
  "issuer": "https://id.example.org/realms/engineering",
  "audience": "trustguard-api",
  "tenant": "engineering",
  "principals": {
    "agent-subject": {"client_id":"worker","role":"agent","tools":["read_document","create_ticket"]},
    "reviewer-subject": {"client_id":"review-console","role":"reviewer","tools":["create_ticket"]},
    "auditor-subject": {"client_id":"audit-console","role":"auditor","tools":[]}
  }
}
```

3. From the configured [realm discovery document](https://www.keycloak.org/securing-apps/oidc-layers), verify the exact issuer and obtain the public JWKS over verified HTTPS from the approved realm. Check the key IDs against the operator's trusted source. Never use a URL supplied by a token. Use only reviewed public keys.
4. Run `python keycloak_profile.py settings.json jwks.json identity-next` to create a new directory. Review the resulting issuer.json and public key files. Mount this directory read-only and set TRUSTGUARD_ISSUER_FILE to its absolute issuer.json path. Match TRUSTGUARD_TENANT exactly. Follow [production prerequisites](PRODUCTION.md).
5. Send the signed access token as a Bearer credential to POST /sessions. Use the short-lived local token for subsequent requests. Do not log either token. DELETE /sessions/current revokes the local grant.

The Keycloak profile requires a JWT header with a known kid and RS256 signature, a Bearer payload type, an exact issuer and tenant, the API audience, an authorized client in azp and a single matching role under resource_access for the API. An nbf claim is validated when present. Tokens must have a subject, a unique token ID, issued-at and expiration timestamps and a lifetime of at most one hour. The default profile retains its original at+jwt header and required nbf.

## Operational limits

- Local grants last at most ten minutes and never exceed token expiry. Upstream logout is not synchronized with open grants. Use explicit local revocation. Automatic key refresh and back-channel logout remain open.
- Key import is manual. Changing the key set or the mapping invalidates previous grants on updated instances. Coordinate the rollout across all workers. Do not change the issuer or tenant of an existing store.
- Before public deployment, verify human authorization-code login with PKCE, role assignments, key rotation and logout with the actual identity provider. Rebuild the production image for this revision. The earlier Docker staging result covered different source code.

See [Keycloak server administration](https://www.keycloak.org/docs/latest/server_admin/) and [container import instructions](https://www.keycloak.org/server/containers).
