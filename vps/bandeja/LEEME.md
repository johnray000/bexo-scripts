# Bandeja central

Junta los mensajes de WhatsApp y Telegram en la tabla `mensajes` de Supabase, para que Claude los barra y los
ordene en Mis frentes. Solo lee: no toca la configuración de WAHA ni manda nada.

Los archivos viven en `~/bandeja` de la VPS, con las claves en archivos `.env` que nunca se suben al repo.

## Para que no deje sin memoria a WAHA (31/12)

El cron se instala con `sudo sh ~/bexo-scripts/vps/bandeja/cron_seguro.sh` (o bajándolo del repo). Cada vuelta corre
solo si quedan más de 250 MB libres, nunca dos a la vez, con un techo de 150 MB por contenedor y 10 min por vuelta.
Las vueltas salteadas quedan anotadas en `log.txt` / `log_tg.txt`. Las líneas de abajo son las de antes, sin esos frenos.

## WhatsApp (`importar.mjs`)

Lee los chats de WAHA por su API y los manda a la función `bandeja` de Supabase.

Variables (en `~/bandeja/bandeja.env`): `WAHA_URL`, `WAHA_SESSION`, `WAHA_API_KEY`, `BANDEJA_URL`,
`BANDEJA_TOKEN`, `DIAS`, `MAX`.

Cron de root, cada 15 minutos:

```
*/15 * * * * docker run --rm --network host --env-file /home/johnray000/bandeja/bandeja.env -e DIAS=1 -e MAX=100 -v /home/johnray000/bandeja:/app -w /app node:20-alpine node importar.mjs >> /home/johnray000/bandeja/log.txt 2>&1
```

## Telegram (`telegram_bandeja.py`)

Lee tu cuenta personal de Telegram con Telethon (chats y grupos, no canales) y la manda a la misma función.
La sesión queda en `~/bandeja/tg.session`, que es como tu contraseña: nunca va al repo.

Variables (en `~/bandeja/tg.env`): `TG_API_ID`, `TG_API_HASH`, `BANDEJA_URL`, `BANDEJA_TOKEN`, `DIAS`, `MAX`.

Imagen, una sola vez: `sudo docker build -t tg-bandeja -f Dockerfile.tg .` dentro de `~/bandeja`.

Cron de root, a los minutos 7, 22, 37 y 52 para no coincidir con WhatsApp:

```
7-59/15 * * * * docker run --rm --env-file /home/johnray000/bandeja/tg.env -e DIAS=1 -e MAX=100 -v /home/johnray000/bandeja:/app tg-bandeja >> /home/johnray000/bandeja/log_tg.txt 2>&1
```
