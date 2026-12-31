#!/data/data/com.termux/files/usr/bin/sh
# La bandeja central de Telegram, desde el teléfono (no desde el VPS de WAHA). La llama alerta.sh cada 15 min, pero
# corre como mucho una vez por hora, y cada vuelta lee solo lo nuevo desde la anterior (vps/bandeja/telegram_bandeja.py).
# Queda APAGADA mientras no exista ~/.bandeja-tg.env (TG_API_ID, TG_API_HASH, BANDEJA_URL, BANDEJA_TOKEN).
# La sesión de Telegram vive en ~/.bandeja/tg.session: es tu acceso a Telegram, nunca va al repo (es público).
# Una sola vez: pip install telethon
# Para apagarla: rm ~/.bandeja-tg.env      Log: ~/telegram_bandeja.log
ENV=~/.bandeja-tg.env
[ -f "$ENV" ] || exit 0
MARCA=~/.bandeja/ultima_vuelta
mkdir -p ~/.bandeja
[ -n "$(find "$MARCA" -mmin -55 2>/dev/null)" ] && exit 0     # ya corrió en la última hora
touch "$MARCA"
set -a
. "$ENV"
set +a
TG_SESION=~/.bandeja/tg DIAS=1 MAX=200 timeout 180 nice -n 10 \
  python ~/bexo-scripts/vps/bandeja/telegram_bandeja.py >> ~/telegram_bandeja.log 2>&1
tail -n 500 ~/telegram_bandeja.log > ~/.bandeja/log.tmp
mv ~/.bandeja/log.tmp ~/telegram_bandeja.log
