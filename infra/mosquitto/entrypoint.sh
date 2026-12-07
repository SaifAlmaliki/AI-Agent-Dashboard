#!/bin/sh
# Builds the Mosquitto password file from the environment, then starts the broker.
set -eu

: "${MOSQUITTO_USERNAME:?MOSQUITTO_USERNAME is not set}"
: "${MOSQUITTO_PASSWORD:?MOSQUITTO_PASSWORD is not set}"

mosquitto_passwd -b -c /mosquitto/passwd "$MOSQUITTO_USERNAME" "$MOSQUITTO_PASSWORD"
chown mosquitto:mosquitto /mosquitto/passwd
chmod 0600 /mosquitto/passwd

exec mosquitto -c /mosquitto/config/mosquitto.conf
