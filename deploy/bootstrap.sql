-- Run once as administrator on a fresh, dedicated database.
-- Supply role passwords separately through your secret manager.
BEGIN;
CREATE ROLE tg_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
CREATE ROLE tg_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
CREATE SCHEMA gateway AUTHORIZATION tg_owner;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON SCHEMA gateway FROM PUBLIC;
COMMIT;
