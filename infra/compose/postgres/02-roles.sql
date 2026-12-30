-- Roles that came after the first servers were made. The file before this one runs only on an empty
-- database, and migrations may not make roles. This one can run again and again: each update of a
-- server does, and so does `make migrate`.
SET client_min_messages = warning;
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'module_ai') THEN
    CREATE ROLE module_ai NOLOGIN;
  END IF;
END $$;
GRANT module_ai TO core_app;
