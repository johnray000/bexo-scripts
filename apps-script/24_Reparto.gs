// ==========================================
// QUÉ CUENTA VA CON CADA COMPROBANTE (y cuándo se divide)
// ==========================================
// Se lee la CONVERSACIÓN de la operación (hoja Intake: tandas del cliente y tus mensajes, con "[Mensaje sin texto]"
// donde va cada foto), no un mensaje suelto. Casos reales del historial (03/12):
//   - varias operaciones seguidas: foto + cuenta A, foto + cuenta B → cada comprobante con la suya (El Panita, Dayana)
//   - corrección: "Mejor para esta cuenta pana disculpa" (Alex) / vos: "Está cuenta está bloqueada, que mande otra"
//   - división: "16mil para esa cuenta… / Los otros 80 mil para esta" (Gustavo), "60.000 a esta…" (Riki),
//     "A este pago móvil vas a pasar 9 mil… / Lo demás a este último" (El Panita), "A esa puedes pasar 20$ … /
//     Y a esta los 10$" (Silvany), "Son 50 mil … / Son 100 pesos …" con un total de 150 mil (Alida)
//   - dos cuentas sin montos → dudosa: la tarjeta avisa y elegís en la página
//
// Resultado por comprobante, guardado en REPARTO_<id> (se reenvía la tarjeta solo si cambia):
//   { tipo: 'una', cuenta } | { tipo: 'reparto', partes: [{ cuenta, ars }] } | { tipo: 'dudosa', cuentas }
//   | { tipo: 'error', error, cuentas } | { tipo: 'no' } ("✖ No dividir")
// Se recalcula con cada tanda nueva del cliente o tuya (registrarTandaIntake_ / registrarMensajeTuyo_).

var REPARTO_HORAS = 8;          // conversación que se mira hacia atrás
var REPARTO_FOTO_MIN = 15;      // una foto y un comprobante con menos de esto entre sí son el mismo

// ---------- montos ----------

/** "50 mil" → 50000, "50.000" → 50000, "100" → 100, "1,5 mil" → 1500. null si no es un número. */
function numeroMonto_(num, mil) {
  var s = String(num).trim(), v;
  if (/^\d{1,3}([.,]\d{3})+$/.test(s)) v = Number(s.replace(/[.,]/g, ''));
  else v = Number(s.replace(',', '.'));
  if (!(v > 0)) return null;
  return mil ? Math.round(v * 1000) : v;
}

/**
 * El monto que dice una línea: { valor, unidad: 'ars'|'usd'|'bs' } o { resto: true } ("lo demás", "el resto",
 * "los otros") o null. No toma teléfonos, cédulas ni códigos de banco: el número tiene que venir con mil/k/pesos/$/
 * bs/usd al lado, con "para/a" después ("30.000 para María", "20.000 a esta") o después de "son/pasa/manda…".
 */
function montoDeLinea_(linea) {
  var l = sinTildes_(String(linea || '')).toLowerCase();
  var re = /(\$\s*)?(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)\s*(mil\b|k\b|lucas\b)?\s*(pesos|ars|\$|usdt|usdc|usd|dolares|dolar|verdes|bss?\b|bolivares|bolos)?/g, m;
  while ((m = re.exec(l))) {
    var digitos = m[2].replace(/\D/g, '');
    if (digitos.length >= 7 || /^0[14]\d{2}$/.test(m[2])) continue;            // teléfono, cédula o banco
    var despues = l.slice(m.index + m[0].length);
    var marca = m[1] || m[3] || m[4];
    var porContexto = /^\s*(para|a|al|pa)\b/.test(despues) && digitos.length >= 3;
    var verbo = /\b(son|para|pasar|pasa|pasale|pasame|manda|mandale|mandar|envia|enviale|enviar|los|las)\s*$/.test(l.slice(0, m.index));
    if (!marca && !porContexto && !verbo) continue;
    var v = numeroMonto_(m[2], !!m[3]);
    if (!v) continue;
    var u = m[4] || '';
    var unidad = /usdt|usdc/.test(u) ? 'usdt'
               : /usd|dolar|verdes/.test(u) || (u === '$' && !m[1] && v < 1000) ? 'usd'
               : /^bs|bolivares|bolos/.test(u) ? 'bs' : 'ars';
    return { valor: v, unidad: unidad };
  }
  if (/\b(el resto|lo demas|lo que queda|lo que sobra|la diferencia|los otros|las otras|lo otro)\b/.test(l)) return { resto: true };
  return null;
}

function esMitad_(t) { return /\bmitad\b|partes iguales|cada un[oa]\b/.test(sinTildes_(String(t || '')).toLowerCase()); }

/**
 * Corrección del cliente ("Mejor para esta cuenta", "me equivoqué", "en vez de esa") o tuya ("está bloqueada", "que
 * mande otra", "que te pasen los números de cuenta"). Un "disculpa" solo no es corrección ("Disculpa la hora").
 */
function esCorreccion_(t, tuyo) {
  var l = sinTildes_(String(t || '')).toLowerCase();
  if (tuyo) return /bloquead|que mande otra|mandame otra|pasame otra|otra cuenta|numeros? de cuenta|no (me )?(deja|acepta) (enviar|pasar|transferir)|limite|da error|dan error|(datos|cuenta|numero) (esta|estan) mal|datos errad|rechaz/.test(l);
  return /\bmejor\b.*\b(a|para|en|esta|este|esa|ese)\b|\ben vez de\b|equivoqu|\bcorrijo\b|\bno,? (a )?esa\b|\b(otra|esta otra) cuenta\b|\bcambi(a|ala|alo|o) (la|de) cuenta\b/.test(l);
}

// ---------- cuentas nombradas sin datos: "a mi cuenta", "el resto a mi viejo Ramón" (15/12) ----------
// El cliente no manda los números: nombra la cuenta. Se busca en la Agenda del bot (sus cuentas) y en tu AGENDA de la
// planilla Registro Bexo (columna A: de quién, B: "cuenta nombre cédula"). Solo se lee lo que se nombra: no se importa.

var PARENTESCOS = ['viejo', 'vieja', 'papa', 'papi', 'mama', 'mami', 'padre', 'madre', 'hermano', 'hermana', 'hijo', 'hija',
                   'esposo', 'esposa', 'senora', 'mujer', 'marido', 'tio', 'tia', 'abuelo', 'abuela', 'suegro', 'suegra',
                   'primo', 'prima', 'sobrino', 'sobrina', 'cunado', 'cunada', 'nieto', 'nieta', 'novio', 'novia',
                   'amigo', 'amiga', 'comadre', 'compadre'];
var NO_FAMILIA = ['amigo', 'amiga', 'comadre', 'compadre', 'novio', 'novia'];   // estos no llevan tu apellido
var NO_NOMBRE = ['a', 'al', 'y', 'e', 'el', 'la', 'los', 'las', 'mi', 'su', 'de', 'del', 'resto', 'demas', 'otro', 'otra',
                 'por', 'favor', 'porfa', 'porfavor', 'pls', 'gracias', 'ok', 'dale', 'que', 'q', 'es', 'son', 'va', 'van',
                 'cuenta', 'mercantil', 'banco', 'pago', 'movil', 'transferencia', 'senor', 'don', 'dona', 'bexo'];

/** Palabras de nombre de un texto, en minúscula y sin tildes ("Ramón Ernesto por favor" → ['ramon', 'ernesto']). */
function palabrasNombre_(t) {
  return sinTildes_(String(t || '')).replace(/[^a-zñ ]/g, ' ').split(/\s+/).filter(function (w) {
    return w.length >= 2 && NO_NOMBRE.indexOf(w) === -1 && PARENTESCOS.indexOf(w) === -1 && NO_TITULAR.indexOf(w) === -1;
  });
}

