#!/bin/sh
# First-start initialisation of the TimescaleDB container (runs once, on an empty data volume).
# Passwords come from the container environment (infra/env/db.env), never from git.
# Creates one database, "blyzk", and three login roles (roles.sql, grants.sql):
#   blyzk_owner  owns the database and its schemas; runs Alembic
#   twin_app     schema twin  - the RCA service
#   blyzk_app    schema public - the Next.js app, until FastAPI is the only database client
set -eu

need() {
  eval "value=\${$1:-}"
  if [ -z "$value" ] || [ "$value" = "REPLACE_ME" ]; then
    echo "10-init.sh: $1 is empty or still REPLACE_ME. Set it in infra/env/db.env." >&2
    exit 1
  fi
}
url_safe() {
  eval "value=\${$1}"
  case "$value" in
    *[!A-Za-z0-9_-]*)
      echo "10-init.sh: $1 may only contain letters, digits, - and _ (it ends up in a URL)." >&2
      exit 1
      ;;
  esac
}

need POSTGRES_PASSWORD
for name in BLYZK_OWNER_PASSWORD TWIN_APP_PASSWORD BLYZK_APP_PASSWORD; do
  need "$name"
  url_safe "$name"
done

psql -v ON_ERROR_STOP=1 --username "${POSTGRES_USER:-postgres}" --dbname postgres \
  -v owner_pw="$BLYZK_OWNER_PASSWORD" -v twin_pw="$TWIN_APP_PASSWORD" -v app_pw="$BLYZK_APP_PASSWORD" <<'SQL'
SET blyzk.owner_password = :'owner_pw';
SET blyzk.twin_app_password = :'twin_pw';
SET blyzk.blyzk_app_password = :'app_pw';
\i /opt/blyzk-init/roles.sql

CREATE DATABASE blyzk OWNER blyzk_owner;
\connect blyzk
\i /opt/blyzk-init/grants.sql
SQL
