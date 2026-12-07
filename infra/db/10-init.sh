#!/bin/sh
# First-start initialisation of the TimescaleDB container (runs once, on an empty data volume).
# Passwords come from the container environment (services/rca-service/.env), never from git.
# Creates one role and one database per application and shuts everyone else out:
#   twin  / twin_app  - the RCA twin (TimescaleDB + pgvector)
#   blyzk / blyzk_app - reserved for the Blyzk app database
set -eu

: "${TWIN_DB_PASSWORD:?TWIN_DB_PASSWORD is not set}"
: "${BLYZK_DB_PASSWORD:?BLYZK_DB_PASSWORD is not set}"

psql -v ON_ERROR_STOP=1 --username "${POSTGRES_USER:-postgres}" --dbname postgres \
  -v twin_pw="$TWIN_DB_PASSWORD" -v blyzk_pw="$BLYZK_DB_PASSWORD" <<'SQL'
CREATE ROLE twin_app LOGIN PASSWORD :'twin_pw';
CREATE ROLE blyzk_app LOGIN PASSWORD :'blyzk_pw';

CREATE DATABASE twin OWNER twin_app;
CREATE DATABASE blyzk OWNER blyzk_app;

REVOKE CONNECT ON DATABASE twin FROM PUBLIC;
REVOKE CONNECT ON DATABASE blyzk FROM PUBLIC;
GRANT CONNECT ON DATABASE twin TO twin_app;
GRANT CONNECT ON DATABASE blyzk TO blyzk_app;

\connect twin
CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE EXTENSION IF NOT EXISTS vector;
SQL