/**
 * Una cuenta nombrada en la línea, o null: { propia: true } ("a mi cuenta", "a mi nombre", "la de siempre") o
 * { quien: 'viejo', nombre: ['ramon'] } ("el resto a mi viejo", "para mi mamá Carmen"). "a esta/esa" no: esa
 * cuenta viene en el mensaje.
 */
function referenciaDe_(linea) {
  var l = sinTildes_(String(linea || '')).toLowerCase();
  if (/\b(a|para|pa|en)\s+mi\s+(cuenta|nombre)\b|\bla mia\b|\bla de siempre\b|\bmisma cuenta\b|\bmis datos\b/.test(l)) return { propia: true };
  var m = l.match(new RegExp('\\b(?:a|al|para|pa|de)\\s+(?:mi|su)\\s+(' + PARENTESCOS.join('|') + ')\\b'));
  if (!m) return nombrada_(l) || conCedula_(linea);
  // "envíame el comprobante para avisarle a mi hermana" (17/12, Gudy): a quién avisarle, no a quién mandarle
  if (/\b(avisa|dec|cont|mostra|ensena|reenvia)(r|rle|rles|le)?\b|\bcomprobante\b|\bcapture?\b/.test(l.slice(0, m.index))) return null;
  return { quien: m[1], nombre: palabrasNombre_(l.slice(m.index + m[0].length)) };
}

/**
 * 21/12 ("por favor transferir a Rosa Méndez"): la nombra por nombre y apellido, sin datos. Con un verbo de
 * mandar plata ("transferir a", "enviale a", "pasale a"…) o "a nombre de". Hacen falta 2 palabras de nombre: "manda a
 * Venezuela" o "transferir a esta" no son nadie. { quien: 'nombre', nombre: ['rosa', 'mendez'] } o null.
 */
function nombrada_(l) {
  var m = l.match(/\b(?:transferi\w*|transfiere\w*|envia\w*|envie\w*|manda\w*|mande\w*|deposita\w*|deposite\w*|pasa(?:r|le|selo|melo)?|paga\w*)\s+(?:a|al|para)\s+(.+)$|\ba nombre de\s+(.+)$/);
  if (!m) return null;
  var nombre = palabrasNombre_(m[1] || m[2]).filter(function (w) { return !/^(est|es)[aoe]s?$|^aqui$|^ahi$|^venezuela$/.test(w); }).slice(0, 4);
  return nombre.length >= 2 ? { quien: 'nombre', nombre: nombre } : null;
}

/**
 * 23/12: "Ana del Valle Gil Luna  15000002" (o la cédula antes): nombre y cédula solos, sin
 * cuenta, después de que no se pudo leer el capture. { quien: 'nombre', nombre, cedula, texto } o null. Solo si el
 * renglón no tiene nada más: nombre (2 palabras o más) y un número de 6 a 9 cifras.
 */
function conCedula_(linea) {
  var t = String(linea || '').trim();
  var L = "[A-Za-zÁÉÍÓÚÜáéíóúüÑñ][A-Za-zÁÉÍÓÚÜáéíóúüÑñ .,'-]*?", CI = '(?:c\\.?\\s?i\\.?|c[eé]dula)?[\\s:]*[VvEe]?[-.\\s]?(\\d{1,3}(?:[.\\s]?\\d{3}){1,2})';
  var m = t.match(new RegExp('^(' + L + ')[\\s,:-]+' + CI + '$', 'i')), nombre, numero;
  if (m) { nombre = m[1]; numero = m[2]; }
  else if ((m = t.match(new RegExp('^' + CI + '[\\s,:-]+(' + L + ')$', 'i')))) { nombre = m[2]; numero = m[1]; }
  else return null;
  var digitos = numero.replace(/\D/g, '');
  var palabras = palabrasNombre_(nombre);
  if (digitos.length < 6 || digitos.length > 9 || palabras.length < 2) return null;
  return { quien: 'nombre', nombre: palabras.slice(0, 4), cedula: normCedula_(digitos),
           texto: mayusculaInicial_(nombre.replace(/[.,:-]+/g, ' ').replace(/\s+/g, ' ')) };
}

/** "Bexo Pedro Pérez Lara 2025" → ['pedro', 'perez', 'lara']. */
function palabrasCliente_(cliente) {
  return palabrasNombre_(String(cliente || '').replace(/^\s*bexo\s+/i, ''));
}

/**
 * Tu AGENDA (Registro Bexo): [{ grupo, cuenta }] con cuenta como la de leerDatosPago_ y el titular del texto
 * ("0105… ramon lara 4567890" → Ramon Lara). Caché de 1 h; sin planilla configurada, [].
 */
function agendaJohn_() {
  var cache = CacheService.getScriptCache(), g = cache.get('AGENDA_JOHN');
  if (g) return JSON.parse(g);
  var r = [];
  try {
    if (!CONFIG.REGISTRO_BEXO_ID) return [];
    var sh = SpreadsheetApp.openById(CONFIG.REGISTRO_BEXO_ID).getSheetByName(HOJA_AGENDA_JOHN);
    if (!sh || sh.getLastRow() < 1) return [];
    r = cuentasAgendaJohn_(sh.getRange(1, 1, sh.getLastRow(), 2).getDisplayValues());
  } catch (e) {
    logError_('AGENDA', 'no pude leer la AGENDA de Registro Bexo: ' + (e.message || e));
    return [];
  }
  try { cache.put('AGENDA_JOHN', JSON.stringify(r), 3600); } catch (e) { /* muy grande: se lee cada vez */ }
  return r;
}

function cuentasAgendaJohn_(filas) {
  var r = [];
  filas.forEach(function (f) {
    var c = leerDatosPago_(f[1]);
    if (!c) return;
    if (!c.titular) {
      var nombre = String(f[1]).replace(/\([^)]*\)/g, ' ').replace(/\S*\d\S*/g, ' ').replace(/\b(pm|ci|v|j|e|bnc|bod)\b/gi, ' ');
      var palabras = nombre.split(/\s+/).filter(function (w) {
        return /^[A-Za-zÁÉÍÓÚáéíóúÑñ]{2,}$/.test(w) && !esNombreBanco_(w) && NO_NOMBRE.indexOf(sinTildes_(w)) === -1 &&
               NO_TITULAR.indexOf(sinTildes_(w)) === -1;
      });
      c.titular = mayusculaInicial_(palabras.slice(0, 4).join(' '));
    }
    r.push({ grupo: sinTildes_(String(f[0] || '')).trim(), cuenta: c });
  });
  return r;
}

/**
 * La cuenta que nombra el cliente, o null. suyas: sus cuentas en la Agenda del bot (las más usadas primero);
 * john: agendaJohn_(). Propia: la de su nombre (2 palabras en común) o, si no, la que más usa. De un pariente: la que
 * tenga su nombre ("Ramón") y, si es familia, tu apellido; si solo dijo "mi viejo", una sola con tu apellido entre
 * sus cuentas y las de tu mismo grupo en tu AGENDA. Las de su grupo van primero que un nombre igual de otro cliente.
 */
