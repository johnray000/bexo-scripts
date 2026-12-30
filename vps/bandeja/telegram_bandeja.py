# Lee tu cuenta personal de Telegram y guarda los mensajes en la tabla mensajes de Supabase.
# Solo LEE: no manda nada ni toca tu bot. Se corre seguido (cada 15 minutos); los repetidos no se duplican.
# Variables: TG_API_ID, TG_API_HASH, BANDEJA_URL, BANDEJA_TOKEN, DIAS, MAX
import asyncio, datetime, json, os, urllib.request
from telethon import TelegramClient

API_ID = int(os.environ["TG_API_ID"])
API_HASH = os.environ["TG_API_HASH"]
DESTINO = os.environ["BANDEJA_URL"]
TOKEN = os.environ["BANDEJA_TOKEN"]
DIAS = int(os.environ.get("DIAS", "90"))
MAX = int(os.environ.get("MAX", "1000"))
SESION = os.environ.get("TG_SESION", "/app/tg")  # archivo tg.session: es tu acceso, no lo compartas


def enviar(filas):
    req = urllib.request.Request(
        DESTINO,
        data=json.dumps(filas).encode(),
        headers={"Content-Type": "application/json", "x-bandeja-token": TOKEN},
    )
    with urllib.request.urlopen(req) as r:
        return json.load(r).get("guardados", 0)


async def main():
    desde = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=DIAS)
    total = 0
    async with TelegramClient(SESION, API_ID, API_HASH) as tg:
        async for d in tg.iter_dialogs():
            if d.date and d.date < desde:
                break  # los chats vienen ordenados por último mensaje
            if not (d.is_user or d.is_group):
                continue  # los canales de noticias no entran
            filas = []
            async for m in tg.iter_messages(d.entity, limit=MAX):
                if m.date < desde:
                    break
                filas.append({
                    "_fuente": "telegram",
                    "id": f"{d.id}:{m.id}",
                    "_chat": str(d.id),
                    "_nombre": d.name,
                    "fromMe": bool(m.out),
                    "body": m.message or None,
                    "hasMedia": m.media is not None,
                    "timestamp": int(m.date.timestamp()),
                })
            for i in range(0, len(filas), 200):
                total += enviar(filas[i:i + 200])
            print(d.name, len(filas))
    print("guardados en total:", total)


asyncio.run(main())
