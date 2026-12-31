#!/bin/sh
# 31/12: la bandeja no puede dejar sin memoria a WAHA. Reescribe las dos líneas del cron de root (WhatsApp y Telegram):
#   - flock -n: si la corrida anterior sigue (WAHA lento), la nueva no arranca. Antes se podían apilar contenedores.
#   - solo corre si quedan más de 250 MB disponibles (MemAvailable). Si no, saltea esa vuelta y lo anota en el log.
#   - docker --memory 150m: el contenedor no puede pasar de 150 MB (sin swap extra). Si se pasa, muere él, no WAHA.
#   - timeout 600 y --name: una vuelta no dura más de 10 min; si quedó un contenedor colgado, se borra en la siguiente.
# Uso, en el VPS:  sudo sh cron_seguro.sh          (muestra cómo queda y lo aplica)
#                  sudo sh cron_seguro.sh ver      (solo muestra el cron actual)
# Las otras líneas del cron de root no se tocan.
set -e
B=/home/johnray000/bandeja
LOCK=/var/lock

if [ "$1" = "ver" ]; then crontab -l 2>/dev/null | grep bandeja || echo "(no hay líneas de la bandeja)"; exit 0; fi

HAY_MEM="awk '/MemAvailable/ {exit !(\$2 > 256000)}' /proc/meminfo"
WA="*/15 * * * * $HAY_MEM && flock -n $LOCK/bandeja_wa.lock sh -c 'docker rm -f bandeja_wa >/dev/null 2>&1; timeout 600 docker run --rm --name bandeja_wa --memory 150m --memory-swap 150m --network host --env-file $B/bandeja.env -e DIAS=1 -e MAX=100 -v $B:/app -w /app node:20-alpine node importar.mjs' >> $B/log.txt 2>&1 || echo \"\$(date '+\\%d/\\%m \\%H:\\%M') no corrió: poca memoria, la anterior sigue o falló\" >> $B/log.txt"
TG="7-59/15 * * * * $HAY_MEM && flock -n $LOCK/bandeja_tg.lock sh -c 'docker rm -f bandeja_tg >/dev/null 2>&1; timeout 600 docker run --rm --name bandeja_tg --memory 150m --memory-swap 150m --env-file $B/tg.env -e DIAS=1 -e MAX=100 -v $B:/app tg-bandeja' >> $B/log_tg.txt 2>&1 || echo \"\$(date '+\\%d/\\%m \\%H:\\%M') no corrió: poca memoria, la anterior sigue o falló\" >> $B/log_tg.txt"

NUEVO=$( (crontab -l 2>/dev/null | grep -v 'bandeja' || true); echo "$WA"; echo "$TG")
echo "$NUEVO" | crontab -
echo "Cron de la bandeja (queda así):"
crontab -l | grep bandeja