function buscarReferencia_(ref, cliente, suyas, john) {
  var yo = palabrasCliente_(cliente), apellido = yo.length >= 2 ? yo[yo.length - 1] : '';
  var mias = {}; (suyas || []).forEach(function (c) { mias[c.numero] = 1; });
  // tus grupos donde está alguna de sus cuentas (un mismo grupo tiene la del cliente y la de su papá)
  var grupos = {};
  (john || []).forEach(function (x) { if (mias[x.cuenta.numero] && x.grupo) grupos[x.grupo] = 1; });
  // 23/12: el grupo con su nombre ("pedro" para Bexo Pedro Gil) también es suyo, aunque el bot no tenga sus cuentas
  (john || []).forEach(function (x) {
    var g = palabrasNombre_(x.grupo);
    if (g.length && g.every(function (w) { return yo.indexOf(w) !== -1; })) grupos[x.grupo] = 1;
  });
  var cands = (suyas || []).map(function (c) { return { cuenta: c, cerca: true }; });
  (john || []).forEach(function (x) {
    if (mias[x.cuenta.numero]) { cands.forEach(function (k) { if (k.cuenta.numero === x.cuenta.numero && !esTitular_(k.cuenta.titular)) k.cuenta = Object.assign({}, k.cuenta, { titular: x.cuenta.titular }); }); return; }
    cands.push({ cuenta: x.cuenta, cerca: !!grupos[x.grupo] });
  });
  // 23/12: con la cédula no hay dudas: la cuenta con esa cédula (la del bot primero; en tu AGENDA, la última)
  if (ref.cedula) {
    var ced = function (c) { return String(c.cedula || '').replace(/\D/g, '').replace(/^0+/, ''); };
    var buscada = ced({ cedula: ref.cedula }), conEsa = cands.filter(function (k) { return ced(k.cuenta) === buscada; });
    var delBot = conEsa.filter(function (k) { return mias[k.cuenta.numero]; });
    if (conEsa.length) return (delBot[0] || conEsa[conEsa.length - 1]).cuenta;
  }
  var comun = function (c, palabras) {
    var t = palabrasNombre_(c.titular);
    return palabras.filter(function (w) { return t.indexOf(w) !== -1; }).length;
  };
  var mejor = function (puntaje) {
    var top = null, empate = false;
    cands.forEach(function (k) {
      var p = puntaje(k);
      if (!(p > 0)) return;
      if (!top || p > top.p) { top = { p: p, c: k.cuenta }; empate = false; }
      else if (p === top.p && top.c.numero !== k.cuenta.numero) {
        // 23/12: la misma persona con varias cuentas (misma cédula): la última que agendaste, no un empate
        var ced = function (c) { return String(c.cedula || '').replace(/\D/g, '').replace(/^0+/, ''); };
        if (ced(top.c) && ced(top.c) === ced(k.cuenta)) top = { p: p, c: k.cuenta };
        else empate = true;
      }
    });
    return top && !empate ? top.c : null;
  };
  if (ref.propia) {
    var porNombre = mejor(function (k) { var n = comun(k.cuenta, yo); return n >= 2 ? n * 2 + (k.cerca ? 1 : 0) : 0; });
    return porNombre || (suyas && suyas[0]) || null;
  }
  var familia = NO_FAMILIA.indexOf(ref.quien) === -1 && apellido;
  var esYo = function (c) { return yo.length >= 2 && comun(c, yo) >= 2; };
  if (ref.nombre && ref.nombre.length) {
    return mejor(function (k) {
      if (esYo(k.cuenta)) return 0;
      var n = comun(k.cuenta, ref.nombre);
      if (!n) return 0;
      var conApellido = familia && comun(k.cuenta, [apellido]) ? 1 : 0;
      if (!k.cerca && !conApellido && n < 2) return 0;                 // un nombre suelto de otro cliente: no
      if (ref.quien === 'nombre') {
        // 23/12: nombre y apellido dichos ("Ana Gil", "Lucia Gil"): manda cuántas palabras coinciden y que
        // coincida el nombre de pila; la Marta Gil de su grupo no le gana a la Ana Gil de otro.
        var pila = comun(k.cuenta, [ref.nombre[0]]) ? 3 : 0;
        return n * 10 + pila + (k.cerca ? 5 : 0) + conApellido * 2;
      }
      return (k.cerca ? 8 : 0) + n * 4 + conApellido * 2;             // primero las de su grupo
    });
  }
  if (!familia) return null;
  return mejor(function (k) { return k.cerca && !esYo(k.cuenta) && comun(k.cuenta, [apellido]) ? 1 : 0; });
}

/**
 * 23/12: las cuentas de tu AGENDA (Registro Bexo) que son de este cliente, para la página de la
 * pre-orden: las de sus grupos (el grupo con su nombre, "pedro gil" para Bexo Pedro Gil, o el grupo donde
 * está una cuenta suya). Sin las que ya están en la Agenda del bot. Las últimas que agendaste primero.
 */
function cuentasAgendaDelCliente_(cliente, suyas, john, ocultas) {
  var yo = palabrasCliente_(cliente), mias = {}, grupos = {}, vistas = {}, r = [];
  (ocultas || []).forEach(function (k) { vistas[k] = 1; });   // las que eliminaste en la página
  (suyas || []).forEach(function (c) { mias[c.numero] = 1; });
  (john || []).forEach(function (x) {
    if (!x.grupo) return;
    var g = palabrasNombre_(x.grupo);
    if (mias[x.cuenta.numero] || (g.length && g.every(function (w) { return yo.indexOf(w) !== -1; }))) grupos[x.grupo] = 1;
  });
  (john || []).slice().reverse().forEach(function (x) {
    if (!grupos[x.grupo] || mias[x.cuenta.numero] || vistas[x.cuenta.clave]) return;
    vistas[x.cuenta.clave] = 1;
    r.push(Object.assign({}, x.cuenta, { deAgendaJohn: x.grupo }));
  });
  return r;
}

/** Las cuentas de tu AGENDA que eliminaste en la página de este cliente (propiedad AGENDA_OCULTAS). */
function ocultasAgenda_(cliente) {
  try { return (JSON.parse(propsBot_().getProperty('AGENDA_OCULTAS') || '{}'))[cliente] || []; } catch (e) { return []; }
}

function ocultarAgenda_(cliente, clave) {
  var todas = {};
  try { todas = JSON.parse(propsBot_().getProperty('AGENDA_OCULTAS') || '{}'); } catch (e) { todas = {}; }
  var l = todas[cliente] = todas[cliente] || [];
  if (l.indexOf(clave) === -1) l.push(clave);
  propsBot_().setProperty('AGENDA_OCULTAS', JSON.stringify(todas));
}

/** Cómo se dice la cuenta nombrada en un aviso: "su viejo Ramon", "su cuenta". */
function textoReferencia_(ref) {
  if (ref.quien === 'nombre') return mayusculaInicial_(ref.nombre.join(' '));
  return ref.propia ? 'su cuenta' : 'su ' + ref.quien + (ref.nombre && ref.nombre.length ? ' ' + mayusculaInicial_(ref.nombre.join(' ')) : '');
}

// ---------- la conversación ----------

/**
 * Eventos en orden a partir de las filas de Intake ([fecha, tel, nombre, quién, texto, foto]): cada tanda del cliente
 * se abre en fotos ("[Mensaje sin texto]") y textos, en el orden en que vinieron. { t, yo, foto, texto, i }.
 */
