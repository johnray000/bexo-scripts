/**
 * 20_DashboardP2P.gs — Calcula los números de la Brújula P2P (tablero P2P) y los entrega en JSON.
 *
 * - Lo pide el servidor del tablero en el VPS (vps/dashboard_p2p.py) cada 10 min:
 *   GET <url /exec>?dash=1&k=<DASH_TOKEN>   (la rama está en doGet, 9_P2P.gs)
 * - LEE Ordenes_P2P (esta planilla) y Movs UY (Registro BEXO). Solo escribe la hoja Revision_Brujula (22_RevisionBrujula.gs).
 * - Propiedades del script: DASH_TOKEN (la crea configurarTableroP2P) y DASH_CICLO_DESDE (dd/MM/yyyy),
 *   el día en que arrancó el ciclo UYU actual (si falta, toma los últimos 14 días). Al cerrar un ciclo, cambiala.
 *
 * Para probar desde el editor: ejecutá probarDashboardP2P y mirá el registro.
 */
var DASH_BYBIT_ANUNCIOS_H = 1;      // horas que vale el estado de tus anuncios de Bybit
var DASH_LIMITE_PENDIENTE = 150;     // USDT que se pueden deber antes de frenar la venta
var DASH_PENDIENTE_BAJO = 50;        // debajo de esto se puede bajar la venta
var DASH_MARGEN_MIN = 0.05;          // 5 % mínimo entre compra y venta
var DASH_CUPO_CUENTA = 120000;       // UYU por mes por cuenta
var DASH_CUPO_ANUAL = 12 * DASH_CUPO_CUENTA;   // UYU por año por cuenta: 12 meses al tope
var DASH_CUENTAS_UY = ['Prex', 'MercadoPago', 'OcaBlue', 'MiDinero', 'Itau'];
var DASH_SIN_ORDENES_MIN = 120;      // minutos sin órdenes en hora de movimiento para mover el precio
var DASH_HORA_DESDE = 10, DASH_HORA_HASTA = 23;
// OKX sin moneda (la API no la trae y el historial del teléfono no siempre llega): john opera OKX solo en UYU (24/11).
// Se cuentan como esta moneda, con monto = cantidad × último precio OKX conocido del mismo tipo, marcadas "supuesto".
// Vacío = no suponer (quedan como "sin moneda" y lo que debés se muestra como rango).
var DASH_OKX_SIN_MONEDA = '';

function dashboardP2PRespuesta_(p) {
  var salida = function (obj) {
    return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
  };
  var token = CONFIG.DASH_TOKEN;
  if (!token || p.k !== token) return salida({ error: 'no autorizado' });
  try {
    if (p.zelle === '1') return salida(zelleHistorial_());   // apartado "Zelle de confianza", solo cuando john busca
    var vivos = {};
    try { vivos = JSON.parse(p.vivos || '{}'); } catch (x) { vivos = {}; }
    // Botón "Actualizar ahora": antes de calcular, trae las órdenes de OKX de su API (si no se trajeron hace < 2 min).
    if (p.okx === '1' && typeof traerMovimientosOKX === 'function') {
      var ultOkx = +propsBot_().getProperty('ORDENES_ULTIMA_OKX') || 0;
      if (Date.now() - ultOkx > 120000) { try { traerMovimientosOKX(); } catch (e) { logError_('dashboard okx', e.message || e); } }
    }
    var okxVivos = {};
    try { okxVivos = JSON.parse(p.okxVivos || '{}'); } catch (x) { okxVivos = {}; }
    var radarBybit = null;   // null = el radar no anda; {} = anda y no ve ningún anuncio tuyo de Bybit
    if (p.radarBybit) { try { radarBybit = JSON.parse(p.radarBybit); } catch (x) { radarBybit = null; } }
    var radarBitget = null;   // tus anuncios de Bitget según el radar (solo llega si ve alguno)
    if (p.radarBitget) { try { radarBitget = JSON.parse(p.radarBitget); } catch (x) { radarBitget = null; } }
    return salida(dashboardP2P_(vivos, okxVivos, radarBybit, radarBitget));
  } catch (e) {
    logError_('dashboardP2P_', e.message || e);
    return salida({ error: String(e.message || e) });
  }
}

/**
 * Ejecutar UNA vez desde el editor: crea la clave DASH_TOKEN (si no existe) y escribe en el registro
 * la dirección completa que hay que pegar en el VPS cuando la pide dashboard_instalar.sh.
 */
function configurarTableroP2P() {
  var props = propsBot_();
  var token = props.getProperty('DASH_TOKEN');
  if (!token) {
    token = Utilities.getUuid().replace(/-/g, '');
    props.setProperty('DASH_TOKEN', token);
  }
  if (!props.getProperty('DASH_CICLO_DESDE')) props.setProperty('DASH_CICLO_DESDE', '03/11/2026');
  // La dirección es la /exec de la implementación web que actualiza subir.sh (la misma que usa WAHA), no la que
  // devuelve getUrl() desde el editor, que puede ser de otra implementación.
  Logger.log('Pegá esto en el VPS (cambiando ID por el de tu implementación, el "Deployed AKfycb..." de subir.sh):\n' +
             'https://script.google.com/macros/s/ID/exec?dash=1&k=' + token);
}

function probarDashboardP2P() {
  Logger.log(JSON.stringify(dashboardP2P_(), null, 1));
}

// ---------- lectura ----------

function dashNum_(x) {
  if (typeof x === 'number') return x;
  var s = String(x || '').trim();
  if (!s) return 0;
  return parseFloat(s.replace(/,/g, '')) || 0;
}

/** Date o texto "dd/MM/yyyy HH:mm[:ss]" → Date (o null). */
function dashFecha_(x) {
  if (x instanceof Date) return isNaN(x) ? null : x;
  var m = String(x || '').match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?/);
  if (!m) return null;
  return new Date(+m[3], +m[2] - 1, +m[1], +(m[4] || 0), +(m[5] || 0), +(m[6] || 0));
}

