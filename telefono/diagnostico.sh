#!/data/data/com.termux/files/usr/bin/sh
# Diagnóstico del bot desde el teléfono. Entra al VPS por SSH y corre vps/diagnostico.py (lo manda por la
# conexión, así el VPS no necesita git pull). Usa VPS_SSH y la clave del túnel (ver tunel_vps.sh).
#   diagnostico.sh boton      pone la notificación fija con DIAGNÓSTICO y RASTREAR (lo llama alerta.sh).
#                             Para no verla más (el vigilante sigue): touch ~/.diag_sin_boton
#   diagnostico.sh ya         corre todas las etapas y muestra el resultado en una notificación
#   diagnostico.sh rastrear   pide nombre o número y muestra lo último que WAHA recibió de ese cliente
#   diagnostico.sh vigilar    chequeo callado (alerta.sh, cada 15 min): avisa solo si una etapa da ❌ en DOS vueltas
#                             seguidas, así un tropiezo de un momento no te despierta
DIR=/data/data/com.termux/files/home/bexo-scripts
PY="$DIR/vps/diagnostico.py"
VPS=$(grep '^VPS_SSH=' ~/.subir-ordenes.env 2>/dev/null | cut -d= -f2)
LOG=~/diagnostico.log

correr() {   # $@ = argumentos para diagnostico.py
  [ -n "$VPS" ] || { echo "❌ Falta VPS_SSH en ~/.subir-ordenes.env"; return 2; }
  # LogLevel=ERROR: sin avisos de SSH (p. ej. "post-quantum") que tapan el resultado en la notificación
  # 31/12: el VPS quedó colgado aceptando la conexión sin contestar, y el SSH esperaba para siempre (el vigilante
  # nunca avisaba). ServerAlive corta a los 30 s sin respuesta y timeout pone un techo de 150 s a todo.
  TO=''; command -v timeout >/dev/null 2>&1 && TO='timeout 150'
  OUT=$($TO ssh -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=10 -o ServerAliveCountMax=3 \
    -o StrictHostKeyChecking=accept-new -o LogLevel=ERROR "$VPS" python3 - "$@" < "$PY" 2>~/.diag_ssh_err)
  r=$?
  # 255 = no pudo entrar por SSH (o se cortó); 124 = pasaron 150 s sin terminar
  if [ $r -eq 255 ] || [ $r -eq 124 ]; then
    r=255
    echo "❌ Etapa 1: el VPS no contesta por SSH (¿colgado o apagado?). Restablecelo desde la consola de Google Cloud."
    head -3 ~/.diag_ssh_err
  fi
  echo "$OUT"
  return $r
}

# 30/12: corrido a mano en Termux no imprimía nada (el resultado iba solo a la notificación). Ahora también sale acá.
en_pantalla() {
  [ -t 1 ] || return 0
  echo "$SAL"
  [ -n "$SAL" ] || echo "❌ El diagnóstico no devolvió nada. Mirá ~/.diag_ssh_err"
}

mostrar() {   # $1 = id, $2 = título, $3 = texto (al expandir la notificación se ve completo)
  termux-notification --id "$1" --priority high --title "$2" --content "$3" \
    --button1 'DIAGNÓSTICO' --button1-action "sh $DIR/telefono/diagnostico.sh ya" \
    --button2 'RASTREAR CLIENTE' --button2-action "sh $DIR/telefono/diagnostico.sh rastrear"
}

case "${1:-ya}" in
  boton)
    if [ -f ~/.diag_sin_boton ]; then termux-notification-remove diag-boton; exit 0; fi
    termux-notification --id diag-boton --ongoing --priority low \
      --title 'Bot WhatsApp' --content '¿No llegó una pre-orden? Revisá dónde se cortó.' \
      --button1 'DIAGNÓSTICO' --button1-action "sh $DIR/telefono/diagnostico.sh ya" \
      --button2 'RASTREAR CLIENTE' --button2-action "sh $DIR/telefono/diagnostico.sh rastrear"
    ;;
  ya)
    termux-notification --id diag-resultado --title 'Diagnóstico' --content 'Revisando… (unos 30 s)'
    [ -t 1 ] && echo 'Revisando el bot… (unos 30 s)'
    SAL=$(correr)
    echo "$SAL" > ~/diagnostico_ultimo.txt
    { date '+%d/%m %H:%M ya'; echo "$SAL"; } >> "$LOG"
    mostrar diag-resultado 'Diagnóstico del bot' "$SAL"
    en_pantalla
    ;;
  rastrear)
    Q=$(termux-dialog text -t 'Rastrear cliente' -i 'Nombre o número' | python -c 'import json,re,sys; print(re.sub(r"[^\w ]", "", json.load(sys.stdin).get("text", "")).strip())')
    [ -n "$Q" ] || exit 0
    termux-notification --id diag-resultado --title "Rastreando $Q" --content 'Buscando en WAHA…'
    SAL=$(correr rastrear "$Q")
    echo "$SAL" > ~/diagnostico_ultimo.txt
    mostrar diag-resultado "Rastreo: $Q" "$SAL"
    en_pantalla
    ;;
  vigilar)
    SAL=$(correr vigilar)
    r=$?
    # Sin SSH: si el teléfono no tiene internet no es culpa del VPS, no avisar
    if [ $r -eq 255 ] && ! curl -s -m 8 -o /dev/null https://www.google.com; then exit 0; fi
    if [ -z "$SAL" ]; then rm -f ~/.diag_aviso ~/.diag_sospecha; exit 0; fi
    { date '+%d/%m %H:%M vigilar'; echo "$SAL"; } >> "$LOG"
    PRIMERA=$(echo "$SAL" | head -1)
    # Primera vuelta con ❌: solo se anota. Si a los 15 min sigue fallando, recién ahí avisa.
    if [ ! -f ~/.diag_sospecha ]; then echo "$PRIMERA" > ~/.diag_sospecha; exit 0; fi
    # No repetir el mismo aviso cada 15 min: solo si cambió
    [ "$PRIMERA" = "$(cat ~/.diag_aviso 2>/dev/null)" ] && exit 0
    echo "$PRIMERA" > ~/.diag_aviso
    echo "$SAL" > ~/diagnostico_ultimo.txt
    mostrar diag-resultado '⚠️ Bot: algo falla' "$SAL"
    ;;
esac
