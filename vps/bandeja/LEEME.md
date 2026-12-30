# Bandeja central

Junta los mensajes de WhatsApp y Telegram en la tabla `mensajes` de Supabase, para que Claude los barra y los
ordene en Mis frentes. Solo lee: no toca la configuración de WAHA ni manda nada.

Los archivos viven en `~/bandeja` de la VPS, con las claves en archivos `.env` que nunca se suben al repo.

## WhatsApp (`importar_whatsapp.mjs`)

Lee los chats de WAHA por su API y los manda a la función `bandeja` de Supabase.

Variables (en `~/bandeja/bandeja.env`): `WAHA_URL`, `WAHA_SESSION`, `WAHA_API_KEY`, `BANDEJA_URL`,
`BANDEJA_TOKEN`, `DIAS`, `MAX`.

Cron de root, cada 15 minutos:

```
*/15 * * * * docker run --rm --network host --env-file /home/johnray000/bandeja/bandeja.env -e DIAS=1 -e MAX=100 -v /home/johnray000/bandeja:/app -w /app node:20-alpine node importar.mjs >> /home/johnray000/bandeja/log.txt 2>&1
```
