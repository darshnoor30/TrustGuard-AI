-- Run as the schema owner after migration. Use a dedicated database.
BEGIN;
REVOKE ALL ON SCHEMA gateway FROM PUBLIC, tg_runtime;
REVOKE ALL ON ALL TABLES IN SCHEMA gateway FROM PUBLIC, tg_runtime;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA gateway FROM PUBLIC, tg_runtime;
GRANT USAGE ON SCHEMA gateway TO tg_runtime;
SET LOCAL search_path = gateway;
GRANT SELECT ON tg_schema, auth_profile, workspace, legacy_tags, recovery_epoch TO tg_runtime;
GRANT SELECT, INSERT ON restrictions, tickets, results, audit, approvals, grants, runs TO tg_runtime;
GRANT UPDATE (used) ON approvals TO tg_runtime;
GRANT UPDATE (revoked) ON grants TO tg_runtime;
GRANT UPDATE (outcome,aid) ON runs TO tg_runtime;
GRANT SELECT, INSERT, UPDATE ON counters, journal TO tg_runtime;
GRANT SELECT, INSERT, DELETE ON exchanges, seals TO tg_runtime;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA gateway TO tg_runtime;
COMMIT;
