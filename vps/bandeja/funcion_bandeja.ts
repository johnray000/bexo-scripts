// Copia de la función `bandeja` de Supabase (versión 4, 30/12) con UN cambio propuesto el 31/12, todavía SIN
// desplegar: el nombre del chat cuando el mensaje llega por el webhook de WAHA con el motor GOWS
// (_data.Info.PushName). Lo demás es idéntico: ya acepta el formato del webhook ({event, payload}).
// Recibe mensajes de WhatsApp (WAHA) o Telegram en lotes y los guarda en public.mensajes.
import { createClient } from "jsr:@supabase/supabase-js@2";

const db = createClient(
  Deno.env.get("SUPABASE_URL")!,
  Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!,
);
const TOKEN = Deno.env.get("BANDEJA_TOKEN");
const FUENTES = new Set(["whatsapp", "telegram", "nota"]);

// deno-lint-ignore no-explicit-any
function fila(p: any) {
  if (!p) return null;
  const fuente = FUENTES.has(p._fuente) ? p._fuente : "whatsapp";
  const deMi = !!p.fromMe;
  // _chat y _nombre los agregan los scripts; si no vienen, se deducen del mensaje.
  const chat = p._chat ?? (deMi ? (p.to ?? p.from) : p.from);
  const id = typeof p.id === "object" ? p.id?._serialized : p.id;
  if (!id || !chat || chat === "status@broadcast") return null;
  return {
    fuente,
    msg_id: String(id),
    chat_id: String(chat),
    // 31/12: GOWS trae el nombre en _data.Info.PushName (solo sirve en los mensajes que NO son tuyos)
    chat_nombre: p._nombre ?? p._data?.notifyName ?? (deMi ? null : p._data?.Info?.PushName) ?? null,
    de_mi: deMi,
    texto: p.body || null,
    media: !!p.hasMedia,
    enviado_at: new Date((p.timestamp ?? Date.now() / 1000) * 1000).toISOString(),
  };
}

Deno.serve(async (req) => {
  if (!TOKEN || req.headers.get("x-bandeja-token") !== TOKEN) {
    return new Response("no autorizado", { status: 401 });
  }
  const body = await req.json();
  const lista = Array.isArray(body)
    ? body
    : String(body?.event ?? "").startsWith("message") ? [body.payload] : [];
  const filas = lista.map(fila).filter(Boolean);
  if (filas.length) {
    const { error } = await db.from("mensajes").upsert(filas, { onConflict: "fuente,msg_id" });
    if (error) return new Response(error.message, { status: 500 });
  }
  return new Response(JSON.stringify({ guardados: filas.length }), {
    headers: { "Content-Type": "application/json" },
  });
});