function eventosDeIntake_(filas) {
  var ev = [];
  filas.forEach(function (f) {
    var t = fechaIntake_(f[0]), yo = String(f[3]) === 'vos', texto = String(f[4] || ''), foto = f[5] === true || f[5] === 'TRUE';
    if (yo) { ev.push({ t: t, yo: true, foto: foto, texto: texto }); return; }
    var buf = [], conMarca = /\[mensaje sin texto\]/i.test(texto);
    if (foto && !conMarca) ev.push({ t: t, yo: false, foto: true, texto: '' });   // foto con texto al pie
    texto.split('\n').forEach(function (l) {
      if (/^\s*\[mensaje sin texto\]\s*$/i.test(l)) {
        if (buf.join('').trim()) ev.push({ t: t, yo: false, foto: false, texto: buf.join('\n') });
        buf = [];
        ev.push({ t: t, yo: false, foto: true, texto: '' });
      } else buf.push(l);
    });
    if (buf.join('').trim()) ev.push({ t: t, yo: false, foto: false, texto: buf.join('\n') });
  });
  ev.forEach(function (e, i) { e.i = i; });
  return ev;
}

/**
 * Las piezas de un mensaje del cliente, en orden: { k: 'A', cuenta } (datos de una cuenta), { k: 'M', valor, unidad }
 * o { k: 'M', resto }, { k: 'C' } (corrección). Las cuentas se buscan en bloques de renglones sin montos; un bloque
 * con dos cuentas separadas por un renglón en blanco da dos.
 */
function piezasDeMensaje_(texto) {
  var lista = listaNombresMontos_(texto);   // 23/12: "para Ana Gil 50, Rosa Mendez 50, Lucia Gil 50, Carla Diaz 25"
  if (lista) return lista;
  var piezas = [], bloque = [];
  var cerrarBloque = function () {
    if (bloque.join('').trim()) {
      var partes = bloque.join('\n').split(/\n\s*\n/).map(leerDatosPago_).filter(Boolean);
      var una = leerDatosPago_(bloque.join('\n'));
      var seguidas = cuentasSeguidas_(bloque);
      var cuentas = partes.length >= 2 ? partes : seguidas.length >= 2 ? seguidas : una ? [una] : [];
      cuentas.forEach(function (c) { piezas.push({ k: 'A', cuenta: c }); });
      // "Y el resto a mi viejo" / "Ramón Ernesto por favor": el nombre llega en el renglón de abajo
      var ultima = piezas[piezas.length - 1];
      if (!cuentas.length && ultima && ultima.k === 'R' && ultima.ref.quien && !/\d/.test(bloque.join(' '))) {
        ultima.ref.nombre = (ultima.ref.nombre || []).concat(palabrasNombre_(bloque.join(' ')));
      }
    }
    bloque = [];
  };
  String(texto || '').split('\n').forEach(function (l) {
    var m = montoDeLinea_(l), c = esCorreccion_(l, false), ref = leerDatosPago_(l) ? null : referenciaDe_(l);
    if (!m && !c && !ref) { bloque.push(l); return; }
    cerrarBloque();
    var enLinea = leerDatosPago_(l);                              // "30.000 para María 0102 0414… 123…"
    if (c) piezas.push({ k: 'C', cliente: true });
    if (m) piezas.push({ k: 'M', valor: m.valor, unidad: m.unidad, resto: !!m.resto });
    if (enLinea) piezas.push({ k: 'A', cuenta: enLinea });
    else if (ref) piezas.push({ k: 'R', ref: ref });                // "120 usdt a mi cuenta", "el resto a mi viejo"
  });
  cerrarBloque();
  return piezas;
}

/**
 * 23/12 (un cliente: una transferencia para 4 personas): "por favor para Ana Gil , 50 Rosa Mendez 50, Lucia Gil 50,
 * Carla Diaz 25". Nombre y apellido con su monto, varios en el mismo mensaje y sin datos de cuenta: cada persona se busca
 * por nombre en tu AGENDA (como "transferir a Rosa Méndez"). El monto va después del nombre ("Ana Gil 50") o antes
 * ("50 Ana Gil, 25 Carla Diaz"). Los "50" sin "mil" se ajustan con el total del comprobante, como "100 pesos".
 * Piezas M + R por persona, o null si no es una lista así (menos de 2, un nombre de 1 palabra o un número de teléfono).
 */
function listaNombresMontos_(texto) {
  var t = String(texto || '');
  if (leerDatosPago_(t)) return null;
  var re = /(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)\s*(mil\b|k\b|lucas\b)?/gi, m, nums = [], tramos = [], desde = 0;
  while ((m = re.exec(t))) {
    if (m[1].replace(/\D/g, '').length >= 7) return null;                 // teléfono, cédula o cuenta
    tramos.push(t.slice(desde, m.index));
    nums.push(numeroMonto_(m[1], !!m[2]));
    desde = m.index + m[0].length;
  }
  tramos.push(t.slice(desde));
  if (nums.length < 2 || nums.some(function (v) { return !v; })) return null;
  // del saludo solo cuenta lo que va después del último "para" / "a" ("Buen día Amigo por favor para Ana Gil")
  var nombres = tramos.map(function (x) {
    var l = sinTildes_(x).toLowerCase(), k = l.search(/\b(?:para|pa|a|al)\s+(?!.*\b(?:para|pa|a|al)\s)/);
    return palabrasNombre_(k > 0 ? l.slice(k) : l).slice(-3);
  });
  // nombre antes de cada monto (tramos 0..n-1) o después (tramos 1..n)
  var antes = nombres.slice(0, nums.length), despues = nombres.slice(1);
  var ok = function (l) { return l.every(function (n) { return n.length >= 2; }); };
  var elegidos = ok(antes) && !nombres[nums.length].length ? antes : ok(despues) && !nombres[0].length ? despues : null;
  if (!elegidos) return null;
  var piezas = [];
  nums.forEach(function (v, i) {
    piezas.push({ k: 'M', valor: v, unidad: 'ars', resto: false });
    piezas.push({ k: 'R', ref: { quien: 'nombre', nombre: elegidos[i] } });
  });
  return piezas;
}

function esCuentaPieza_(x) { return x.k === 'A' || x.k === 'R'; }

/**
 * Dos cuentas pegadas sin renglón en blanco (16/12, Riki: mensajes reenviados uno abajo del otro):
 * "0102 0412… 2558…" / "3106…" / "0424…" / "0102". Si el bloque tiene 2 o más teléfonos o cuentas, se van juntando
 * renglones hasta completar una cuenta (teléfono o cuenta + cédula + banco) y se empieza la siguiente. Los renglones
 * sin números que sobran al final van con la última. [] si no hay 2.
 */
function cuentasSeguidas_(lineas) {
  var numeros = lineas.join('\n').match(/(?:\b0|\+\s?58)[-\s.(]*4(?:12|14|16|22|24|26)\)?(?:[-\s.]?\d){7}\b|\b0\d{3}(?:[-\s.]?\d){16}\b/g) || [];
  if (numeros.length < 2) return [];
  var r = [], grupo = [];
  lineas.forEach(function (l) {
    grupo.push(l);
    var c = leerDatosPago_(grupo.join('\n'));
    if (c) { r.push({ c: c, lineas: grupo }); grupo = []; }
  });
  if (r.length && grupo.length && !/\d/.test(grupo.join(''))) {     // un nombre al final: de la última
    var u = r[r.length - 1], c = leerDatosPago_(u.lineas.concat(grupo).join('\n'));
    if (c) u.c = c;
  }
  return r.length >= 2 ? r.map(function (x) { return x.c; }) : [];
}

/**
 * Reparte la conversación entre los comprobantes. fotos: { índice del evento → id del comprobante } (solo las fotos que
 * son comprobantes). Devuelve { id → { piezas, mitad } }:
 * - cada comprobante se queda con lo que llega después de su foto hasta la foto del siguiente;
 * - fotos seguidas sin nada entre medio son la misma operación (comparten lo que viene después);
 * - una cuenta mandada ANTES de la foto (y después de la operación anterior) es de ese comprobante si después no
 *   llega otra;
 * - tu capture cierra la operación (lo que llegue después ya no es de ese comprobante).
 */
