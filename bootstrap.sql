DO $setup$
DECLARE pw text := trim(pg_read_file('/run/secrets/app_password'));
BEGIN
  IF pw !~ '^[a-f0-9]{64}$' THEN RAISE EXCEPTION 'Invalid application password'; END IF;
  EXECUTE format('CREATE ROLE gateway LOGIN PASSWORD %L', pw);
END
$setup$;
CREATE SCHEMA gateway AUTHORIZATION gateway;
ALTER ROLE gateway SET search_path TO gateway;
