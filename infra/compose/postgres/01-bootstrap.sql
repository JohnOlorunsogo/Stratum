-- Cluster-level setup. Development passwords only; hosted environments supply their own.
-- core_operator belongs to the operator console alone. core_owner runs migrations. core_app serves requests and can only act by taking a module role.
CREATE ROLE core_owner LOGIN PASSWORD 'dev_owner';
CREATE ROLE core_app   LOGIN PASSWORD 'dev_app' NOINHERIT;
CREATE ROLE core_relay LOGIN PASSWORD 'dev_relay' NOINHERIT;
CREATE ROLE core_operator LOGIN PASSWORD 'dev_operator';
CREATE ROLE openfga    LOGIN PASSWORD 'dev_openfga';
CREATE ROLE polis      LOGIN PASSWORD 'dev_polis';

CREATE ROLE module_identity      NOLOGIN;
CREATE ROLE module_work          NOLOGIN;
CREATE ROLE module_time_budget   NOLOGIN;
CREATE ROLE module_collaboration NOLOGIN;
CREATE ROLE module_file          NOLOGIN;
CREATE ROLE module_notification  NOLOGIN;
CREATE ROLE module_platform      NOLOGIN;

-- Deletes what belongs to closed organizations, and can do nothing else. Background takes it on
-- purpose, never by accident
CREATE ROLE core_eraser NOLOGIN;
GRANT core_eraser TO core_relay;

GRANT module_identity, module_work, module_time_budget, module_collaboration,
      module_file, module_notification, module_platform TO core_app;

CREATE DATABASE core      OWNER core_owner;
CREATE DATABASE core_test OWNER core_owner;
CREATE DATABASE openfga   OWNER openfga;
CREATE DATABASE polis     OWNER polis;
