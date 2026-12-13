#!/bin/sh
# Backup giornaliero del database con pg_dump (formato custom, ripristinabile con pg_restore).
set -eu

KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
HOUR="${BACKUP_HOUR:-02}"

while true; do
  # Attende l'ora del backup (ora del container, impostata da TZ).
  until [ "$(date +%H)" = "$HOUR" ]; do sleep 300; done
  FILE="/backups/ftth-$(date +%Y%m%d-%H%M).dump"
  if pg_dump -h db -U ftth -d ftth -Fc -f "$FILE.tmp"; then
    mv "$FILE.tmp" "$FILE"
    echo "$(date -Iseconds) backup creato: $FILE"
    find /backups -name 'ftth-*.dump' -mtime +"$KEEP_DAYS" -delete
  else
    rm -f "$FILE.tmp"
    echo "$(date -Iseconds) ERRORE: backup non riuscito" >&2
  fi
  # Evita un secondo backup nella stessa ora.
  sleep 3600
done
