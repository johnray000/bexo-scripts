#!/bin/sh
# Mide la memoria del VPS cada 5 minutos (cron de root: /etc/cron.d/vigilar-memoria). Solo sh y /proc: no pesa nada.
#   sh vigilar_memoria.sh           una medición (la corre cron)
#   sh vigilar_memoria.sh resumen   lo medido, en pocas líneas: mínimo, promedio, la peor hora del día y los bajones
#
# - Anota la memoria disponible y la swap usada en /var/log/memoria-vps.log. Se queda con las últimas 4000 líneas
#   (unas 2 semanas, ~200 KB): no crece sin límite.
# - Etapa actual (31/12): SOLO MIDE. No toca WAHA ni ningún webhook.
# - Si en /etc/vigilar-memoria.env hay NTFY_TEMA=..., avisa una vez cuando la memoria baja de 120 MB dos vueltas
#   seguidas. Con APAGAR_BANDEJA=1 (etapa siguiente, con el OK de john) además saca el webhook de la bandeja.
#   Ese archivo nunca va al repo (es público).
# Instalar: el cron llama a este archivo desde ~/bexo-scripts (se actualiza con git pull).
#   echo '*/5 * * * * root sh /home/johnray000/bexo-scripts/vps/vigilar_memoria.sh' | sudo tee /etc/cron.d/vigilar-memoria
# Apagar: sudo rm /etc/cron.d/vigilar-memoria
LOG=/var/log/memoria-vps.log
MARCA=/var/tmp/memoria-baja
MINIMO_MB=120
USUARIO=johnray000
WEBHOOK=/home/$USUARIO/bexo-scripts/vps/webhook_bandeja.py
CONF=/etc/vigilar-memoria.env

if [ "$1" = "resumen" ]; then
  [ -f "$LOG" ] || { echo "Todavía no hay mediciones ($LOG no existe). ¿Está prendido cron?"; exit 1; }
  awk '
    /disponible=/ {
      split($0, a, "disponible="); d = a[2] + 0; split($0, b, "swap="); s = b[2] + 0
      n++; suma += d; if (n == 1) { desde = $1 " " $2 }; hasta = $1 " " $2
      if (n == 1 || d < min) { min = d; cuando = $1 " " $2 }
      if (s > smax) smax = s
      h = substr($2, 1, 2); hs[h] += d; hn[h]++; if (!(h in hm) || d < hm[h]) hm[h] = d
      if (d < 150) bajo150++
      if (d < 120) bajo120++
    }
    END {
      if (!n) { print "Sin mediciones todavía"; exit }
      printf "Mediciones: %d (de %s a %s UTC)\n", n, desde, hasta
      printf "Disponible: promedio %d MB, mínimo %d MB (%s UTC)\n", suma / n, min, cuando
      printf "Swap usada: máximo %d MB\n", smax
      printf "Por debajo de 150 MB: %d veces · de 120 MB: %d veces\n", bajo150, bajo120
      peor = ""; for (h in hm) if (peor == "" || hm[h] < hm[peor]) peor = h
      printf "Peor hora (UTC): %s:00, mínimo %d MB, promedio %d MB\n", peor, hm[peor], hs[peor] / hn[peor]
      printf "A las 00 UTC (21 hs Argentina, tareas de CyberCP): mínimo %d MB\n", ("00" in hm) ? hm["00"] : -1
    }' "$LOG"
  ls /etc/cron.d/vigilar-memoria > /dev/null 2>&1 && echo "Medición: prendida" || echo "Medición: apagada"
  exit 0
fi

disp=$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)
swap=$(awk '/SwapTotal/ {t=$2} /SwapFree/ {f=$2} END {print int((t-f)/1024)}' /proc/meminfo)
echo "$(date -u '+%Y-%m-%d %H:%M') disponible=${disp}MB swap=${swap}MB" >> "$LOG"
if [ "$(wc -l < "$LOG")" -gt 4000 ]; then tail -n 4000 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"; fi

if [ "$disp" -ge "$MINIMO_MB" ]; then rm -f "$MARCA"; exit 0; fi
if [ ! -f "$MARCA" ]; then echo 1 > "$MARCA"; exit 0; fi     # primera vuelta baja: solo se anota
[ "$(cat "$MARCA")" = "avisado" ] && exit 0                  # ya avisó en este bajón
echo avisado > "$MARCA"

TEMA=$(grep '^NTFY_TEMA=' "$CONF" 2>/dev/null | cut -d= -f2)
TEXTO="Al VPS le quedan ${disp} MB (swap ${swap} MB) hace 10 min. WhatsApp a la planilla puede ponerse lento."
if grep -q '^APAGAR_BANDEJA=1' "$CONF" 2>/dev/null; then
  salida=$(sudo -u "$USUARIO" -H python3 "$WEBHOOK" volver 2>&1 | tail -1)
  echo "$(date -u '+%Y-%m-%d %H:%M') poca memoria: bandeja -> $salida" >> "$LOG"
  TEXTO="$TEXTO Apagué la bandeja central (la planilla sigue igual)."
fi
[ -n "$TEMA" ] && curl -s -m 10 -H 'Title: VPS con poca memoria' -H 'Priority: high' -d "$TEXTO" \
  "https://ntfy.sh/$TEMA" > /dev/null
exit 0