function dashLeerOrdenes_() {
  var sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(HOJA_ORDENES_P2P);
  if (!sh || sh.getLastRow() < 2) return [];
  var v = sh.getDataRange().getValues();
  var h = {};
  v[0].forEach(function (n, i) { h[n] = i; });
  var lista = v.slice(1).map(function (r, i) {
    return {
      ex: String(r[h['Exchange']] || ''),
      f: dashFecha_(r[h['Creada']]),
      tipo: String(r[h['Tipo']] || ''),
      cripto: String(r[h['Cripto']] || ''),
      cant: dashNum_(r[h['Cantidad']]),
      mon: String(r[h['Moneda']] || ''),
      monto: dashNum_(r[h['Monto']]),
      precio: dashNum_(r[h['Precio']]),
      contra: String(r[h['Contraparte']] || ''),
      estado: String(r[h['Estado']] || ''),
      rol: String(r[h['Rol']] || ''),
      ad: String(r[h['Anuncio']] || '').replace(/^'/, ''),
      orden: String(r[h['Orden']] || '').replace(/^'/, ''),
      fuente: String(r[h['Fuente']] || ''),
      refApi: String(r[h['Ref API']] || ''),
      refApp: String(r[h['Ref app']] || ''),
      fila: i + 2
    };
  }).filter(function (o) { return o.f; });
  if (DASH_OKX_SIN_MONEDA) dashSuponerOKX_(lista);
  return lista;
}

/** Completa las órdenes OKX sin moneda con DASH_OKX_SIN_MONEDA y el último precio OKX conocido del mismo tipo. */
function dashSuponerOKX_(lista) {
  var okx = lista.filter(function (o) { return o.ex === 'OKX'; }).sort(function (a, b) { return a.f - b.f; });
  var ultimo = {};
  okx.forEach(function (o) {
    if (o.mon) { if (o.precio) ultimo[o.tipo] = o.precio; return; }
    o.mon = DASH_OKX_SIN_MONEDA;
    o.supuesto = true;
    o.precio = ultimo[o.tipo] || 0;
  });
  // Si no había un precio OKX anterior: el último precio conocido en esa moneda, mismo tipo y cripto, de cualquier exchange.
  var otro = {};
  lista.filter(function (o) { return o.mon === DASH_OKX_SIN_MONEDA && !o.supuesto && o.precio; })
    .sort(function (a, b) { return a.f - b.f; })
    .forEach(function (o) { otro[o.tipo + o.cripto] = o.precio; });
  okx.forEach(function (o) {
    if (!o.supuesto) return;
    if (!o.precio) o.precio = otro[o.tipo + o.cripto] || 0;
    o.monto = Math.round(o.cant * o.precio * 100) / 100;
  });
}

/**
 * Para el apartado "Zelle de confianza" de la Brújula (vps/zelle_confianza.py). Solo órdenes completadas de Binance:
 *   conocidos: { apodo: [cuántas órdenes, última en ms] } en cualquier moneda (sin los apodos tapados "ABC***" de la API)
 *   ordenes:   las de USDT en USD, una por una
 */
function zelleHistorial_() {
  var conocidos = {}, ordenes = [];
  dashLeerOrdenes_().forEach(function (o) {
    if (o.ex !== 'Binance' || o.estado !== 'Completada') return;
    var ms = o.f.getTime();
    if (o.contra && o.contra.indexOf('***') < 0) {
      var c = conocidos[o.contra] || (conocidos[o.contra] = [0, 0]);
      c[0]++;
      c[1] = Math.max(c[1], ms);
    }
    if (o.mon === 'USD' && o.cripto === 'USDT') {
      ordenes.push({ orden: o.orden, f: ms, tipo: o.tipo, monto: o.monto, precio: o.precio, contra: o.contra, rol: o.rol, ad: o.ad });
    }
  });
  return { conocidos: conocidos, ordenes: ordenes };
}

function dashLeerMovsUY_() {
  if (!CONFIG.REGISTRO_BEXO_ID) return [];
  var sh = SpreadsheetApp.openById(CONFIG.REGISTRO_BEXO_ID).getSheetByName(HOJA_MOVS_UY);
  if (!sh || sh.getLastRow() < 2) return [];
  return sh.getRange(2, 1, sh.getLastRow() - 1, 4).getValues().map(function (r) {
    return { f: dashFecha_(r[0]), monto: dashNum_(r[1]), nombre: String(r[2] || ''), cta: String(r[3] || '') };
  }).filter(function (m) { return m.f && m.monto > 0; });
}

/** Lo facturado en el año contra el tope anual: sale de C1 de "Facturar UY" ("tope anual 2026: 1,000,000 / 1,600,000"). */
function dashTopeAnual_() {
  try {
    var sh = CONFIG.REGISTRO_BEXO_ID && SpreadsheetApp.openById(CONFIG.REGISTRO_BEXO_ID).getSheetByName('Facturar UY');
    var m = sh && String(sh.getRange('C1').getDisplayValue()).match(/(\d{4})\s*:\s*([\d.,]+)\s*\/\s*([\d.,]+)/);
    if (!m) return null;
    var num = function (t) { return +t.replace(/\D/g, ''); };
    return num(m[3]) ? { anio: m[1], usado: num(m[2]), limite: num(m[3]), pct: Math.round(num(m[2]) / num(m[3]) * 100) } : null;
  } catch (e) { logError_('dashTopeAnual_', e.message || e); return null; }
}

// ---------- cálculo ----------

function dashP_(lista) {   // precio promedio ponderado
  var q = 0, m = 0;
  lista.forEach(function (o) { q += o.cant; m += o.monto; });
  return q ? m / q : 0;
}
function dashR_(x, d) { var k = Math.pow(10, d || 2); return Math.round(x * k) / k; }
function dashHace_(min) { return min === null ? 'esta semana' : 'hace ' + (min < 90 ? min + ' min' : Math.round(min / 60) + ' h'); }
function dashTxt_(x) { return (Math.round(x * 100) / 100).toFixed(2).replace('.', ','); }   // 41,90 para los textos

/**
 * vivos: precios en vivo de TUS anuncios de Binance, que manda el servidor del VPS (Apps Script no llega a Binance).
 * { "<n° de anuncio>": {tipo:'Compra'|'Venta', cripto, precio, puesto, total, mejor, visible} }
 */
function dashboardP2P_(vivos, okxVivos, radarBybit, radarBitget) {
  vivos = vivos || {};
  var ahora = new Date();
  var zona = Session.getScriptTimeZone();
  var ords = dashLeerOrdenes_();
  var ok = ords.filter(function (o) { return o.estado === 'Completada' && o.cant > 0; });
  var esUYU = function (o) { return o.mon === 'UYU'; };

  // Ciclo UYU
  var desde = dashFecha_(CONFIG.DASH_CICLO_DESDE) || new Date(ahora.getTime() - 14 * 864e5);
  var enCiclo = ok.filter(function (o) { return esUYU(o) && o.f >= desde; });
  var ventas = enCiclo.filter(function (o) { return o.tipo === 'Venta'; });
  var compras = enCiclo.filter(function (o) { return o.tipo === 'Compra'; });
  var vendido = ventas.reduce(function (s, o) { return s + o.cant; }, 0);
  var recomprado = compras.reduce(function (s, o) { return s + o.cant; }, 0);
  var pVenta = dashP_(ventas), pCompra = dashP_(compras);
  var pendiente = vendido - recomprado;
  // Órdenes del ciclo sin moneda (OKX sin historial completo): no sé si son UYU, así que el pendiente es un rango.
  var dudosas = ok.filter(function (o) { return !o.mon && o.f >= desde; });
  var dudaVenta = dudosas.filter(function (o) { return o.tipo === 'Venta'; }).reduce(function (s, o) { return s + o.cant; }, 0);
  var dudaCompra = dudosas.filter(function (o) { return o.tipo === 'Compra'; }).reduce(function (s, o) { return s + o.cant; }, 0);
  var ganUYU = pVenta && pCompra ? Math.min(recomprado, vendido) * (pVenta - pCompra) : 0;
  var dias = Math.max(1, Math.round((ahora - desde) / 864e5));
  // Días trabajados: días del ciclo con al menos una orden UYU completada (los días parados no bajan el promedio).
  var diasTrab = {};
  enCiclo.forEach(function (o) { diasTrab[Utilities.formatDate(o.f, zona, 'yyyyMMdd')] = 1; });
  var nTrab = Object.keys(diasTrab).length;

  // Precios de hoy: venta = la última venta UYU; compra = promedio del ciclo (o la última si no hay ciclo)
  var uyuOk = ok.filter(esUYU).sort(function (a, b) { return b.f - a.f; });
  var ultVenta = uyuOk.filter(function (o) { return o.tipo === 'Venta'; })[0];
  var ultCompra = uyuOk.filter(function (o) { return o.tipo === 'Compra'; })[0];
  var ventaHoy = ultVenta ? ultVenta.precio : pVenta;
  var compraHoy = pCompra || (ultCompra ? ultCompra.precio : 0);
  var techo = ventaHoy / (1 + DASH_MARGEN_MIN);
  var piso = compraHoy * (1 + DASH_MARGEN_MIN);

  // Anuncios (deducidos de las órdenes UYU de los últimos 7 días)
  var hace7 = new Date(ahora.getTime() - 7 * 864e5);
  // Un renglón por exchange × tipo × cripto. En Binance no se agrupa por n° de anuncio: Binance a veces cierra el
  // anuncio (sin límite) y crea otro con otro número. Solo cuentan las órdenes de TUS anuncios (Rol = Anunciante).
  var claveAnuncio = function (o) { return o.ex + '|' + o.tipo + '|' + o.cripto; };
  var esMio = function (o) { return o.ex !== 'Binance' || o.rol === 'Anunciante'; };
  var porAnuncio = {};
  ords.filter(function (o) { return esUYU(o) && esMio(o) && o.f >= hace7 && o.estado !== 'Cancelada'; })
    .sort(function (a, b) { return b.f - a.f; })
    .forEach(function (o) {
      var k = claveAnuncio(o);
      if (!porAnuncio[k]) porAnuncio[k] = { ex: o.ex, tipo: o.tipo, cripto: o.cripto, precio: o.precio, ultima: o.f, hoy: 0 };
      if (Utilities.formatDate(o.f, zona, 'yyyyMMdd') === Utilities.formatDate(ahora, zona, 'yyyyMMdd')) porAnuncio[k].hoy++;
    });
  // N° de anuncios de Binance de los últimos 30 días: el VPS los usa solo para aprender cuál es tu usuario.
  var hace30 = new Date(ahora.getTime() - 30 * 864e5);
  var misAnunciosBinance = {};
  ords.filter(function (o) { return o.ex === 'Binance' && o.rol === 'Anunciante' && o.ad && esUYU(o) && o.f >= hace30; })
    .forEach(function (o) { if (!misAnunciosBinance[o.ad]) misAnunciosBinance[o.ad] = { tipo: o.tipo, cripto: o.cripto }; });
  // Precio en vivo (clave "Venta|USDT"): pisa el de la última orden. Un anuncio visible sin órdenes esta semana
  // también aparece. Un grupo "no visible" solo se muestra si tuvo órdenes esta semana.
  Object.keys(vivos).forEach(function (g) {
    var v = vivos[g] || {};
    var k = 'Binance|' + g;
    if (!porAnuncio[k]) {
      if (v.visible === false) return;
      porAnuncio[k] = { ex: 'Binance', tipo: v.tipo, cripto: v.cripto, precio: v.precio, ultima: null, hoy: 0 };
    }
    var a = porAnuncio[k];
    a.vivo = true;
    a.visible = v.visible !== false;
    a.revisados = v.revisados || null;
    if (a.visible) {
      a.precio = +v.precio || a.precio; a.puesto = v.puesto; a.total = v.total; a.completo = v.completo !== false;
      a.mejor = v.mejor; a.metodos = v.metodos || []; a.cuantos = v.cuantos || 1;
    }
  });
  // Estado de tus anuncios fuera de Binance. g = "Compra|USDT" -> {activo, precio, puesto, total, mejor}.
  //   Bybit: el teléfono manda tus anuncios con la API de Bybit (bybit_ordenes.py, cada 4 h o con "Actualizar ahora").
  //   OKX: el VPS busca tu apodo en el listado público de OKX (cada 10 min).
  // Un grupo que no está en el mapa queda sin estado ("no sé"): nunca se apaga por falta de dato.
  var aplicarEstado = function (ex, grupos, hace, publico) {   // publico = sale de mirar el listado público
    Object.keys(grupos).forEach(function (g) {   // anuncio activo sin órdenes esta semana: también aparece
      var x = grupos[g];
      if (x.activo && !porAnuncio[ex + '|' + g]) porAnuncio[ex + '|' + g] = { ex: ex, tipo: g.split('|')[0], cripto: g.split('|')[1], precio: x.precio, ultima: null, hoy: 0 };
    });
    Object.keys(porAnuncio).forEach(function (k) {
      var a = porAnuncio[k], x = grupos[a.tipo + '|' + a.cripto];
      if (a.ex !== ex || !x) return;
      a.estado = x.activo ? 'activo' : 'pausado';
      a.estadoHace = Math.round(hace * 10) / 10;
      a.publico = !!publico || ex === 'OKX';
      if (x.activo && x.precio) { a.precio = +x.precio; a.puesto = x.puesto || null; a.total = x.total || null; a.mejor = x.mejor || null; }
    });
  };
  var bybitAds = null;
  try { bybitAds = JSON.parse(propsBot_().getProperty('BYBIT_ANUNCIOS') || 'null'); } catch (e) { bybitAds = null; }
  var bybitHace = bybitAds && bybitAds.cuando ? (ahora.getTime() - bybitAds.cuando) / 36e5 : null;
  // El estado de tus anuncios de Bybit llega cada 10 min (el VPS se lo pide al teléfono). Más de 1 h viejo no se usa:
  // un anuncio que apagaste seguiría saliendo como activo (01/12, el de EUR).
  // Si el radar anda, manda lo que se ve en el listado público de Bybit (como OKX): la API de Bybit dice "en línea"
  // aunque el anuncio no aparezca (sin saldo, cuenta fuera de línea). 02/12: el radar los daba apagados y acá activos.
  if (radarBybit) {
    var rGrupos = {};
    ['Compra|USDT', 'Venta|USDT', 'Compra|USDC', 'Venta|USDC'].forEach(function (g) {
      var v = radarBybit[g + '|UYU'];
      rGrupos[g] = v && v.visible ? { activo: true, precio: +v.precio, puesto: v.puesto, total: v.total, mejor: v.mejor } : { activo: false };
    });
    aplicarEstado('Bybit', rGrupos, 0, true);
  } else if (bybitAds && Array.isArray(bybitAds.lista) && bybitHace !== null && bybitHace < DASH_BYBIT_ANUNCIOS_H) {
    var bGrupos = {};
    bybitAds.lista.forEach(function (x) {
      if (x.fiat !== 'UYU' || (x.cripto !== 'USDT' && x.cripto !== 'USDC')) return;
      var g = x.tipo + '|' + x.cripto;
      if (!bGrupos[g]) bGrupos[g] = { activo: false };   // la lista es completa: sin uno activo = pausado
      if (x.estado === 'activo' && !bGrupos[g].activo) bGrupos[g] = { activo: true, precio: x.precio };
    });
    // Un grupo sin ningún anuncio en la lista también está apagado (la lista de Bybit trae todos tus anuncios).
    ['Compra|USDT', 'Venta|USDT', 'Compra|USDC', 'Venta|USDC'].forEach(function (g) { if (!bGrupos[g]) bGrupos[g] = { activo: false }; });
    aplicarEstado('Bybit', bGrupos, bybitHace);
  }
  // Bitget: lo que ve el radar en el listado público (08/12). Sin dato del radar, sin estado ("no sé").
  if (radarBitget) {
    var tGrupos = {};
    ['Compra|USDT', 'Venta|USDT', 'Compra|USDC', 'Venta|USDC'].forEach(function (g) {
      var v = radarBitget[g + '|UYU'];
      tGrupos[g] = v && v.visible ? { activo: true, precio: +v.precio, puesto: v.puesto, total: v.total, mejor: v.mejor } : { activo: false };
    });
    aplicarEstado('Bitget', tGrupos, 0, true);
  }
  var oGrupos = {};
  Object.keys(okxVivos || {}).forEach(function (g) {
    if (g.split('|').length > 2) return;   // "Compra|ETH|ARS": otras monedas, van abajo como anuncio sin sugerencia
    var v = okxVivos[g] || {};
    oGrupos[g] = v.visible ? { activo: true, precio: +v.precio, puesto: v.puesto, total: v.total, mejor: v.mejor } : { activo: false };
  });
  aplicarEstado('OKX', oGrupos, 0);
  // "258" si el pendiente es seguro; "258 a 330" si hay órdenes sin moneda que podrían ser UYU.
  var pMin = Math.round(pendiente - dudaCompra), pMax = Math.round(pendiente + dudaVenta);
  var pendTxt = pMin === pMax ? String(pMin) : pMin + ' a ' + pMax;
  var hora = +Utilities.formatDate(ahora, zona, 'H');
  var horaActiva = hora >= DASH_HORA_DESDE && hora <= DASH_HORA_HASTA;
  var anuncios = Object.keys(porAnuncio).map(function (k) {
    var a = porAnuncio[k];
    var min = a.ultima ? Math.round((ahora - a.ultima) / 60000) : null;
    if (a.vivo && !a.visible) {
      // No adivinamos: puede estar pausado, sin saldo, oculto por filtros de Binance, o cerrado.
      return { ex: a.ex, tipo: a.tipo, cripto: a.cripto, precio: dashR_(a.precio), accion: 'No sé', nuevo: null,
               porque: 'No está en el listado público de Binance' + (a.revisados ? ' (revisé los ' + a.revisados + ')' : '') +
                       ': pausado, sin saldo o fuera de línea. El precio es el de la última orden.',
               minUltima: min, hoy: a.hoy, vivo: false, fuente: 'orden' };
    }
    if (a.estado === 'pausado') {
      return { ex: a.ex, tipo: a.tipo, cripto: a.cripto, precio: dashR_(a.precio), accion: 'Pausado', nuevo: null,
               porque: a.publico ? 'No está en el listado público de ' + a.ex + ': pausado, sin saldo o fuera de línea.'
                 : a.ex + ' dice que no tenés este anuncio activo (dato de hace ' + a.estadoHace + ' h).',
               minUltima: min, hoy: a.hoy, vivo: false, fuente: 'orden', estado: 'pausado', estadoHace: a.estadoHace };
    }
    var quieto = horaActiva && (min === null || min >= DASH_SIN_ORDENES_MIN);
    var r = { accion: 'Mantener', nuevo: a.precio, porque: '' };
    if (a.tipo === 'Compra') {
      if (pendiente > DASH_LIMITE_PENDIENTE || quieto) {
        var paso = pendiente > DASH_LIMITE_PENDIENTE ? 0.10 : 0.05;
        var n = Math.min(a.precio + paso, techo);
        if (n > a.precio + 0.004) {
          r = { accion: 'Subir', nuevo: n, porque: pendiente > DASH_LIMITE_PENDIENTE
            ? ''   // lo que debés y el techo van una sola vez, arriba de la tabla
            : 'Sin órdenes ' + dashHace_(min) + ' en hora de movimiento.' };
        } else {
          r.porque = 'Ya estás en el techo (' + dashTxt_(techo) + '): subir más no deja margen.';
        }
      } else if (pendiente < DASH_PENDIENTE_BAJO) {
        r = { accion: 'Bajar', nuevo: a.precio - 0.10, porque: 'Ya casi no debés USDT: podés comprar más barato.' };
      } else {
        r.porque = 'Va entrando.';
      }
    } else {
      if (pendiente > DASH_LIMITE_PENDIENTE) {
        r.porque = '';   // "no bajes la venta" va arriba de la tabla
      } else if (pendiente < DASH_PENDIENTE_BAJO && quieto) {
        var nv = Math.max(a.precio - 0.05, piso);
        if (nv < a.precio - 0.004) r = { accion: 'Bajar', nuevo: nv, porque: 'Sin ventas ' + dashHace_(min) + ' y debés poco. Piso ' + dashTxt_(piso) + '.' };
        else r.porque = 'Ya estás en el piso (' + dashTxt_(piso) + ').';
      } else {
        r.porque = quieto ? 'Quieto, pero primero recomprá lo que debés.' : 'Va vendiendo.';
      }
    }
    return { ex: a.ex, tipo: a.tipo, cripto: a.cripto, precio: dashR_(a.precio), accion: r.accion,
             nuevo: dashR_(r.nuevo), porque: r.porque, minUltima: min, hoy: a.hoy,
             vivo: !!a.vivo, puesto: a.puesto || null, total: a.total || null, completo: a.completo !== false,
             mejor: a.mejor || null, metodos: a.metodos || null, cuantos: a.cuantos || null,
             fuente: a.visible ? 'vivo' : a.estado === 'activo' ? 'anuncio' : 'orden', estado: a.estado || null, estadoHace: a.estadoHace || null };
  }).sort(function (a, b) { return (a.tipo === b.tipo ? 0 : a.tipo === 'Compra' ? -1 : 1) || a.ex.localeCompare(b.ex); });
  // Anuncios en otras monedas (VES, ARS…) o en BTC/ETH: se muestran para que sepas que están prendidos, pero sin
  // sugerencia de precio (la cuenta de cuánto debés y el techo son de USDT/USDC en UYU).
  //   Bybit: tu lista de anuncios (la manda el teléfono). OKX: el VPS busca tu apodo en esos listados públicos.
  var otras = {};
  var otraFila = function (ex, tipo, cripto, fiat, precio, hace, extra) {
    var k = ex + '|' + tipo + '|' + cripto + '|' + fiat;
    if (otras[k]) return;
    var ult = ords.filter(function (o) { return o.ex === ex && o.mon === fiat && o.tipo === tipo && o.cripto === cripto && o.estado !== 'Cancelada'; })
      .sort(function (a, b) { return b.f - a.f; })[0];
    var min = ult && ult.f >= hace7 ? Math.round((ahora - ult.f) / 60000) : null;
    otras[k] = 1;
    var r = { ex: ex, tipo: tipo, cripto: cripto, fiat: fiat, precio: dashR_(+precio), accion: 'Info', nuevo: null,
      porque: '',
      minUltima: min, hoy: 0, vivo: true, fuente: 'anuncio', estado: 'activo', estadoHace: Math.round(hace * 10) / 10 };
    Object.keys(extra || {}).forEach(function (c) { r[c] = extra[c]; });
    anuncios.push(r);
  };
  if (radarBybit) {
    Object.keys(radarBybit).forEach(function (g) {
      var p3 = g.split('|'), v = radarBybit[g] || {};
      if (p3.length < 3 || !v.visible || (p3[2] === 'UYU' && (p3[1] === 'USDT' || p3[1] === 'USDC'))) return;
      otraFila('Bybit', p3[0], p3[1], p3[2], v.precio, (+v.haceMin || 0) / 60, { puesto: v.puesto || null, total: v.total || null, mejor: v.mejor || null });
    });
  } else if (bybitAds && Array.isArray(bybitAds.lista) && bybitHace !== null && bybitHace < DASH_BYBIT_ANUNCIOS_H) {
    bybitAds.lista.forEach(function (x) {
      if (!x.fiat || x.estado !== 'activo') return;
      if (x.fiat === 'UYU' && (x.cripto === 'USDT' || x.cripto === 'USDC')) return;
      otraFila('Bybit', x.tipo, x.cripto, x.fiat, x.precio, bybitHace);
    });
  }
  Object.keys(radarBitget || {}).forEach(function (g) {
    var p3 = g.split('|'), v = radarBitget[g] || {};
    if (p3.length < 3 || !v.visible || (p3[2] === 'UYU' && (p3[1] === 'USDT' || p3[1] === 'USDC'))) return;
    otraFila('Bitget', p3[0], p3[1], p3[2], v.precio, (+v.haceMin || 0) / 60, { puesto: v.puesto || null, total: v.total || null, mejor: v.mejor || null });
  });
  Object.keys(okxVivos || {}).forEach(function (g) {
    var p3 = g.split('|'), v = okxVivos[g] || {};
    if (p3.length < 3 || !v.visible) return;
    otraFila('OKX', p3[0], p3[1], p3[2], v.precio, (+v.haceMin || 0) / 60, { puesto: v.puesto || null, total: v.total || null, mejor: v.mejor || null });
  });

  // Rutas
  var ultimas = function (filtro, n) {
    return ok.filter(filtro).sort(function (a, b) { return b.f - a.f; }).slice(0, n || 5);
  };
  var ars = ultimas(function (o) { return o.mon === 'ARS' && o.tipo === 'Compra'; });
  var ves = ultimas(function (o) { return o.mon === 'VES' && o.tipo === 'Venta'; });
  var usdc = ultimas(function (o) { return o.mon === 'UYU' && o.tipo === 'Compra' && o.cripto === 'USDC'; }, 3);
  var arsSemana = ok.filter(function (o) { return o.mon === 'ARS' && o.tipo === 'Compra' && o.f >= hace7; })
    .reduce(function (s, o) { return s + o.monto; }, 0);
  var vesSemana = ok.filter(function (o) { return o.mon === 'VES' && o.tipo === 'Venta' && o.f >= hace7; })
    .reduce(function (s, o) { return s + o.cant; }, 0);

  // Mapa de calor: órdenes completadas de los últimos 28 días, día × hora (8 a 23)
  var hace28 = new Date(ahora.getTime() - 28 * 864e5);
  var calor = [];
  for (var d = 0; d < 7; d++) { calor.push([]); for (var hh = 8; hh <= 23; hh++) calor[d].push(0); }
  ok.filter(function (o) { return o.f >= hace28; }).forEach(function (o) {
    var dia = (+Utilities.formatDate(o.f, zona, 'u')) - 1;   // 1 = lunes
    var h = +Utilities.formatDate(o.f, zona, 'H');
    if (h >= 8) calor[dia][h - 8]++;
  });

  // Mapa de calor v2: solo UYU, últimas 8 semanas, USDT por día × hora (8 a 23), ventas y compras por separado.
  var hace56 = new Date(ahora.getTime() - 56 * 864e5);
  var vacio = function () { var m = []; for (var d2 = 0; d2 < 7; d2++) { m.push([]); for (var h2 = 8; h2 <= 23; h2++) m[d2].push(0); } return m; };
  // Un mapa por moneda (ruta): UYU primero, después las demás por volumen. Así se puede seguir si las rutas chicas crecen.
  var mapa = { semanas: 8, rutas: {}, orden: [],
               ahora: { dia: (+Utilities.formatDate(ahora, zona, 'u')) - 1, hora: +Utilities.formatDate(ahora, zona, 'H') } };
  var volRuta = {};
  ok.filter(function (o) { return o.f >= hace56 && o.mon; }).forEach(function (o) {
    var dia = (+Utilities.formatDate(o.f, zona, 'u')) - 1, h = +Utilities.formatDate(o.f, zona, 'H');
    var r = mapa.rutas[o.mon] || (mapa.rutas[o.mon] = { venta: vacio(), compra: vacio(), ventaN: vacio(), compraN: vacio(), fuera: 0 });
    volRuta[o.mon] = (volRuta[o.mon] || 0) + o.cant;
    if (h < 8) { r.fuera++; return; }   // de madrugada: se cuenta aparte
    var k = o.tipo === 'Venta' ? 'venta' : 'compra';
    r[k][dia][h - 8] = dashR_(r[k][dia][h - 8] + o.cant);
    r[k + 'N'][dia][h - 8]++;
  });
  mapa.orden = Object.keys(mapa.rutas).sort(function (a, b) { return a === 'UYU' ? -1 : b === 'UYU' ? 1 : volRuta[b] - volRuta[a]; });

  // Cupo de cuentas UYU (mes actual) y conciliación
  var movs = [];
  var errMovs = '';
  try { movs = dashLeerMovsUY_(); } catch (e) { errMovs = String(e.message || e); }
  var mes = Utilities.formatDate(ahora, zona, 'yyyyMM');
  var movsAnio = movs.filter(function (m) { return Utilities.formatDate(m.f, zona, 'yyyy') === mes.slice(0, 4); });
  var cupo = DASH_CUENTAS_UY.map(function (c) {
    var usado = movs.filter(function (m) { return m.cta === c && Utilities.formatDate(m.f, zona, 'yyyyMM') === mes; })
      .reduce(function (s, m) { return s + m.monto; }, 0);
    var anual = movsAnio.filter(function (m) { return m.cta === c; }).reduce(function (s, m) { return s + m.monto; }, 0);
    return { cta: c, usado: Math.round(usado), pct: Math.round(usado / DASH_CUPO_CUENTA * 100),
             anual: Math.round(anual), pctAnual: Math.round(anual / DASH_CUPO_ANUAL * 100) };
  });
  var primerMov = movsAnio.reduce(function (mn, m) { return !mn || m.f < mn ? m.f : mn; }, null);
  var ultMov = movs.reduce(function (mx, m) { return !mx || m.f > mx ? m.f : mx; }, null);

  // Datos faltantes / avisos
  var avisos = [];
  var okxSupuestas = ords.filter(function (o) { return o.supuesto && o.f >= desde; }).length;
  if (okxSupuestas) avisos.push({ nivel: 'warn', texto: okxSupuestas + ' órdenes OKX del ciclo sin moneda: las cuento como ' + DASH_OKX_SIN_MONEDA +
    ' con el último precio de OKX (supuesto, no comprobado).' });
  // Las órdenes OKX sin moneda se avisan en "Cómo van tus cuentas" (con la fila de cada una), no acá.
  // Hasta cuándo hay órdenes cargadas de cada exchange: lo que pasó después todavía no entra en las cuentas.
  var props = propsBot_();
  // Bitget entra cuando ya llegó alguna subida de órdenes o hay órdenes suyas (08/12).
  var conBitget = !!props.getProperty('ORDENES_ULTIMA_BITGET') || ords.some(function (o) { return o.ex === 'Bitget'; });
  var cargadas = ['Binance', 'OKX', 'Bybit'].concat(conBitget ? ['Bitget'] : []).map(function (ex) {
    var u = ords.filter(function (o) { return o.ex === ex; }).reduce(function (mx, o) { return !mx || o.f > mx ? o.f : mx; }, null);
    var hs = u ? (ahora - u) / 36e5 : null;
    return { ex: ex, hasta: u ? Utilities.formatDate(u, zona, 'dd/MM HH:mm') : '', horas: hs === null ? null : Math.round(hs) };
  });
  // Cuándo llegó la última subida de cada fuente (no la última orden: si no operaste, la orden es vieja pero la
  // subida es reciente). Binance y Bybit las sube el teléfono cada 4 h; OKX la trae el Apps Script cada 4 h.
  var subidas = [['Binance', 'ORDENES_ULTIMA_SUBIDA'], ['Bybit', 'ORDENES_ULTIMA_BYBIT'], ['OKX', 'ORDENES_ULTIMA_OKX'],
                 ['OKX app', 'ORDENES_ULTIMA_OKX_APP']].concat(conBitget ? [['Bitget', 'ORDENES_ULTIMA_BITGET']] : []).map(function (x) {
    var ms = +props.getProperty(x[1]) || 0;
    var hs = ms ? (ahora - ms) / 36e5 : null;
    return { fuente: x[0], hace: hs === null ? null : Math.round(hs * 10) / 10,
             cuando: ms ? Utilities.formatDate(new Date(ms), zona, 'dd/MM HH:mm') : '',
             atrasada: x[0] !== 'OKX app' && hs !== null && hs > 5 };   // sin dato todavía = no se marca
  });
  var atrasadas = subidas.filter(function (x) { return x.atrasada; });
  atrasadas.forEach(function (x) {
    avisos.push({ nivel: 'bad', de: 'subida', ex: x.fuente, texto: x.fuente + ': ' + (x.hace === null ? 'nunca llegó una subida de órdenes.' :
      'la última subida de órdenes fue hace ' + (x.hace < 48 ? Math.round(x.hace) + ' h' : Math.round(x.hace / 24) + ' días') + ' (' + x.cuando +
      '). Lo que hiciste después no está en ningún número.') });
  });
  cargadas.forEach(function (c) {
    // Si la subida de ese exchange llegó hace poco, una orden vieja quiere decir que no operaste ahí: no es aviso.
    var sub = subidas.filter(function (x) { return x.fuente === c.ex; })[0];
    if (sub && sub.hace !== null && sub.hace <= 5) return;   // la subida anda: no operaste ahí (ej. Binance con el anuncio suspendido)
    if (c.horas === null || c.horas >= 24) avisos.push({ nivel: 'warn', de: 'orden', ex: c.ex, texto: c.ex + ': ' + (c.horas === null ? 'sin órdenes cargadas.' : 'la última orden cargada es de hace ' + c.horas + ' h.') });
  });

  // (02/12) Ya no hay alarma "Faltan órdenes": la ganancia de remesas sale de Movimientos y john también paga con Bs
  // propios, sin ninguna venta en Bs. Si el teléfono no sube, lo dice la subida atrasada de cada exchange.

  // Balance de toda la rueda desde el inicio del ciclo: USDT/USDC que entraron y salieron por cada moneda.
  var rueda = {};
  ok.filter(function (o) { return o.f >= desde && o.mon; }).forEach(function (o) {
    var m = rueda[o.mon] || (rueda[o.mon] = { mon: o.mon, entro: 0, salio: 0, fiatPagado: 0, fiatCobrado: 0, n: 0 });
    if (o.tipo === 'Compra') { m.entro += o.cant; m.fiatPagado += o.monto; } else { m.salio += o.cant; m.fiatCobrado += o.monto; }
    m.n++;
  });
  var ruedaLista = Object.keys(rueda).map(function (k) {
    var m = rueda[k];
    return { mon: m.mon, entro: dashR_(m.entro), salio: dashR_(m.salio), neto: dashR_(m.entro - m.salio), ordenes: m.n,
             pCompra: m.entro ? dashR_(m.fiatPagado / m.entro, 2) : null, pVenta: m.salio ? dashR_(m.fiatCobrado / m.salio, 2) : null };
  }).sort(function (a, b) { return (b.entro + b.salio) - (a.entro + a.salio); });
  var sinMoneda = ok.filter(function (o) { return o.f >= desde && !o.mon; });
  // Cómo va cada vuelta: arbitraje por moneda y remesas de clientes BEXO (ver 24_RemesasBrujula.gs).
  var tasasNeta = dashLeerTasasNeta_();
  var clasif = dashClasificarRemesas_(ok, desde, dashLeerClientesRemesa_(desde, ahora), tasasNeta);
  // Ganancias: clasifica las últimas 7 semanas (o todo el ciclo, si es más largo) para saber qué venta fue remesa.
  var desdeGan = new Date(Math.min(ahora.getTime() - 49 * 864e5, desde.getTime()));
  var clasifGan = desdeGan < desde ? dashClasificarRemesas_(ok, desdeGan, dashLeerClientesRemesa_(desdeGan, ahora), tasasNeta) : clasif;
  var ganancias = null;
  var arsCli = dashLeerClientesRemesa_(desdeGan, ahora, 'ARS');
  try { ganancias = dashGanancias_(ok, ahora, zona, desde, clasifGan.esRemesa, tasasNeta, dashLeerClientesRemesa_(desdeGan, ahora, 'VES'),
    arsCli); } catch (e) { logError_('dashGanancias_', e.message || e); }
  // Estado de los datos: de dónde sale cada número y hasta cuándo está al día.
  var datos = (function () {
    var rem = (arsCli || []).filter(function (c) { return c.f >= desde && !/john ray/i.test(c.nombre); });
    var ult = rem.reduce(function (mx, c) { return !mx || c.f > mx ? c.f : mx; }, null);
    var tas = tasasNeta && tasasNeta.length ? tasasNeta[tasasNeta.length - 1].f : null;
    return { remesas: rem.length,
             ultimaRemesa: ult ? Utilities.formatDate(ult, zona, 'dd/MM HH:mm') : '',
             tasas: tas ? Utilities.formatDate(tas, zona, 'dd/MM HH:mm') : '', tasasHoras: tas ? Math.round((ahora - tas) / 36e5) : null };
  })();
  // Una sola cuenta de ganancia para toda la página: la tarjeta UYU usa la misma parte UYU que la tarjeta Ganancias.
  if (ganancias && pVenta) ganUYU = ganancias.cicloPartes.uyu * pVenta;
  var vueltas = clasif.vueltas;
  if (clasif.aviso) avisos.push({ nivel: 'warn', texto: clasif.aviso });
  if (errMovs) avisos.push({ nivel: 'bad', de: 'movsuy', texto: 'No pude leer Movs UY: ' + errMovs });
  else if (ultMov) {
    var dm = Math.round((ahora - ultMov) / 864e5);
    if (dm >= 3) avisos.push({ nivel: 'warn', de: 'movsuy', texto: 'Movs UY tiene depósitos hasta hace ' + dm + ' días: cupos y conciliación pueden estar atrasados.' });
  }
  if (!CONFIG.DASH_CICLO_DESDE) avisos.push({ nivel: 'warn', texto: 'Sin fecha de inicio de ciclo (DASH_CICLO_DESDE): uso los últimos 14 días.' });
  if (!avisos.length) avisos.push({ nivel: 'ok', texto: 'Todo cargado al día.' });

  var salida = {
    generado: ahora.toISOString(),
    generadoTexto: Utilities.formatDate(ahora, zona, 'dd/MM HH:mm'),
    ciclo: {
      desde: Utilities.formatDate(desde, zona, 'dd/MM'), dias: dias,
      vendido: dashR_(vendido), recomprado: dashR_(recomprado), pendiente: dashR_(pendiente),
      pendienteMin: dashR_(pendiente - dudaCompra), pendienteMax: dashR_(pendiente + dudaVenta),
      dudosas: dudosas.length, dudaVenta: dashR_(dudaVenta), dudaCompra: dashR_(dudaCompra),
      limitePendiente: DASH_LIMITE_PENDIENTE,
      pVenta: dashR_(pVenta), pCompra: dashR_(pCompra),
      gananciaUYU: Math.round(ganUYU), gananciaUSD: pVenta ? dashR_(ganUYU / pVenta, 0) : 0,
      porDiaUSD: pVenta ? dashR_(ganUYU / pVenta / dias, 1) : 0,
      diasTrabajados: nTrab,
      porDiaTrabajadoUSD: pVenta && nTrab ? dashR_(ganUYU / pVenta / nTrab, 1) : 0,
      // Por cada 100 USDT vendidos y recomprados (vuelta cerrada): no depende de cuántos días trabajaste.
      por100USD: pVenta && pCompra ? dashR_(100 * (pVenta - pCompra) / pVenta, 2) : 0
    },
    punta: {
      compra: dashR_(compraHoy), venta: dashR_(ventaHoy), techo: dashR_(techo), piso: dashR_(piso),
      margen: compraHoy ? dashR_((ventaHoy / compraHoy - 1) * 100, 1) : 0, minimo: DASH_MARGEN_MIN * 100
    },
    anuncios: anuncios,
    misPrecios: dashMisPrecios_(ok, ahora),
    bitget: dashBitget_(zona, ords, ahora),
    okxNeto: dashOkxNeto_(ords, ahora, zona),
    okxComerciante: dashOkxComerciante_(ords, ahora, zona),
    misAnunciosBinance: misAnunciosBinance,
    rutas: {
      uyu: { margen: pCompra ? dashR_((pVenta / pCompra - 1) * 100, 1) : 0, gananciaUSD: pVenta ? dashR_(ganUYU / pVenta, 0) : 0 },
      ars: { precio: dashR_(dashP_(ars), 1), semanaARS: Math.round(arsSemana) },
      ves: { precio: dashR_(dashP_(ves), 1), semanaUSDT: dashR_(vesSemana, 0) },
      remesas: dashRemesas_(dashP_(ars), dashP_(ves), vesSemana, ganancias ? ganancias.rem7 : null),
      usdc: { precio: dashR_(dashP_(usdc)), margen: usdc.length && ventaHoy ? dashR_((ventaHoy / dashP_(usdc) - 1) * 100, 1) : 0 }
    },
    calor: calor,
    mapa: mapa,
    clientes: dashClientesBexo_(ahora, zona),
    cotejoMercantil: typeof cotejoMercantilGuardado_ === 'function' ? cotejoMercantilGuardado_() : null,   // 27_CotejoMercantil.gs
    pagadoresBybit: (function () { try { return pagadoresBybit_({ ordenes: ords, ahora: ahora, zona: zona }); } catch (e) { logError_('pagadoresBybit_', e.message || e); return null; } })(),   // 28_PagadoresBybit.gs
    ganancias: ganancias,
    cuentas: (function () { try { return dashCuentas_(ords, ok, ahora, zona, desde, tasasNeta, pVenta); } catch (e) { logError_('dashCuentas_', e.message || e); return null; } })(),
    cupo: { limite: DASH_CUPO_CUENTA, limiteAnual: DASH_CUPO_ANUAL, cuentas: cupo, facturado: dashTopeAnual_(),
            anualDesde: primerMov ? Utilities.formatDate(primerMov, zona, 'dd/MM') : null },
    cargadas: cargadas,
    subidas: subidas,
    vueltas: vueltas,
    sinUnir: clasif.sinUnir,
    rueda: { lista: ruedaLista, neto: dashR_(ruedaLista.reduce(function (s, m) { return s + m.neto; }, 0)),
             sinMoneda: sinMoneda.length, sinMonedaUSDT: dashR_(sinMoneda.reduce(function (s, o) { return s + (o.tipo === 'Compra' ? o.cant : -o.cant); }, 0)) },
    // Las últimas 10 órdenes tal como las leyó el tablero, para comprobarlas de memoria.
    ultimasOrdenes: ords.slice().sort(function (a, b) { return b.f - a.f; }).slice(0, 10).map(function (o) {
      return { fecha: Utilities.formatDate(o.f, zona, 'dd/MM HH:mm'), ex: o.ex, tipo: o.tipo, cripto: o.cripto, cant: dashR_(o.cant),
               mon: o.mon, monto: dashR_(o.monto), precio: dashR_(o.precio, 3), estado: o.estado, supuesto: !!o.supuesto };
    }),
    movsHasta: ultMov ? Utilities.formatDate(ultMov, zona, 'dd/MM') : '',
    datos: datos,
    avisos: avisos
  };
  // Revisión de los datos (22_RevisionBrujula.gs): no se muestra en la página, la lee Claude cuando algo falla.
  if (typeof revisarBrujula_ === 'function') {
    try { salida.revision = revisarBrujula_(ords, salida, desde, ahora, zona); } catch (e) { salida.revision = [{ estado: 'mal', prueba: 'revisión', detalle: String(e.message || e) }]; }
  }
  return salida;
}

/**
 * Tus precios recientes por moneda y punta, para las tarjetas de margen (19/12): promedio ponderado de tus órdenes
 * USDT/USDC completadas en las últimas 24 h; si no hubo, las de 72 h (marcadas con horas: 72).
 * { UYU: { Compra: {precio, n, usdt, hace, horas}, Venta: {...}, ultCompra: {precio, hace, ex}, ultVenta: {...} }, VES: ..., ARS: ... }.
 * hace = minutos desde la última. ultCompra/ultVenta: tu última orden de esa punta, de cuando sea.
 */
function dashMisPrecios_(ok, ahora) {
  var out = {};
  ['UYU', 'VES', 'ARS'].forEach(function (mon) {
    out[mon] = {};
    ['Compra', 'Venta'].forEach(function (tipo) {
      var de = ok.filter(function (o) { return o.mon === mon && o.tipo === tipo && o.monto > 0 && o.cant > 0 &&
        (!o.cripto || o.cripto === 'USDT' || o.cripto === 'USDC') && o.f <= ahora; });
      [24, 72].some(function (h) {
        var l = de.filter(function (o) { return ahora - o.f <= h * 36e5; });
        if (!l.length) return false;
        var m = 0, c = 0, ult = 0;
        l.forEach(function (o) { m += o.monto; c += o.cant; ult = Math.max(ult, +o.f); });
        out[mon][tipo] = { precio: dashR_(m / c, m / c >= 100 ? 2 : 3), n: l.length, usdt: Math.round(c), hace: Math.round((ahora - ult) / 6e4), horas: h };
        return true;
      });
      var ult = de.reduce(function (x, o) { return !x || o.f > x.f ? o : x; }, null);   // la última, de cuando sea
      if (ult) out[mon]['ult' + tipo] = { precio: dashR_(ult.monto / ult.cant, ult.monto / ult.cant >= 100 ? 2 : 3), hace: Math.round((ahora - ult.f) / 6e4), ex: ult.ex };
    });
  });
  return out;
}

/**
 * Hitos para habilitar anuncios en Bitget. La hoja Bitget_Hitos la llena sola bitget_hitos.py desde el teléfono
 * (API de Bitget, cada 4 horas con telefono/subir.sh), vía doPost → recibirBitgetHitos_. Se usa la última fila con datos.
 * Columnas: Fecha | Órdenes completadas | Usuarios únicos | Tasa de finalización % | Volumen neto USDT | Alta de la cuenta
 */
/**
 * Hito "Comerciante Super en OKX" (la API P2P de OKX es solo para Super y Diamond). OKX rechazó el pedido de
 * noviembre por poca actividad reciente (pedía "operar activamente 1 mes"). Se mide con tus órdenes de OKX en
 * Ordenes_P2P de los últimos 30 días: cantidad, días parejos (3 o más órdenes) y ritmo de la última semana.
 * La tasa de finalización no se calcula acá: la hoja no dice quién canceló cada orden (la verdadera la ves en OKX).
 */
var DASH_OKX_PEDIR = '27/12/2026';   // fecha para volver a pedir (un mes de actividad pareja)
var DASH_OKX_META = { ordenes: 80, diasParejos: 25, porDia: 3 };
function dashOkxComerciante_(ords, ahora, zona) {
  try {
    var hace30 = new Date(ahora.getTime() - 30 * 864e5), hace7 = new Date(ahora.getTime() - 7 * 864e5);
    var okx = ords.filter(function (o) { return o.ex === 'OKX' && o.f >= hace30; });
    var hechas = okx.filter(function (o) { return o.estado === 'Completada'; });
    var porDia = {};
    hechas.forEach(function (o) { var k = Utilities.formatDate(o.f, zona, 'yyyyMMdd'); porDia[k] = (porDia[k] || 0) + 1; });
    var parejos = Object.keys(porDia).filter(function (k) { return porDia[k] >= DASH_OKX_META.porDia; }).length;
    var semana = hechas.filter(function (o) { return o.f >= hace7; }).length;
    var pedir = dashFecha_(DASH_OKX_PEDIR);
    var faltan = pedir ? Math.max(0, Math.ceil((pedir - ahora) / 864e5)) : null;
    var ultima = hechas.length ? hechas.reduce(function (a, o) { return o.f > a ? o.f : a; }, hechas[0].f) : null;
    return {
      ordenes: hechas.length, diasConOrden: Object.keys(porDia).length, diasParejos: parejos,
      porDiaSemana: dashR_(semana / 7, 1), canceladas: okx.length - hechas.length,
      meta: DASH_OKX_META, pedir: DASH_OKX_PEDIR.slice(0, 5), faltanDias: faltan,
      // A este ritmo (última semana), cuántas órdenes tendrías en los 30 días antes de la fecha para pedir
      proyeccion: Math.round(semana / 7 * 30),
      ultima: ultima ? Utilities.formatDate(ultima, zona, 'dd/MM HH:mm') : null
    };
  } catch (e) {
    logError_('dashOkxComerciante_', e.message || e);
    return null;
  }
}

/**
 * Hito "Volver a publicar compra en UYU en OKX" (17/12). OKX pide, para el anuncio de COMPRA en UYU, un
 * "volumen de trading neto" de 1.500 USD en los últimos 6 meses: la diferencia entre lo que vendiste y lo que
 * compraste en P2P, solo en UYU y solo órdenes completadas (la app dice "compra X o vende Y", o sea, en valor
 * absoluto). Comprar y vender parejo se anula, y cada día salen de la cuenta las órdenes de hace 6 meses: por eso
 * un día deja de andar sin que hayas cambiado nada. Se calcula con tus órdenes OKX de Ordenes_P2P (USDT y USDC
 * cuentan como USD); el número exacto lo da OKX al crear el anuncio y se actualiza cada hora.
 */
var DASH_OKX_NETO_META = 1500;
function dashOkxNeto_(ords, ahora, zona) {
  try {
    var desde = new Date(ahora.getTime()); desde.setMonth(desde.getMonth() - 6);
    var en7 = new Date(desde.getTime() + 7 * 864e5);
    var uyu = ords.filter(function (o) {
      return o.ex === 'OKX' && o.estado === 'Completada' && o.mon === 'UYU' && o.f >= desde && o.f <= ahora &&
        /^USD[TC]$/.test(o.cripto);
    });
    var suma = function (lista, tipo) { return lista.filter(function (o) { return o.tipo === tipo; }).reduce(function (a, o) { return a + o.cant; }, 0); };
    var venta = suma(uyu, 'Venta'), compra = suma(uyu, 'Compra'), dif = venta - compra;
    var quedan = uyu.filter(function (o) { return o.f >= en7; });
    var dif7 = suma(quedan, 'Venta') - suma(quedan, 'Compra');
    var hace7 = new Date(ahora.getTime() - 7 * 864e5), semana = uyu.filter(function (o) { return o.f >= hace7; });
    var meta = DASH_OKX_NETO_META;
    return {
      venta: dashR_(venta), compra: dashR_(compra), neto: dashR_(Math.abs(dif)), meta: meta,
      // Lo mismo que te ofrece OKX: vender esto más, o comprar esto más (lo que pase primero).
      vender: dashR_(Math.max(0, meta - dif)), comprar: dashR_(Math.max(0, meta + dif)),
      // Si no operás en OKX UYU, en 7 días salen de la cuenta las órdenes de hace 6 meses y quedás en esto.
      neto7: dashR_(Math.abs(dif7)),
      // Lo que sale de la cuenta en los próximos 7 días (ventas viejas): hay que venderlo de nuevo además de lo que falta.
      caida7: dashR_(Math.max(0, dif - dif7)),
      // Tu ritmo en OKX UYU de los últimos 7 días
      venta7: dashR_(suma(semana, 'Venta')), compra7: dashR_(suma(semana, 'Compra')),
      desde: Utilities.formatDate(desde, zona, 'dd/MM/yyyy'), ordenes: uyu.length
    };
  } catch (e) {
    logError_('dashOkxNeto_', e.message || e);
    return null;
  }
}

function dashBitget_(zona, ords, ahora) {
  try {
    var sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName('Bitget_Hitos');
    if (!sh || sh.getLastRow() < 2) return null;
    var v = sh.getRange(sh.getLastRow(), 1, 1, 6).getValues()[0];
    var fecha = v[0] instanceof Date ? v[0] : null;
    if (!fecha) return null;
    var num = function (x) { return typeof x === 'number' ? x : +String(x).replace(',', '.') || 0; };
    // Después de los hitos: ¿te toman los anuncios? Tus órdenes de Bitget completadas en los últimos 7 días.
    var hace7 = new Date(ahora.getTime() - 7 * 864e5);
    var bg = (ords || []).filter(function (o) { return o.ex === 'Bitget' && o.estado === 'Completada'; });
    var ult = bg.reduce(function (a, o) { return !a || o.f > a ? o.f : a; }, null);
    var sem = bg.filter(function (o) { return o.f >= hace7; });
    return {
      cargado: Math.round(fecha.getTime() / 1000),
      ordenes: num(v[1]), usuarios: num(v[2]), tasa: num(v[3]), volumen: num(v[4]),
      semana: { compras: sem.filter(function (o) { return o.tipo === 'Compra'; }).length,
                ventas: sem.filter(function (o) { return o.tipo === 'Venta'; }).length },
      ultima: ult ? Utilities.formatDate(ult, zona, 'dd/MM HH:mm') : null,
      ultimaDias: ult ? Math.floor((ahora - ult) / 864e5) : null,
      alta: v[5] instanceof Date ? Utilities.formatDate(v[5], zona, 'yyyy-MM-dd') : ''
    };
  } catch (e) {
    logError_('dashBitget_', e.message || e);
    return null;
  }
}

/**
 * Remesas Argentina → Venezuela: el cliente paga pesos y recibe Bs a la tasa neta (hoja Tasas, la que le das).
 * A vos te sale "real" Bs por peso = (Bs por USDT de tus últimas ventas VES) / (pesos por USDT de tus últimas compras ARS).
 * Margen = real / neta - 1. Ganancia de la semana ≈ USDT pagados en Bs × (1 - neta / real).
 * "mercado" = tasa bruta de la última lectura de la hoja Tasas (primer anuncio de Binance), para comparar.
 */
function dashRemesas_(pArs, pVes, vesSemana, ganancia7) {
  var neta = 0, mercado = 0, vesHoy = 0, vesHace7 = 0;
  try {
    var sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(typeof HOJA_TASAS === 'string' ? HOJA_TASAS : 'Tasas');
    if (sh && sh.getLastRow() >= 2) {
      var enc = sh.getRange(1, 1, 1, sh.getLastColumn()).getValues()[0];
      var fila = sh.getRange(2, 1, 1, sh.getLastColumn()).getValues()[0];
      neta = +fila[enc.indexOf('Tasa neta')] || 0;
      mercado = +fila[enc.indexOf('Tasa')] || 0;
      // Cuánto se movió el USDT en Bs en 7 días (lo que cuesta tener Bs quietos). La hoja va de la más nueva a la más vieja.
      var iV = enc.indexOf('USDT VES'), iF = enc.indexOf('Fecha');
      if (iV >= 0 && iF >= 0) {
        var filas = sh.getRange(2, 1, Math.min(60, sh.getLastRow() - 1), sh.getLastColumn()).getValues();
        vesHoy = +filas[0][iV] || 0;
        var corte = new Date().getTime() - 7 * 864e5;
        for (var i = 0; i < filas.length; i++) {
          var f = dashFecha_(filas[i][iF]);
          if (f && f.getTime() <= corte) { vesHace7 = +filas[i][iV] || 0; break; }
        }
      }
    }
  } catch (e) { logError_('dashRemesas_', e.message || e); }
  var real = pArs && pVes ? pVes / pArs : 0;
  if (!(neta > 0 && neta < 5)) neta = 0;
  return {
    real: dashR_(real, 4), neta: neta, mercado: dashR_(mercado, 4), vesHoy: vesHoy, vesHace7: vesHace7,
    margen: real && neta ? dashR_((real / neta - 1) * 100, 1) : null,
    margenMercado: mercado && neta ? dashR_((mercado / neta - 1) * 100, 1) : null,
    // Por cada 100.000 ARS del cliente: USDT que comprás con esos pesos menos USDT que vendés para darle sus Bs.
    por100k: pArs && pVes && neta ? dashR_(100000 / pArs - 100000 * neta / pVes, 1) : null,
    semanaUSDT: Math.round(vesSemana),
    // Si hay tarjeta de ganancias, la misma cuenta (remesa por remesa); si no, con el margen promedio.
    gananciaUSDT: ganancia7 != null ? Math.round(ganancia7) : real && neta ? Math.round(vesSemana * (1 - neta / real)) : null
  };
}

/**
 * doPost {bitgetHitos: {ordenes, usuarios, tasa, volumen, alta (ms)}, token}: lo manda bitget_hitos.py.
 * Una fila por día: si la última es de hoy, la pisa (así la hoja no crece cada 4 horas).
 */
function recibirBitgetHitos_(data) {
  var salida = function (obj) {
    return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
  };
  var token = propsBot_().getProperty('ORDENES_TOKEN');
  if (!token || data.token !== token) return salida({ error: 'no autorizado' });
  var h = data.bitgetHitos || {};
  var lock = LockService.getScriptLock();
  try {
    lock.waitLock(30000);
    var ss = SpreadsheetApp.getActiveSpreadsheet();
    var sh = ss.getSheetByName('Bitget_Hitos');
    if (!sh) {
      sh = ss.insertSheet('Bitget_Hitos');
      sh.appendRow(['Fecha', 'Órdenes completadas', 'Usuarios únicos', 'Tasa de finalización %', 'Volumen neto USDT', 'Alta de la cuenta']);
      sh.getRange('A1:F1').setFontWeight('bold');
    }
    var ahora = new Date(), zona = Session.getScriptTimeZone();
    var fila = [ahora, Number(h.ordenes) || 0, Number(h.usuarios) || 0, Number(h.tasa) || 0, Number(h.volumen) || 0,
                h.alta ? new Date(Number(h.alta)) : ''];
    var ult = sh.getLastRow(), donde = ult + 1;
    if (ult >= 2) {
      var f = sh.getRange(ult, 1).getValue();
      if (f instanceof Date && Utilities.formatDate(f, zona, 'yyyy-MM-dd') === Utilities.formatDate(ahora, zona, 'yyyy-MM-dd')) donde = ult;
    }
    sh.getRange(donde, 1, 1, 6).setValues([fila]);
    // Las órdenes de Bitget (08/12) van a Ordenes_P2P como las de Bybit.
    var r = null;
    if (Array.isArray(data.ordenesBitget)) {
      r = agregarBybitOrdenesP2P_(data.ordenesBitget, 'Bitget');
      propsBot_().setProperty('ORDENES_ULTIMA_BITGET', String(Date.now()));   // lo muestra la Brújula
    }
    return salida({ ok: true, fila: donde, ordenes: r });
  } catch (e) {
    logError_('recibirBitgetHitos_', e.message || e);
    return salida({ error: String(e.message || e) });
  } finally {
    lock.releaseLock();
  }
}
