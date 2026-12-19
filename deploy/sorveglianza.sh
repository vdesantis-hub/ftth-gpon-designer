#!/bin/sh
# Riavvia i servizi dell'app che il controllo di salute di Docker segna come bloccati ("unhealthy").
# Docker da solo riavvia un servizio che si chiude, ma non uno che resta acceso senza rispondere.
CHECK_SECONDS="${CHECK_SECONDS:-30}"
echo "Sorveglianza attiva: controllo ogni ${CHECK_SECONDS} s"
while true; do
  for id in $(docker ps -q --filter "label=ftth.sorveglianza=true" --filter "health=unhealthy"); do
    name=$(docker inspect -f '{{.Name}}' "$id" | sed 's#^/##')
    echo "$(date '+%Y-%m-%d %H:%M:%S') ${name} non risponde: riavvio"
    docker restart -t 30 "$id" >/dev/null || echo "Riavvio di ${name} non riuscito"
  done
  sleep "$CHECK_SECONDS"
done
