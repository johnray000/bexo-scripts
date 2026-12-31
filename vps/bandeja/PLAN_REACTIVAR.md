# Volver a prender la bandeja central sin cargar el VPS

Estado: **apagada** (31/12/2026). Todo lo de abajo está listo en el repo, pero no se prende nada en el VPS ni se
cambia WAHA sin el OK de john.

## Cómo funciona la central (en corto)

- **Qué guarda:** cada mensaje (WhatsApp y Telegram) es una fila en la tabla `mensajes` de Supabase: fuente, chat,
  nombre, si es tuyo, texto, si trae foto y hora. Sin imágenes. Repetidos no: la función `bandeja` hace upsert por id.
- **Cómo llega:** hasta el 30/12, dos crons cada 15 min en el VPS (`importar.mjs` y `telegram_bandeja.py`) releían
  el último día entero de todos los chats y se lo mandaban a la función.
- **Categorías:** no las pone la base (no hay triggers ni tareas en Supabase). Las pone Claude en una sesión: lee los
  mensajes sin categoría (`categoria is null`) y corre un `UPDATE … CASE chat_nombre …`. **Ese es el único paso que
  gasta tokens:** cada barrido relee textos. Mejora para después: una tabla `chat → categoría` y un trigger que la
  aplique solo, así Claude lee únicamente los chats nuevos.

## Qué fue pesado el 30/12

Lo pesado no fue escribir en Supabase (un POST chico), sino **releer**: cada vuelta levantaba un contenedor
(~50 MB node, ~70 MB python con telethon) y le pedía a WAHA hasta 1000 chats con sus mensajes. Eso se juntó con las
tareas de CyberCP a las 00:00 UTC (21:00 en Argentina) en un VPS que, sin la central, queda con ~208 MB libres y
117 MB de swap usada. Con swap, sin memoria el VPS no mata procesos: se pone lentísimo, como se vio.

## Las ideas de john, evaluadas

| Opción | Carga en el VPS | Demora | Veredicto |
|---|---|---|---|
| Cada hora (en vez de 15 min) | La misma relectura, 4 veces menos seguido. Cada vuelta igual levanta un contenedor y relee | 1 h | Mejor que antes, pero el pico es el mismo: con 208 MB libres, una vuelta en mal momento repite el 30/12 |
| Hoja de Drive en el medio | No alivia nada: lo pesado es leer de WAHA, no escribir en Supabase. Suma un paso más y otra cosa que puede fallar | Más | No conviene |
| **Webhook de WAHA directo a Supabase** | Ninguna relectura ni contenedor. WAHA manda cada mensaje una vez, al llegar (un POST chico) | Segundos | **Recomendado para WhatsApp** |
| Telegram cada hora **desde el teléfono**, leyendo solo lo nuevo | Cero en el VPS | 1 h | **Recomendado para Telegram** |

## Lo que dice la documentación de WAHA (y el repo)

- La sesión acepta **varios webhooks** (`config.webhooks` es una lista), cada uno con sus `events`, sus
  `customHeaders` (por ahí va `x-bandeja-token`) y sus `retries` (`policy`, `delaySeconds`, `attempts`).
- Reintentos: por defecto 15 cada 2 s y después descarta el evento. Corren adentro de WAHA y no frenan los envíos
  siguientes. Para la bandeja se configuran **3 cada 10 s**: si Supabase no contesta, WAHA no acumula nada, y lo
  perdido se recupera después. El webhook de la planilla es otra entrada de la lista y no se toca.
- **Guardar la config reinicia la sesión unos segundos** (ya pasó con `webhook_tus_mensajes.py`): hacerlo en un rato
  tranquilo, no a las 21:00.
- La función `bandeja` ya acepta el formato del webhook. Lo único propuesto, sin desplegar, es leer el nombre del chat
  como lo manda GOWS (`funcion_bandeja.ts`). Los avisos de GitHub (función `repos`) no se tocan.

## Qué hay en el repo (rama `vps-sin-cuelgues`)

| Archivo | Qué hace |
|---|---|
| `vps/webhook_bandeja.py` | `ver` / `aplicar` / `volver`: agrega o saca **solo** el webhook de la bandeja |
| `vps/vigilar_memoria.sh` | Cron de 5 min, solo sh: anota memoria y swap (**medir antes**) y `resumen` lo muestra en pocas líneas. Con `APAGAR_BANDEJA=1` en `/etc/vigilar-memoria.env` (etapa siguiente) saca el webhook de la bandeja si baja de 120 MB dos veces seguidas |
| `vps/bandeja/recuperar_whatsapp.py` | Pasa lo que falta desde una fecha: de a 20 chats, 1 s entre chat y chat, no arranca con menos de 250 MB |
| `vps/bandeja/telegram_bandeja.py` | Ahora lee solo desde la vuelta anterior (o desde `DESDE=`) |
| `telefono/telegram_bandeja.sh` | Telegram una vez por hora desde el teléfono. Apagado mientras no exista `~/.bandeja-tg.env` |
| `vps/bandeja/funcion_bandeja.ts` | La función con el cambio del nombre (sin desplegar) |
| `telefono/diagnostico.sh` | El aviso de VPS caído (el SSH ya no se queda esperando) |

## Pasos, de a uno, cada uno con el OK de john

1. **Medir (2 días, en curso desde el 31/12):** `vigilar_memoria.sh` solo mide (instrucciones en su encabezado).
   Se lee con `sh ~/bexo-scripts/vps/vigilar_memoria.sh resumen`, sobre todo la línea de las 00 UTC. Si el piso baja de 150 MB, antes de seguir hay que liberar
   memoria (por ejemplo, el backup diario de CyberCP o MySQL, si no se usan).
2. **WhatsApp:** `ssh <vps> python3 - aplicar < ~/bexo-scripts/vps/webhook_bandeja.py` a una hora tranquila. Mirar
   24 h: la planilla sigue recibiendo en 7-8 s, la memoria no baja y Supabase guarda lo nuevo.
3. **Recuperar el hueco de WhatsApp** (desde el 30/12 20:45), una vez y a una hora tranquila:
   `ssh <vps> python3 - "2026-12-30 20:45" < ~/bexo-scripts/vps/bandeja/recuperar_whatsapp.py`
   (con `ver` al final, primero cuenta sin mandar nada).
4. **Telegram en el teléfono:** `pip install telethon`, copiar `~/bandeja/tg.session` del VPS a
   `~/.bandeja/tg.session` y crear `~/.bandeja-tg.env`. La primera vuelta con `DESDE="2026-12-30 21:21"` recupera el
   hueco. Después corre sola, una vez por hora. Borrar la sesión del VPS una vez que ande en el teléfono.
5. **Aviso a john:** el vigilante del teléfono ya avisa con menos de 120 MB (etapa 1 del diagnóstico) y ahora también
   si el VPS no contesta. El apagado automático avisa por ntfy.

## Volver atrás

- WhatsApp: `ssh <vps> python3 - volver < ~/bexo-scripts/vps/webhook_bandeja.py` (la planilla queda igual).
- Telegram: `rm ~/.bandeja-tg.env` en el teléfono.
- Medición: `sudo rm /etc/cron.d/vigilar-memoria`.
- Los crons viejos de la bandeja quedan comentados en el cron de root: **no se vuelven a usar**.
