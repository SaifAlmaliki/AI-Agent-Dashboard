#!/bin/sh
# Validates the passwords, creates or refreshes the login roles, creates the database "blyzk" when it is
# missing and applies the grants (roles.sql, grants.sql).
# Called by 10-init.sh on the first start, and by hand on an existing volume (README, "Adopt the new login"):
#   docker compose exec db sh /opt/blyzk-init/apply-roles.sh
# Passwords come from the container environment (infra/env/db.env), never from git. Safe to run again.
set -eu

need() {
  eval "value=\${$1:-}"
  if [ -z "$value" ] || [ "$value" = "REPLACE_ME" ]; then
    echo "apply-roles.sh: $1 is empty or still REPLACE_ME. Set it in infra/env/db.env." >&2
    exit 1
  fi
}
url_safe() {
  eval "value=\${$1}"
  case "$value" in
    *[!A-Za-z0-9_-]*)
      echo "apply-roles.sh: $1 may only contain letters, digits, - and _ (it ends up in a URL)." >&2
      exit 1
      ;;
  esac
}

need POSTGRES_PASSWORD
for name in BLYZK_OWNER_PASSWORD BLYZK_API_PASSWORD; do
  need "$name"
  url_safe "$name"
done

psql -v ON_ERROR_STOP=1 --username "${POSTGRES_USER:-postgres}" --dbname postgres \
  -v owner_pw="$BLYZK_OWNER_PASSWORD" -v api_pw="$BLYZK_API_PASSWORD" <<'SQL'
SET blyzk.owner_password = :'owner_pw';
SET blyzk.api_password = :'api_pw';
\i /opt/blyzk-init/roles.sql

SELECT 'CREATE DATABASE blyzk OWNER blyzk_owner'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'blyzk')
\gexec
SQL

psql -v ON_ERROR_STOP=1 --username "${POSTGRES_USER:-postgres}" --dbname blyzk \
  -f /opt/blyzk-init/grants.sql