function segmentosConversacion_(eventos, fotos) {
  var segs = [], actual = null, previas = [];
  eventos.forEach(function (e) {
    if (e.foto && !e.yo && fotos[e.i]) {
      if (actual && !actual.cerrado && !actual.piezas.length) actual.ids.push(fotos[e.i]);   // otra foto, misma operación
      else { actual = { ids: [fotos[e.i]], piezas: [], previas: previas, mitad: false }; segs.push(actual); previas = []; }
      return;
    }
    if (e.yo) {
      // tu capture cierra la operación: lo que mande después es para el próximo comprobante, salvo que le pidas
      // otra cuenta ("bloqueada, que mande otra"), que la reabre
      if (e.foto && actual) actual.cerrado = true;
      else if (actual && esCorreccion_(e.texto, true)) { actual.cerrado = false; actual.piezas.push({ k: 'C' }); }
      return;
    }
    if (e.foto) return;
    var p = piezasDeMensaje_(e.texto);
    if (actual && !actual.cerrado) {
      actual.piezas = actual.piezas.concat(p);
      if (esMitad_(e.texto)) actual.mitad = true;
    } else {
      previas = previas.concat(p.filter(esCuentaPieza_));
    }
  });
  var r = {};
  segs.forEach(function (s) {
    var piezas = s.piezas.some(esCuentaPieza_) ? s.piezas
               : s.previas.slice(-1).concat(s.piezas);
    s.ids.forEach(function (id) { r[id] = { piezas: piezas, mitad: s.mitad, ids: s.ids }; });
  });
  return r;
}

/**
 * De las piezas de un comprobante: { tipo: 'una', cuenta } | { tipo: 'varias', partes: [{ cuenta, monto }], mitad }
 * | { tipo: 'dudosa', cuentas } | null (no mandó cuenta). Las correcciones borran las cuentas de antes; una cuenta
 * repetida cuenta una vez; cada cuenta se queda con el monto de al lado (antes o después, lo que cierre mejor).
 */
function resolverPiezas_(piezas, mitad) {
  var p = [], pedidas = [];
  piezas.forEach(function (x) {
    if (x.k === 'C') {                                         // corrección: lo de antes no va…
      var siguen = piezas.slice(piezas.indexOf(x) + 1).some(function (y) { return y.k === 'A'; });
      if (x.cliente && !siguen) return;                         // …si después manda otra cuenta (si no, era un "perdón")
      var previas = p.filter(function (y) { return y.k === 'A'; }).map(function (y) { return y.cuenta; });
      if (previas.length) pedidas = previas;                    // dos mensajes seguidos ("bloqueada" / "que mande otra")
      p = [];
      return;
    }
    if (x.k === 'A' && p.some(function (y) { return y.k === 'A' && y.cuenta.clave === x.cuenta.clave; })) return;   // repetida
    p.push(x);
  });
  var cuentas = p.filter(function (x) { return x.k === 'A'; });
  if (!cuentas.length) return pedidas.length ? { tipo: 'dudosa', cuentas: pedidas, motivo: 'cambio' } : null;
  if (cuentas.length === 1) return { tipo: 'una', cuenta: cuentas[0].cuenta };
  // monto antes de cada cuenta vs monto después: el que deje más cuentas con monto (empate: antes)
  var asignar = function (modo) {
    var usados = {};
    return cuentas.map(function (a, ia) {
      var pos = p.indexOf(a), desde = ia ? p.indexOf(cuentas[ia - 1]) : -1;
      var hasta = ia < cuentas.length - 1 ? p.indexOf(cuentas[ia + 1]) : p.length;
      var cand = modo === 'antes' ? p.slice(desde + 1, pos).reverse() : p.slice(pos + 1, hasta);
      var m = cand.filter(function (x) { return x.k === 'M' && !usados[p.indexOf(x)]; })[0];
      if (m) usados[p.indexOf(m)] = 1;
      return m || null;
    });
  };
  var cuantos = function (a) { return a.filter(function (m) { return m && !m.resto; }).length * 2 + a.filter(Boolean).length; };
  var antes = asignar('antes'), despues = asignar('despues');
  var elegido = cuantos(despues) > cuantos(antes) ? despues : antes;
  if (!elegido.some(Boolean)) {
    return mitad ? { tipo: 'varias', mitad: true, partes: cuentas.map(function (a) { return { cuenta: a.cuenta, monto: null }; }) }
                 : { tipo: 'dudosa', cuentas: cuentas.map(function (a) { return a.cuenta; }) };
  }
  return { tipo: 'varias', partes: cuentas.map(function (a, i) { return { cuenta: a.cuenta, monto: elegido[i] }; }) };
}

/**
 * Las partes en ARS para el total del comprobante: "100" con 150 mil de total son 100 mil; "lo demás" (o la única
 * sin monto) se lleva lo que falta; montos en Bs se pasan con la tasa; en $ se reparte en proporción.
 * { partes: [{ cuenta, ars }] } o { error }.
 */
function ajustarReparto_(r, total, tasa) {
  var partes = r.partes, n = partes.length;
  var tasas = typeof tasa === 'object' && tasa ? tasa : { neta: tasa }, neta = tasas.neta;
  // Pesos por dólar con TUS tasas de ahora: "120 usdt" = 120 × tu USDT VES en Bs, pasado a pesos con tu tasa neta
  // (así la ganancia queda en el total: el resto se lleva lo que sobra de total × neta). Sin esa tasa, lo que le
  // cotizaste en la charla. "$" va a la tasa que eligió el cliente ("usdt"/"bcv").
  var arsPor = function (u) {
    var cual = u === 'usdt' ? 'USDT' : tasas.base;
    if (cual === 'USDT') return tasas.usdt > 0 && neta > 0 ? tasas.usdt / neta : tasas.arsUsdt || 0;
    if (cual === 'BCV') return tasas.usd > 0 && neta > 0 ? tasas.usd / neta : tasas.arsBcv || 0;
    return tasas.arsUsd || 0;                                      // una sola cotización, sin decir a qué tasa
  };
  var proporcion = function (pesos) {
    var tot = pesos.reduce(function (s, v) { return s + v; }, 0), acum = 0;
    return pesos.map(function (v, i) { var a = i < n - 1 ? Math.round(total * v / tot) : total - acum; acum += a; return a; });
  };
  if (r.mitad) return { partes: proporcion(partes.map(function () { return 1; })).map(function (a, i) { return { cuenta: partes[i].cuenta, ars: a }; }) };
  var vals = partes.map(function (p) { return p.monto && !p.monto.resto ? { v: p.monto.valor, u: p.monto.unidad } : null; });
  var suma = function (a) { return a.reduce(function (s, v) { return s + (v || 0); }, 0); };
  var cerrar = function (a) {                         // a: ARS o null; la única que falta se lleva el resto
    var faltan = a.filter(function (v) { return v === null; }).length;
    if (faltan === 1 && total - suma(a) > 0) a = a.map(function (v) { return v === null ? total - suma(a) : v; });
    return a.every(function (v) { return v > 0; }) && Math.abs(suma(a) - total) < Math.max(1, total * 0.002) ? a.map(Math.round) : null;
  };
  var enArs = function (x, mil) {
    if (!x) return null;
    if (x.u === 'bs') return neta > 0 ? x.v / neta : -1;
    if (x.u === 'usd' || x.u === 'usdt') return arsPor(x.u) > 0 ? Math.round(x.v * arsPor(x.u)) : -1;
    return mil && x.v < 1000 ? x.v * 1000 : x.v;
  };
  var ok = cerrar(vals.map(function (x) { return enArs(x, false); })) ||
           cerrar(vals.map(function (x) { return enArs(x, true); }));            // "100 pesos" = 100 mil
  if (ok && Math.abs(suma(ok) - total) >= 1) ok[n - 1] += total - suma(ok);       // redondeo de Bs → ARS
  if (!ok && vals.every(Boolean) && vals.every(function (x) { return x.u === 'usd' || x.u === 'usdt'; })) {
    ok = proporcion(vals.map(function (x) { return x.v; }));                     // "20$ a esta y 10$ a esta"
  }
  if (!ok) {
    return { error: 'mandó ' + n + ' cuentas con ' + vals.map(function (x) {
      return x ? fmtEntero_(x.v) + (x.u === 'usd' ? ' $' : x.u === 'usdt' ? ' USDT' : x.u === 'bs' ? ' Bs' : '') : '?';
    }).join(' + ') + ' y el comprobante es de ' + fmtEntero_(total) + ' ARS' };
  }
  return { partes: partes.map(function (p, i) { return { cuenta: p.cuenta, ars: ok[i] }; }) };
}

