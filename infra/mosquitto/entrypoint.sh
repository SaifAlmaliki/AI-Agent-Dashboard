#!/bin/sh
# Builds the Mosquitto password file from the environment (infra/env/mosquitto.env), then starts the broker.
set -eu

for name in MOSQUITTO_USERNAME MOSQUITTO_PASSWORD; do
  eval "value=\${$name:-}"
  if [ -z "$value" ] || [ "$value" = "REPLACE_ME" ]; then
    echo "entrypoint.sh: $name is empty or still REPLACE_ME. Set it in infra/env/mosquitto.env." >&2
    exit 1
  fi
done

# The container filesystem survives a restart, and mosquitto_passwd -c refuses to overwrite the old file.
rm -f /mosquitto/passwd
mosquitto_passwd -b -c /mosquitto/passwd "$MOSQUITTO_USERNAME" "$MOSQUITTO_PASSWORD"
chown mosquitto:mosquitto /mosquitto/passwd
chmod 0600 /mosquitto/passwd

exec mosquitto -c /mosquitto/config/mosquitto.conf
