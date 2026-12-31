# Plan para volver a prender la bandeja central sin tumbar producción

Estado: **apagada** desde el 31/12/2026. No se instala nada de esto sin el OK de john.

## Qué pasó y cuánto margen hay

- 30/12: a las pocas horas de instalada (dos crons cada 15 min con `docker run`), los contenedores de la bandeja
  se trabaron desde las 21:07 (00:07 UTC). A las 21:18 se cortó WhatsApp hacia la planilla y el VPS dejó de contestar.
- Ese minuto (00:00 UTC, 21:00 en Argentina) ya estaba cargado: CyberCP corre ahí `IncBackups Daily`, `findBWUsage`,
  `hourlyCleanup` y `logrotate`. La bandeja también arrancaba a las :00.
- El VPS tiene 952 MB de swap: sin memoria no mata procesos, se pone lentísimo. Así se veía el cuelgue.
- **Margen real hoy, sin la bandeja:** con WAHA recién prendida, 208 MB libres y 117 MB de swap usada (31/12).
  Además corren CyberCP (MySQL, Postfix), el relay, la Brújula, el radar y Tailscale. **No alcanza para un
  contenedor de 50 a 100 MB cada 15 minutos.** Cualquier opción que levante procesos en este VPS queda descartada.

## Las dos formas

| | A. Webhook de WAHA directo a Supabase (**recomendada**) | B. Lectura espaciada o paginada (la de antes, con frenos) |
|---|---|---|
| Qué hace | WAHA manda cada mensaje una sola vez, al llegar, a la función `bandeja` (un segundo webhook, aparte del de la planilla) | Cada X minutos le pide a WAHA los chats y los mensajes |
| Carga en el VPS | Un POST chico por mensaje. Sin contenedores ni procesos nuevos | Un contenedor (~50 MB) por vuelta, y WAHA arma listas de hasta 1000 chats |
| Demora | Segundos | Hasta X minutos |
| Riesgo | Si Supabase tarda, WAHA reintenta ese webhook. El de la planilla es otro y no se toca | Igual que el 30/12 si se juntan vueltas, poca memoria o las tareas de CyberCP |
| Historial viejo | No lo trae (ya está importado hasta el 30/12 20:45) | Lo trae |

B solo sería aceptable corriendo **fuera** de este VPS (en otra máquina que llegue a WAHA), con paginado
(`limit` chico y pausa entre chats), sin pasar nunca por las :00 y con `--memory 100m`, `flock` y `timeout`.

**Telegram:** nunca en este VPS. Puede correr en el teléfono (Termux, cada 30 min) o en otra máquina.

## Pasos (de a uno, cada uno con el OK de john)

1. **Medir antes (2 días, sin la bandeja):** cada 5 min anotar `MemAvailable` y la swap en un log. Así se sabe el
   piso real, sobre todo a las 00:00 UTC (CyberCP). Si el piso baja de 150 MB, primero hay que liberar memoria:
   por ejemplo, revisar si hace falta el backup diario de CyberCP o MySQL.
2. **Aviso a john:** que el vigilante del teléfono (`diagnostico.sh vigilar`, cada 15 min) avise ⚠️ si
   `MemAvailable` baja de 150 MB, además del aviso de VPS caído (PR 248).
3. **WhatsApp (A):** la función `bandeja` acepta el formato del webhook de WAHA, con la clave en un encabezado. Se
   agrega el segundo webhook con un script que tenga `ver`, `aplicar` y `volver`, como `vps/webhook_tus_mensajes.py`.
   Mirar 24 h: memoria, que la planilla siga recibiendo en 7-8 s y que Supabase guarde lo nuevo.
4. **Apagado automático:** si `MemAvailable` baja de 120 MB dos veces seguidas, un cron liviano (sin docker, un `sh`
   que lee `/proc/meminfo`) saca el webhook de la bandeja y avisa por ntfy "apagué la bandeja: poca memoria".
5. **Telegram**, recién después de una semana estable, fuera del VPS.

## Volver atrás

- A: `python3 - volver < webhook_bandeja.py` saca solo el webhook de la bandeja. El de la planilla queda igual.
- B: comentar sus líneas en el cron (`sudo crontab -l | sed '/bandeja/s/^/#/' | sudo crontab -`).
