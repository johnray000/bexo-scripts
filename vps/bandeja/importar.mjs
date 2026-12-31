// Trae el historial de WhatsApp desde WAHA y lo guarda en la tabla mensajes de Supabase.
// Se corre una sola vez en la máquina donde está WAHA:  node importar.mjs
// Solo LEE de WAHA: no cambia nada de su configuración. Se puede correr seguido (por ejemplo cada 15 minutos):
// los mensajes repetidos no se guardan dos veces.
// Variables: WAHA_URL, WAHA_API_KEY (si tu WAHA usa clave), WAHA_SESSION, BANDEJA_URL, BANDEJA_TOKEN, DIAS, MAX
const WAHA = process.env.WAHA_URL ?? "http://localhost:3000";
const SESSION = process.env.WAHA_SESSION ?? "default";
const DESTINO = process.env.BANDEJA_URL;
const TOKEN = process.env.BANDEJA_TOKEN;
const DIAS = Number(process.env.DIAS ?? 90);
const MAX = Number(process.env.MAX ?? 1000);
const h = process.env.WAHA_API_KEY ? { "X-Api-Key": process.env.WAHA_API_KEY } : {};
const desde = Math.floor(Date.now() / 1000 - DIAS * 86400);
// 31/12: WAHA es el que le pasa los mensajes a la planilla. Si tarda, esto se corta solo (30 s por pedido) y entre chat
// y chat espera un poco, para no cargarlo de pedidos seguidos.
const PAUSA_MS = Number(process.env.PAUSA_MS ?? 300);
const pedir = (url, opciones = {}) => fetch(url, { ...opciones, signal: AbortSignal.timeout(30000) });
const esperar = (ms) => new Promise((r) => setTimeout(r, ms));

const chats = await (await pedir(`${WAHA}/api/${SESSION}/chats?limit=1000&sortBy=conversationTimestamp&sortOrder=desc`, { headers: h })).json();
console.log("chats:", chats.length);
let total = 0;
for (const c of chats) {
  const ts = c.conversationTimestamp ?? c.timestamp;
  if (ts && ts < desde) continue; // chat sin actividad en el período
  const id = c.id?._serialized ?? c.id;
  const url = `${WAHA}/api/${SESSION}/chats/${encodeURIComponent(id)}/messages?limit=${MAX}&downloadMedia=false&filter.timestamp.gte=${desde}`;
  await esperar(PAUSA_MS);
  let r;
  try { r = await pedir(url, { headers: h }); } catch (e) { console.log("salteo", id, e.name); continue; }
  if (!r.ok) { console.log("salteo", id, r.status); continue; }
  const nombre = c.name ?? c.pushName ?? null;
  const msgs = (await r.json()).map((m) => ({ ...m, _chat: id, _nombre: nombre }));
  for (let i = 0; i < msgs.length; i += 200) {
    const res = await pedir(DESTINO, {
      method: "POST",
      headers: { "Content-Type": "application/json", "x-bandeja-token": TOKEN },
      body: JSON.stringify(msgs.slice(i, i + 200)),
    });
    const out = await res.json().catch(() => ({}));
    total += out.guardados ?? 0;
  }
  console.log(id, msgs.length);
}
console.log("guardados en total:", total);