/**
 * Todo junto, sin planilla: eventos + fotos de comprobantes + montos → { id → resultado }. buscar(ref) da la cuenta
 * que el cliente nombró sin mandar los datos ("a mi cuenta", "a mi viejo"), o null.
 * Varios comprobantes de la misma operación que se divide ("120 usdt a mi cuenta y el resto a mi viejo" con dos
 * transferencias de 175 mil): se reparte el TOTAL en el primero ({ tipo: 'reparto', partes, junto: [ids] }) y los
 * demás quedan { tipo: 'junto', con: id del primero }: un pago por cuenta, no uno por comprobante.
 */
function analizarEventos_(eventos, fotos, montos, tasa, buscar) {
  var segs = segmentosConversacion_(eventos, fotos), r = {}, hechos = {};
  Object.keys(segs).forEach(function (id) {
    var seg = segs[id];
    if (hechos[id]) return;
    seg.ids.forEach(function (i) { hechos[i] = 1; });
    var faltan = [], piezas = [];
    seg.piezas.forEach(function (x) {
      if (x.k !== 'R') { piezas.push(x); return; }
      var c = buscar ? buscar(x.ref) : null;
      if (c) piezas.push({ k: 'A', cuenta: c, nombrada: true });
      else { faltan.push(x.ref); piezas.push({ k: 'F', ref: x.ref }); }
    });
    // la que nombró y no está: si después mandó una cuenta sin monto, es esa
    piezas.forEach(function (x, i) {
      if (x.k !== 'F') return;
      for (var j = i + 1; j < piezas.length; j++) {
        if (piezas[j].k === 'M' || piezas[j].k === 'C') return;   // después de una corrección ya es otra cuenta
        if (piezas[j].k === 'A' && !piezas[j].nombrada) { x.k = 'A'; x.cuenta = piezas[j].cuenta; piezas.splice(j, 1); faltan.splice(faltan.indexOf(x.ref), 1); return; }
      }
    });
    var x = resolverPiezas_(piezas.filter(function (p) { return p.k !== 'F'; }), seg.mitad);
    var hayMontos = piezas.some(function (p) { return p.k === 'M'; });
    // 21/12: si nombró a alguien por nombre y apellido y no está, se avisa (no se marca la de siempre callado)
    var nombradoSinCuenta = faltan.some(function (f) { return f.quien === 'nombre'; }) && !x;
    if (faltan.length && (hayMontos || nombradoSinCuenta || (x && x.tipo !== 'una'))) {
      var conocidas = x ? (x.cuenta ? [x.cuenta] : (x.partes || []).map(function (p) { return p.cuenta; }).concat(x.cuentas || [])) : [];
      x = { tipo: 'error', cuentas: conocidas,
            error: 'no tengo la cuenta de ' + faltan.map(textoReferencia_).join(' ni de ') + ' en la Agenda: pedile los datos' };
    }
    if (!x) return;
    var total = seg.ids.reduce(function (s, i) { return s + (montos[i] || 0); }, 0);
    if (x.tipo === 'varias') {
      var aj = ajustarReparto_(x, total, tasa);
      x = aj.error ? { tipo: 'error', error: aj.error, cuentas: x.partes.map(function (p) { return p.cuenta; }) }
                   : { tipo: 'reparto', partes: aj.partes };
    }
    if (x.tipo !== 'reparto' || seg.ids.length === 1) { seg.ids.forEach(function (i) { r[i] = x; }); return; }
    // 15/12: una sola operación, un solo reparto: la primera tarjeta lleva el total y los pagos ("120 usdt a mi
    // cuenta y el resto a mi viejo" con 2 × 175 mil = 2 transferencias, no 3); las demás van con ella
    x.junto = seg.ids.slice(1);
    r[seg.ids[0]] = x;
    seg.ids.slice(1).forEach(function (i) { r[i] = { tipo: 'junto', con: seg.ids[0] }; });
  });
  return r;
}

// ---------- dónde se guarda ----------
// Lo calculado va a la caché (6 h; si se pierde, se vuelve a calcular). Lo que decidiste vos ("No dividir" o un
// reparto pegado en la página) va a Propiedades, para que no lo pise el cálculo. Confirmar o Deshacer borra las dos.

function leerOp_(id) {
  var g = propsBot_().getProperty('REPARTO_' + id) ||
          CacheService.getScriptCache().get('REPARTO_' + id);
  return g ? JSON.parse(g) : null;
}

function guardarOp_(id, x, tuyo) {
  if (tuyo) propsBot_().setProperty('REPARTO_' + id, JSON.stringify(x));
  else CacheService.getScriptCache().put('REPARTO_' + id, JSON.stringify(x), 21600);
}

function borrarOp_(id) {
  propsBot_().deleteProperty('REPARTO_' + id);
  try { CacheService.getScriptCache().remove('REPARTO_' + id); } catch (e) { /* caché sin remove en pruebas */ }
}

function esTuya_(id) {
  return !!propsBot_().getProperty('REPARTO_' + id);
}

// ---------- con la planilla ----------

/** Filas de Intake del teléfono de las últimas REPARTO_HORAS, en orden. */
function filasIntakeDe_(tel) {
  var sh = hojaIntake_();
  if (sh.getLastRow() < 2) return [];
  var limite = Date.now() - REPARTO_HORAS * 3600000, t = String(tel);
  return sh.getRange(2, 1, sh.getLastRow() - 1, 6).getValues().filter(function (f) {
    return String(f[1]) === t && fechaIntake_(f[0]) > limite;
  }).sort(function (a, b) { return fechaIntake_(a[0]) - fechaIntake_(b[0]); });
}

