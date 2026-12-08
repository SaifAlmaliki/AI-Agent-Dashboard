#!/bin/sh
# First-start initialisation of the TimescaleDB container (runs once, on an empty data volume).
# Passwords come from the container environment (infra/env/db.env), never from git.
# apply-roles.sh validates them, then creates one database, "blyzk", and two login roles (roles.sql, grants.sql):
#   blyzk_owner  owns the database and its schemas; runs Alembic
#   blyzk_api    schemas twin and public - every backend program (no DDL, no alembic_version)
set -eu

sh /opt/blyzk-init/apply-roles.sh
