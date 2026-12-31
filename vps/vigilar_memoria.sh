#!/bin/sh
# Vigila la memoria del VPS cada 5 minutos (cron de root: /etc/cron.d/vigilar-memoria). Solo sh y /proc: no pesa nada.
#   - Anota la memoria disponible y la swap usada en /var/log/memoria-vps.log (se queda con las últimas 4000 líneas,
#     unas 2 semanas). Sirve para MEDIR ANTES de prender la bandeja y para ver qué pasa a las 00:00 UTC (CyberCP).
#   - Si la memoria disponible baja de 120 MB DOS vueltas seguidas, apaga la bandeja (saca su webhook de WAHA) y
#     avisa por ntfy. La bandeja no se vuelve a prender sola: eso es a mano, con el OK de john.
# Instalar (una sola vez, en el VPS):
#   sudo cp vigilar_memoria.sh /usr/local/bin/vigilar_memoria.sh
#   echo '*/5 * * * * root sh /usr/local/bin/vigilar_memoria.sh' | sudo tee /etc/cron.d/vigilar-memoria
# El tema de ntfy va en /etc/vigilar-memoria.env (NTFY_TEMA=...), nunca en el repo (es público).
# Desinstalar: sudo rm /etc/cron.d/vigilar-memoria
LOG=/var/log/memoria-vps.log
MARCA=/var/tmp/memoria-baja
MINIMO_MB=120
USUARIO=johnray000                                   # el que tiene ~/waha.env y ~/bandeja/bandeja.env
WEBHOOK=/home/$USUARIO/bexo-scripts/vps/webhook_bandeja.py

disp=$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)
swap=$(awk '/SwapTotal/ {t=$2} /SwapFree/ {f=$2} END {print int((t-f)/1024)}' /proc/meminfo)
echo "$(date -u '+%Y-%m-%d %H:%M') disponible=${disp}MB swap=${swap}MB" >> "$LOG"
tail -n 4000 "$LOG" > "$LOG.tmp" 2>/dev/null && mv "$LOG.tmp" "$LOG"

if [ "$disp" -ge "$MINIMO_MB" ]; then rm -f "$MARCA"; exit 0; fi
if [ ! -f "$MARCA" ]; then touch "$MARCA"; exit 0; fi     # primera vuelta baja: solo se anota

# Segunda vuelta seguida con poca memoria: se apaga la bandeja (si estaba prendida)
salida=$(sudo -u "$USUARIO" -H python3 "$WEBHOOK" volver 2>&1 | tail -1)
echo "$(date -u '+%Y-%m-%d %H:%M') poca memoria: bandeja -> $salida" >> "$LOG"
case "$salida" in *"no cambio nada"*) exit 0 ;; esac     # ya estaba apagada: no avisar de nuevo
TEMA=$(grep '^NTFY_TEMA=' /etc/vigilar-memoria.env 2>/dev/null | cut -d= -f2)
[ -n "$TEMA" ] && curl -s -m 10 -H 'Title: Apagué la bandeja central' -H 'Priority: high' \
  -d "Al VPS le quedan ${disp} MB (swap ${swap} MB). WhatsApp a la planilla sigue igual. Para prenderla de nuevo, avisale a Claude." \
  "https://ntfy.sh/$TEMA" > /dev/null