/** Comprobantes en ARS del teléfono de las últimas REPARTO_HORAS (para ubicar sus fotos en la conversación). */
function comprobantesDe_(tel) {
  var datos = hojaMovimientos_().getDataRange().getValues(), limite = Date.now() - REPARTO_HORAS * 3600000, r = [];
  for (var i = 1; i < datos.length; i++) {
    var d = datos[i];
    if (String(d[C.TELEFONO - 1]) !== String(tel) || !d[C.ID - 1]) continue;
    if (String(d[C.MONEDA - 1]).trim().toUpperCase() !== 'ARS' || !(Number(d[C.MONTO - 1]) > 0)) continue;
    var f = d[C.RECIBIDO - 1] instanceof Date ? d[C.RECIBIDO - 1].getTime() : 0;
    if (f < limite) continue;
    r.push({ id: String(d[C.ID - 1]), t: f, estado: String(d[C.ESTADO - 1]).trim(), nombre: String(d[C.NOMBRE - 1] || tel),
             monto: Number(d[C.MONTO - 1]), institucion: String(d[C.INSTITUCION - 1] || ''), ref: d[C.REFERENCIA - 1],
             confianza: d[C.CONFIANZA - 1], driveId: String(d[C.DRIVE_ID - 1] || ''),
             hora: Utilities.formatDate(d[C.RECIBIDO - 1], Session.getScriptTimeZone(), 'HH:mm') });
  }
  return r.sort(function (a, b) { return a.t - b.t; });
}

/** { índice de evento → id } emparejando cada comprobante con la foto del cliente más cercana en el tiempo. */
function fotosDeComprobantes_(eventos, comps) {
  var fotos = {}, usadas = {};
  comps.forEach(function (c) {
    var mejor = null;
    eventos.forEach(function (e) {
      if (!e.foto || e.yo || usadas[e.i]) return;
      var d = Math.abs(e.t - c.t);
      if (d <= REPARTO_FOTO_MIN * 60000 && (!mejor || d < mejor.d)) mejor = { e: e, d: d };
    });
    if (mejor) { fotos[mejor.e.i] = c.id; usadas[mejor.e.i] = 1; }
  });
  return fotos;
}

/** Calcula lo de cada comprobante del teléfono: { id → resultado (ver arriba) }. */
function analizarTelefono_(tel) {
  var comps = comprobantesDe_(tel);
  if (!comps.length) return {};
  var ev = eventosDeIntake_(filasIntakeDe_(tel)), montos = {};
  comps.forEach(function (c) { montos[c.id] = c.monto; });
  var cliente = comps[comps.length - 1].nombre, suyas = null, john = null;
  var buscar = function (ref) {                                   // se lee solo si el cliente nombra una cuenta
    if (!suyas) { var cs = cuentasDelCliente_(cliente); suyas = (cs.reciente ? [cs.reciente] : []).concat(cs.otras); }
    if (!john) john = agendaJohn_();
    var c = buscarReferencia_(ref, cliente, suyas, john);
    // 23/12 (en la AGENDA solo "lucia"): el nombre es obligatorio en los datos. Si la cuenta tiene menos
    // nombre que el que dijo el cliente ("Lucia Gil"), va el del cliente.
    if (c && ref.quien === 'nombre' && palabrasNombre_(c.titular).length < ref.nombre.length) {
      c = Object.assign({}, c, { titular: ref.texto || mayusculaInicial_(ref.nombre.join(' ')) });
    }
    return c;
  };
  return analizarEventos_(ev, fotosDeComprobantes_(ev, comps), montos, tasasReparto_(ev), buscar);
}

/**
 * Tasas para pasar dólares a pesos: neta, Bs por USDT y BCV, la que eligió el cliente en la charla ("Usdt") y, de
 * respaldo si falta una tasa, lo que le cotizaste ("180 usd" → "345.900 pesos a tasa USDT" = 1.921,67 por dólar).
 */
function tasasReparto_(eventos) {
  var t = { neta: tasaNetaActual_() };
  var dolares = (eventos || []).some(function (e) { return !e.yo && /\b(usdt?|usdc|dolar(es)?|verdes)\b|\$/i.test(e.texto); });
  if (!dolares) return t;
  try { t.usdt = tasaUsdtActual_(); } catch (e) { /* 22_Intake.gs */ }
  try { var x = tasasIntake_(); t.usd = x.usd; if (!t.usdt) t.usdt = x.usdt; } catch (e) { /* sin BCV */ }
  var pedido = 0;
  (eventos || []).forEach(function (e) {
    var l = sinTildes_(e.texto);
    if (e.yo) {
      if (!pedido) return;
      var re = /(\d{1,3}(?:\.\d{3})+|\d{4,})\s*pesos(?:\s*\(?a tasa (usdt|bcv)\)?)?/g, m;
      while ((m = re.exec(l))) {
        var ars = Number(m[1].replace(/\./g, '')) / pedido;
        if (m[2] === 'usdt') t.arsUsdt = ars; else if (m[2] === 'bcv') t.arsBcv = ars; else t.arsUsd = ars;
      }
      return;
    }
    var d = l.match(/(\d{1,5}(?:[.,]\d{1,2})?)\s*(usdt|usdc|usd|dolares|dolar|verdes|\$)/) || l.match(/\$\s*(\d{1,5})(?![\d.,])/);
    if (d && Number(d[1].replace(',', '.')) > 0) pedido = Number(d[1].replace(',', '.'));
    if (/usdt|binance|paralelo/.test(l)) t.base = 'USDT';
    else if (/\bbcv\b|oficial/.test(l)) t.base = 'BCV';
  });
  return t;
}

/**
 * Con cada tanda nueva (del cliente o tuya): recalcula los comprobantes sin confirmar del teléfono y, si a alguno le
 * cambió la cuenta o el reparto, lo guarda y reenvía su tarjeta. Las cuentas nuevas quedan en la Agenda.
 */
function revisarOperacionesDe_(tel) {
  var comps = comprobantesDe_(tel).filter(function (c) { return c.estado === E_LEID; });
  if (!comps.length) return 0;
  var res = analizarTelefono_(tel), props = propsBot_(), reenviadas = 0;
  comps.forEach(function (c) {
    if (esTuya_(c.id)) return;                                 // "No dividir" o reparto pegado: decidiste vos
    var x = res[c.id];
    if (!x) return;
    var antes = leerOp_(c.id), json = JSON.stringify(x);
    if (antes && JSON.stringify(antes) === json) return;
    guardarOp_(c.id, x, false);
    guardarCuentasDe_(c.nombre, x);
    if (props.getProperty('CTA_ELEGIDA_' + c.id)) return;      // elegiste la cuenta en la página: la tarjeta no cambia
    // la tarjeta otra vez solo si cambia lo que ya mostraba. Si recién ahora llegó la cuenta y es una sola, hace falta
    // solo si la tarjeta ya salió (17/12, Klei: la cuenta llegó un minuto después y la tarjeta quedó sin ella)
    if (!antes && x.tipo === 'una' && !CacheService.getScriptCache().get('TARJETA_' + c.id)) return;
    avisarComprobanteNtfy_(c, tasaNetaActual_(), false);
    reenviadas++;
  });
  return reenviadas;
}

function guardarCuentasDe_(cliente, x) {
  var cuentas = x.cuenta ? [x.cuenta] : (x.partes || []).map(function (p) { return p.cuenta; }).concat(x.cuentas || []);
  if (!cuentas.length) return;
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(5000)) return;
  try { cuentas.forEach(function (c) { guardarCuenta_(cliente, c, 'mensaje'); }); } finally { lock.releaseLock(); }
}

/** Lo guardado para el comprobante; si no hay nada, lo calcula (al armar la tarjeta). null si no se sabe. */
function operacionDe_(id) {
  if (!id) return null;
  var g = leerOp_(id);
  if (g) return g;
  try {
    var f = filaPorId_(hojaMovimientos_(), id);
    var tel = f && f.datos[C.TELEFONO - 1];
    if (!tel) return null;
    var x = analizarTelefono_(tel)[id];
    if (!x) return null;
    guardarOp_(id, x, false);
    guardarCuentasDe_(String(f.datos[C.NOMBRE - 1] || tel), x);
    return x;
  } catch (e) {
    logError_('REPARTO', id + ' | ' + (e.message || e));
    return null;
  }
}

