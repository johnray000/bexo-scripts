# Bandeja central

> **APAGADA por ahora (31/12/2026).** El 30/12, a las pocas horas de instalarla, el VPS de WAHA se colgó (contenedores
> de la bandeja trabados desde las 21:07, WhatsApp cortado desde las 21:18). Sus líneas del cron de root quedaron
> comentadas. Se vuelve a prender solo siguiendo [PLAN_REACTIVAR.md](PLAN_REACTIVAR.md) y con el OK de john: las
> instrucciones de abajo son las de antes y **no** se deben volver a usar tal cual.

Junta los mensajes de WhatsApp y Telegram en la tabla `mensajes` de Supabase, para que Claude los barra y los
ordene en Mis frentes. Solo lee: no toca la configuración de WAHA ni manda nada.

Los archivos viven en `~/bandeja` de la VPS, con las claves en archivos `.env` que nunca se suben al repo.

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