/** La cuenta que el cliente mandó para ESTE comprobante (o null): la usa destinoDelCliente_. */
function cuentaDelComprobante_(id) {
  var x = operacionDe_(id);
  return x && x.tipo === 'una' ? x.cuenta : null;
}

/**
 * El reparto de una operación para la tarjeta, la página, Mercantil y Binance:
 * { partes: [{ n, cuenta, ars, bs }] }, { error }, { dudosa: [cuentas] } o null si no se divide.
 */
function repartoDe_(id) {
  var x = operacionDe_(id);
  if (!x) return null;
  if (x.tipo === 'error') return { error: x.error };
  if (x.tipo === 'dudosa') return { dudosa: x.cuentas, cambio: x.motivo === 'cambio' };
  if (x.tipo === 'junto') return { con: x.con };
  if (x.tipo !== 'reparto') return null;
  var tasa = tasaComprobante_(id);   // 9_P2P.gs: la de cuando llegó
  var r = { partes: x.partes.map(function (p, i) { return { n: i + 1, cuenta: p.cuenta, ars: p.ars, bs: bsAEnviar_(p.ars, tasa) }; }) };
  if (x.junto && x.junto.length) r.junto = x.junto;
  return r;
}

/** "16:47" del comprobante (Recibido), o su id si no lo encuentro. */
function horaComprobante_(id) {
  try {
    var f = filaPorId_(hojaMovimientos_(), id), d = f && f.datos[C.RECIBIDO - 1];
    return d instanceof Date ? Utilities.formatDate(d, Session.getScriptTimeZone(), 'HH:mm') : String(id);
  } catch (e) { return String(id); }
}

/** Una parte del reparto (n desde 1), o null. */
function parteReparto_(id, n) {
  var r = repartoDe_(id);
  return r && r.partes && r.partes[n - 1] || null;
}

/** Pegaste un mensaje en la página: si reparte, se divide la operación. Devuelve el resultado guardado o null. */
function repartoPegado_(id, texto, total) {
  var x = resolverPiezas_(piezasDeMensaje_(texto), esMitad_(texto));
  if (!x || x.tipo === 'una') return null;
  if (x.tipo === 'dudosa') return { tipo: 'error', error: 'veo ' + x.cuentas.length + ' cuentas pero ningún monto' };
  var aj = ajustarReparto_(x, total, tasasReparto_([{ yo: false, texto: texto }]));
  var r = aj.error ? { tipo: 'error', error: aj.error, cuentas: x.partes.map(function (p) { return p.cuenta; }) }
                   : { tipo: 'reparto', partes: aj.partes };
  if (!aj.error) guardarOp_(id, r, true);
  return r;
}

function cortaCuenta_(c) {
  return (c.tipo === 'PM' ? 'PM ' : 'Transf ') + (BANCOS_VE[c.banco] || c.banco) + ' …' + String(c.numero).slice(-4);
}

/** "1) 50.000 ARS = 28.250 Bs → PM Provincial …1723" */
function lineaParte_(p) {
  return p.n + ') ' + fmtEntero_(p.ars) + ' ARS = ' + fmtEntero_(p.bs) + ' Bs → ' + cortaCuenta_(p.cuenta);
}

/** Para la columna Destino al confirmar: "50.000 ARS → PM 0108 … | 100.000 ARS → PM 0102 …". */
function textoReparto_(r) {
  return r.partes.map(function (p) { return fmtEntero_(p.ars) + ' ARS → ' + textoCuenta_(p.cuenta); }).join(' | ');
}

/** Botón "✖ No dividir" de la página: la operación vuelve a una sola cuenta y no se vuelve a dividir sola. */
function quitarRepartoWeb(k, id) {
  if (k !== claveNext_()) throw new Error('No autorizado');
  guardarOp_(id, { tipo: 'no' }, true);
  return { ok: true, msg: 'Listo: ya no se divide. Recargá la página.' };
}

/** Botones de cada parte en la página: accion = 'mercantil' | 'binance'. */
function parteWeb(k, id, n, accion) {
  if (k !== claveNext_()) throw new Error('No autorizado');
  var r = accion === 'mercantil' ? pagarPmDesdeNtfy_(id, n) : armarDesdeNtfy_(id, n);
  var ok = r === 'ok';
  return { ok: ok, msg: 'Pago ' + n + ': ' + (ok ? (accion === 'mercantil' ? 'pagando por Mercantil' : 'armando en Binance') +
                                                   ', mirá el teléfono.'
                                                 : r === 'ya estaba' || r === 'ya estaba armando' ? 'ya lo mandé recién.'
                                                 : 'no se armó (' + r + '), mirá el aviso en ntfy.') };
}

/** El bloque de la página con las partes (o el aviso si no se pudo dividir). '' si no se divide. */
function htmlReparto_(id) {
  var r = repartoDe_(id);
  if (!r) return '';
  var esc = escHtml_;
  if (r.error) return '<div class="c"><p class="av">⚠️ No pude dividir: ' + esc(r.error) + '. Elegí la cuenta abajo o ' +
                      'pegá el reparto en "Otra cuenta".</p></div>';
  if (r.con) return '<div class="c"><p class="av">Es la misma operación que la de ' + esc(horaComprobante_(r.con)) +
                    ': se paga entera desde esa pre-orden (un pago por cuenta). Confirmala allá y esta se confirma sola.</p></div>';
  if (r.dudosa) return '<div class="c"><p class="av">⚠️ ' + (r.cambio
      ? 'Pediste otra cuenta y todavía no llegó (la de antes: ' + r.dudosa.map(cortaCuenta_).map(esc).join(', ') + ').'
      : 'Mandó ' + r.dudosa.length + ' cuentas sin decir cuánto a cada una (' + r.dudosa.map(cortaCuenta_).map(esc).join(', ') +
        '). Elegí una abajo, o pegá en "Otra cuenta" el reparto con los montos.') + '</p></div>';
  return '<div class="c out"><p class="t">DIVIDIDO EN ' + r.partes.length + ' PAGOS</p>' +
    (r.junto ? '<p class="s">Junta este comprobante con ' + r.junto.map(horaComprobante_).map(function (h) { return 'el de ' + esc(h); }).join(', ') +
               ' (misma operación): ' + fmtEntero_(r.partes.reduce(function (s, p) { return s + p.ars; }, 0)) + ' ARS en total.</p>' : '') +
    r.partes.map(function (p) {
      return '<div class="dt" style="display:block"><p style="margin:4px 0;font-size:20px"><b>' + p.n + ') ' +
        fmtEntero_(p.bs) + ' Bs</b> <span class="s">(' + fmtEntero_(p.ars) + ' ARS)</span></p>' + bloqueDatos_(lineasCuenta_(p.cuenta)) +
        '<div class="row">' + (pagaMercantil_(p.cuenta)
          ? '<button type="button" class="b bm" onclick="parte(this,' + p.n + ',\'mercantil\')">' +
            (p.cuenta.tipo === 'PM' ? '📲 PM ' : '🏦 Transf ') + p.n + '</button>' : '') +
        '<button type="button" class="b bn" onclick="parte(this,' + p.n + ',\'binance\')">✅ Binance ' + p.n + '</button></div>' +
        '</div>';
    }).join('') +
    '<p id="rp" class="ok"></p><button type="button" class="b b2" onclick="noDividir(this)">✖ No dividir</button></div>';
}
