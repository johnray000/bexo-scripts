/**
 * 24_RemesasBrujula.gs — Separa las órdenes de la Brújula en ARBITRAJE (por moneda) y REMESAS (clientes BEXO).
 *
 * Remesa = el cliente te manda pesos (Movimientos, CONTADO, ARS) y le pagás los Bs con una VENTA de USDT en VES:
 * el comprador le deposita directo al cliente. Esa venta da casi exacto pesos × tasa neta (hoja Tasas) unas horas
 * después del comprobante (26/11: Aniusca 23.800 × 0,575 = 13.685 → venta de 13.800 Bs). Se une si da ±3%, desde
 * 1 h antes hasta 48 h después; si no da con una venta, se prueba con dos (el pago partido en dos órdenes).
 *
 *   VES  venta unida a un cliente → remesa · compra → arbitraje VES · venta sin cliente después de una compra en VES
 *        → arbitraje VES (hasta lo comprado) · el resto de las ventas sin cliente → remesa, listadas en "sinUnir"
 *        (a veces pagás desde tus cuentas MR/MJ con Bs de remesas al revés, y ese cliente no tiene venta).
 *   ARS  compra → repone remesas, salvo lo que hace falta para tus ventas en ARS (arbitraje ARS).
 *   UYU  todo arbitraje.
 *   COP, PEN, USD: venta → remesa (no hay tasa para unirlas) · compra → arbitraje de esa moneda, salvo USD (abajo).
 *   USD  compra = ruta Zelle → ARS (22/12): el cliente paga por Zelle al vendedor y vos le das pesos. Los USDT que
 *        entran reponen remesas, y las ventas en ARS que hiciste para juntar esos pesos son el pago (ver remZelle_).
 *   Otras (BRL…): todo arbitraje de esa moneda.
 * Si no puedo leer Movimientos o Tasas, todas las ventas VES cuentan como remesa (como antes) y se avisa.
 */
var REM_TOLERANCIA = 0.03;
// john arbitra solo en UYU, VES y ARS (01/12): una venta en cualquier otra moneda (COP, PEN, USD, BRL…) paga una remesa.
var REM_ARBITRAJE = ['UYU', 'VES', 'ARS'];
function remDestino_(mon) { return !!mon && REM_ARBITRAJE.indexOf(mon) < 0; }
// Remesas a esas monedas: al cliente le das los USDT que compra con sus pesos a precio de mercado menos este 9% (8% hasta el 11/12).
var REM_MARGEN_OTROS = 0.09;
var REM_ANTES_MS = 36e5, REM_DESPUES_MS = 48 * 36e5;

/**
 * Clientes BEXO que mandaron pesos: [{f, ars, nombre, fila}] de Movimientos (CONTADO, ARS). null si no se puede leer.
 * Con moneda 'USD' (comprobantes de Zelle) también toma los REVISAR, y en pesos lo que diga la columna ARS: los pesos
 * que le diste al cliente por esos dólares (la anotás a mano; si está vacía, se usan tus ventas en ARS de ese pago).
 */
function dashLeerClientesRemesa_(desde, ahora, moneda) {
  moneda = moneda || 'ARS';
  try {
    var sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName('Movimientos');
    if (!sh || sh.getLastRow() < 2) return null;
    var v = sh.getDataRange().getValues();
    var h = {};
    v[0].forEach(function (n, i) { h[String(n).trim()] = i; });
    if (h['Estado'] === undefined || h['Monto'] === undefined || h['Moneda'] === undefined) return null;
    var meses = { ene: 0, feb: 1, mar: 2, abr: 3, may: 4, jun: 5, jul: 6, ago: 7, sep: 8, oct: 9, nov: 10, dic: 11 };
    var conAnio = function (mes, dia, hh, mm) {   // "27/11 19:36" sin año: el más cercano hacia atrás
      var d = new Date(ahora.getFullYear(), mes, dia, hh || 0, mm || 0);
      if (d - ahora > 7 * 864e5) d.setFullYear(d.getFullYear() - 1);
      return d;
    };
    var lista = [];
    v.slice(1).forEach(function (r, i) {
      var est = String(r[h['Estado']]).trim();
      if (!(est === 'CONTADO' || (moneda === 'USD' && est === 'REVISAR')) || String(r[h['Moneda']]).trim() !== moneda) return;
      var ars = dashNum_(r[h['Monto']]);
      if (!(ars > 0)) return;
      // La hora más precisa: cuándo se mandó la orden ("ENVIADA 27/11 19:36"); si no, el día que llegó.
      var f = null;
      var m = String(h['Orden P2P'] !== undefined ? r[h['Orden P2P']] : '').match(/(\d{1,2})\/(\d{1,2})\s+(\d{1,2}):(\d{2})/);
      if (m) f = conAnio(+m[2] - 1, +m[1], +m[3], +m[4]);
      var rec = r[h['Recibido']];
      if (!f && rec instanceof Date) f = rec;
      if (!f) {
        var t = String(rec || '').toLowerCase().match(/(\d{1,2})\s+([a-z]{3})/);
        if (t && meses[t[2]] !== undefined) f = conAnio(meses[t[2]], +t[1], 12, 0);
      }
      if (!f || f < new Date(desde.getTime() - 2 * 864e5)) return;
      // En las filas en Bs (VES → ARS) 13_CuentasVes.gs anota la Tasa bruta del día: le transferís Bs ÷ Tasa en pesos.
      lista.push({ f: f, ars: ars, nombre: String(r[h['Nombre']] || ''), fila: i + 2,
                   tasa: h['Tasa'] !== undefined ? dashNum_(r[h['Tasa']]) || 0 : 0,
                   pesos: moneda === 'USD' && h['ARS'] !== undefined ? dashNum_(r[h['ARS']]) || 0 : 0 });
    });
    return lista;
  } catch (e) {
    logError_('dashLeerClientesRemesa_', e.message || e);
    return null;
  }
}

/** Tasa neta (Bs por peso que le das al cliente) de cada lectura de la hoja Tasas: [{f, neta}] de la más vieja a la más nueva. */
function dashLeerTasasNeta_() {
  try {
    var sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName('Tasas');
    if (!sh || sh.getLastRow() < 2) return null;
    var v = sh.getDataRange().getValues();
    var iF = v[0].indexOf('Fecha'), iN = v[0].indexOf('Tasa neta'), iT = v[0].indexOf('Tasa'), iA = v[0].indexOf('USDT ARS');
    if (iF < 0 || iN < 0) return null;
    return v.slice(1).map(function (r) { return { f: dashFecha_(r[iF]), neta: +r[iN] || 0, tasa: iT >= 0 ? +r[iT] || 0 : 0, usdtArs: iA >= 0 ? +r[iA] || 0 : 0 }; })
      .filter(function (x) { return x.f && x.neta > 0 && x.neta < 5; })
      .sort(function (a, b) { return a.f - b.f; });
  } catch (e) {
    logError_('dashLeerTasasNeta_', e.message || e);
    return null;
  }
}

/** Precio de mercado del USDT en pesos (columna "USDT ARS" de Tasas) vigente en f. 0 si no hay. */
function dashUsdtArsEn_(tasas, f) {
  var x = 0;
  (tasas || []).forEach(function (r) { if (r.f <= f && r.usdtArs) x = r.usdtArs; });
  return x || (tasas && tasas.length ? tasas[0].usdtArs || 0 : 0);
}

/** Tasa bruta (Bs por peso, columna "Tasa") vigente en f: la última lectura antes de f. */
function dashTasaEn_(tasas, f) {
  var x = 0;
  (tasas || []).forEach(function (r) { if (r.f <= f && r.tasa) x = r.tasa; });
  return x || (tasas && tasas.length ? tasas[0].tasa : 0);
}

function dashNetaEn_(tasas, f) {
  var neta = 0;
  for (var i = 0; i < tasas.length; i++) { if (tasas[i].f <= f) neta = tasas[i].neta; else break; }
  return neta || (tasas.length ? tasas[0].neta : 0);
}

/**
 * Ruta Zelle → ARS (22/12, Mirielina): el cliente le paga por Zelle al vendedor de una COMPRA de USDT en USD y vos le
 * das pesos. Casi siempre esos pesos salen de los que te mandan los clientes de remesas (no hay orden). Si no te
 * alcanzan, vendés USDT en ARS para juntarlos (22/12: 321.000 + 200.000 ARS): esas ventas no son arbitraje ARS, son
 * el pago al cliente. Se unen a la compra en USD las ventas en ARS de 24 h antes a 48 h después, hasta los USDT que
 * entraron (+5%). movs = comprobantes USD de Movimientos (para el nombre y los pesos de la columna ARS).
 * Devuelve { lista: [{o, ventas, usdtVentas, pesosVentas, pesos, nombre}], deVenta: {fila de la venta: fila de la compra} }.
 * pesos = lo que le diste al cliente: la columna ARS del comprobante o, si está vacía, lo que juntaste con las ventas.
 */
var REM_ZELLE_ANTES_MS = 24 * 36e5, REM_ZELLE_DESPUES_MS = 48 * 36e5;
function remZelle_(ords, movs) {
  var porFecha = function (a, b) { return a.f - b.f; };
  var compras = ords.filter(function (o) { return o.mon === 'USD' && o.tipo === 'Compra' && o.cant > 0; }).sort(porFecha);
  var ventasArs = ords.filter(function (o) { return o.mon === 'ARS' && o.tipo === 'Venta' && o.cant > 0; }).sort(porFecha);
  var deVenta = {}, usado = {};
  var lista = compras.map(function (c) {
    var t = c.f.getTime(), cupo = c.cant * 1.05, ventas = [];
    ventasArs.forEach(function (o) {
      if (deVenta[o.fila] || o.f.getTime() < t - REM_ZELLE_ANTES_MS || o.f.getTime() > t + REM_ZELLE_DESPUES_MS || o.cant > cupo) return;
      deVenta[o.fila] = c.fila; ventas.push(o); cupo -= o.cant;
    });
    var mov = (movs || []).filter(function (m) {
      return !usado[m.fila] && c.monto > 0 && Math.abs(m.ars - c.monto) <= c.monto * REM_TOLERANCIA && Math.abs(m.f - c.f) <= 48 * 36e5;
    })[0];
    if (mov) usado[mov.fila] = true;
    var usdtV = ventas.reduce(function (x, o) { return x + o.cant; }, 0), pesosV = ventas.reduce(function (x, o) { return x + o.monto; }, 0);
    return { o: c, ventas: ventas, usdtVentas: usdtV, pesosVentas: pesosV, pesos: (mov && mov.pesos) || pesosV,
             nombre: mov ? String(mov.nombre).replace(/^Bexo\s+/i, '') : '' };
  });
  return { lista: lista, deVenta: deVenta };
}

/** ok = órdenes completadas. Devuelve {vueltas: [...], sinUnir: {n, usdt, filas}, unidos, clientes, aviso}. */
function dashClasificarRemesas_(ok, desde, clientes, tasas) {
  var ciclo = ok.filter(function (o) { return o.f >= desde && o.mon; });
  var vesVentas = ciclo.filter(function (o) { return o.mon === 'VES' && o.tipo === 'Venta'; })
    .sort(function (a, b) { return a.f - b.f; });
  var unida = {}, unidos = 0, aviso = '';
  var puedeUnir = clientes && tasas && tasas.length;
  if (puedeUnir) {
    // Busca 1, 2 o 3 ventas libres que sumen lo esperado (±3%) en la ventana del pago. Devuelve las ventas o null.
    var buscar = function (esp, t, n) {   // n = cuántas ventas como máximo
      var cand = vesVentas.filter(function (o) { return !unida[o.fila] && o.f >= t - REM_ANTES_MS && o.f <= t.getTime() + REM_DESPUES_MS; });
      var mejor = null, dif = REM_TOLERANCIA, k = cand.length;
      var probar = function (lista) {
        var tot = lista.reduce(function (x, o) { return x + o.monto; }, 0), d = Math.abs(tot - esp) / esp;
        if (d <= dif) { dif = d; mejor = lista; }
      };
      for (var i = 0; i < k; i++) probar([cand[i]]);
      if (!mejor && n >= 2) for (var i2 = 0; i2 < k; i2++) for (var j = i2 + 1; j < k; j++) probar([cand[i2], cand[j]]);
      if (!mejor && n >= 3 && k <= 25) for (var x = 0; x < k; x++) for (var y = x + 1; y < k; y++) for (var z = y + 1; z < k; z++) probar([cand[x], cand[y], cand[z]]);
      return mejor;
    };
    var unir = function (lista, nombre) { lista.forEach(function (o) { unida[o.fila] = nombre; }); };
    // Por pasadas, de lo más seguro a lo menos, para que una combinación de varias ventas no le robe la venta
    // exacta a otro cliente: 1) una venta, 2) el mismo cliente con varios comprobantes en 24 h pagados juntos
    // (14/11: dos de 150.000 ARS → 50.300 + 126.700 Bs), 3) dos ventas, 4) tres ventas.
    var libres = clientes.slice().sort(function (a, b) { return a.f - b.f; });
    var pasada = function (n) {
      libres = libres.filter(function (c) {
        var neta = dashNetaEn_(tasas, c.f), v = neta ? buscar(c.ars * neta, c.f, n) : null;
        if (v) { unir(v, c.nombre); unidos++; return false; }
        return true;
      });
    };
    pasada(1);
    var hechos = [];
    libres.forEach(function (c, i) {
      if (hechos.indexOf(c) >= 0) return;
      var grupo = libres.filter(function (d, j) { return j >= i && hechos.indexOf(d) < 0 && d.nombre === c.nombre && d.f - c.f <= 864e5; });
      if (grupo.length < 2) return;
      var esp = grupo.reduce(function (x, g) { return x + g.ars * dashNetaEn_(tasas, g.f); }, 0);
      var v = buscar(esp, c.f, 2);
      if (v) { unir(v, c.nombre); unidos += grupo.length; hechos = hechos.concat(grupo); }
    });
    libres = libres.filter(function (c) { return hechos.indexOf(c) < 0; });
    pasada(2);
    pasada(3);
  } else {
    aviso = 'No pude leer Movimientos o Tasas: cuento todas las ventas en Bs como remesa.';
  }

  var arb = {}, rem = { entro: 0, salio: 0, n: 0, destinos: {} }, sueltas = [], arsCompras = [];
  var a0 = function (m) { return arb[m] || (arb[m] = { entro: 0, salio: 0, n: 0 }); };
  var esRemesa = {};   // fila de la venta -> true si pagó una remesa (para la tarjeta de ganancias)
  var dest = function (o) {
    esRemesa[o.fila] = true;
    rem.salio += o.cant; rem.n++;
    var d = rem.destinos[o.mon] || (rem.destinos[o.mon] = { moneda: o.mon, usdt: 0, ordenes: 0 });
    d.usdt += o.cant; d.ordenes++;
  };
  var zelle = remZelle_(ciclo).deVenta, conZelle = 0;
  ciclo.forEach(function (o) {
    var compra = o.tipo === 'Compra';
    if (o.mon === 'USD' && compra) { rem.entro += o.cant; rem.n++; conZelle++; }   // Zelle → ARS: repone remesas
    else if (o.mon === 'ARS' && !compra && zelle[o.fila]) {   // venta en ARS para pagarle al cliente de Zelle
      esRemesa[o.fila] = true;
      rem.salio += o.cant; rem.n++;
      var dz = rem.destinos['ARS (Zelle)'] || (rem.destinos['ARS (Zelle)'] = { moneda: 'ARS (Zelle)', usdt: 0, ordenes: 0 });
      dz.usdt += o.cant; dz.ordenes++;
    }
    else if (o.mon === 'UYU') { var u = a0('UYU'); if (compra) u.entro += o.cant; else u.salio += o.cant; u.n++; }
    else if (o.mon === 'VES') {
      if (compra) { a0('VES').entro += o.cant; arb.VES.n++; }
      else if (!puedeUnir || unida[o.fila]) dest(o);
      else sueltas.push(o);
    } else if (o.mon === 'ARS') {
      if (compra) arsCompras.push(o); else { a0('ARS').salio += o.cant; arb.ARS.n++; }
    } else if (compra) { a0(o.mon).entro += o.cant; arb[o.mon].n++; }
    else dest(o);   // COP, PEN, USD, BRL…: remesa
  });
  // Ventas en Bs sin cliente: las que vienen después de una compra en VES (hasta esa cantidad) son arbitraje VES;
  // el resto cuenta como remesa (casi todas lo son: hay clientes que no se encuentran porque les pagaste desde tus
  // cuentas MR/MJ o con otra tasa) y se listan en "sinUnir" para poder revisarlas.
  var comprasVes = ciclo.filter(function (o) { return o.mon === 'VES' && o.tipo === 'Compra'; }).sort(function (a, b) { return a.f - b.f; });
  var sinUnir = [], usadaArb = {};
  comprasVes.forEach(function (c) {
    var cupo = c.cant;
    sueltas.slice().sort(function (a, b) { return a.f - b.f; }).forEach(function (o) {
      if (cupo <= 0 || usadaArb[o.fila] || o.f < c.f) return;
      usadaArb[o.fila] = true; arb.VES.salio += o.cant; arb.VES.n++; cupo -= o.cant;
    });
  });
  sueltas.forEach(function (o) { if (!usadaArb[o.fila]) { dest(o); sinUnir.push(o); } });
  // Compras con ARS: primero cubren tus ventas en ARS (arbitraje ARS), el resto repone las remesas.
  var cupoA = arb.ARS ? arb.ARS.salio : 0;
  arsCompras.forEach(function (o) {
    if (cupoA > 0) { arb.ARS.entro += o.cant; arb.ARS.n++; cupoA -= o.cant; } else { rem.entro += o.cant; rem.n++; }
  });

  var vuelta = function (nombre, cuenta, x, como) {
    return { nombre: nombre, cuenta: cuenta, vendido: dashR_(x.salio), repuesto: dashR_(x.entro), falta: dashR_(x.salio - x.entro), ordenes: x.n, como: como };
  };
  var vueltas = Object.keys(arb).filter(function (m) { return arb[m].n; })
    .sort(function (a, b) { return (b === 'UYU') - (a === 'UYU') || (arb[b].entro + arb[b].salio) - (arb[a].entro + arb[a].salio); })
    .map(function (m) { return vuelta('Arbitraje ' + m, m, arb[m], 'recompraste|con ' + m); });
  if (rem.n) {
    var ds = Object.keys(rem.destinos).map(function (k) { return rem.destinos[k]; }).sort(function (a, b) { return b.usdt - a.usdt; });
    var v = vuelta('Remesas', 'ARS → ' + ds.map(function (d) { return d.moneda; }).join(', '), rem, 'repusiste|con ARS' + (conZelle ? ' y Zelle' : ''));
    v.destinos = ds.map(function (d) { return { moneda: d.moneda, usdt: dashR_(d.usdt), ordenes: d.ordenes }; });
    if (puedeUnir) v.clientes = { unidos: unidos, total: clientes.filter(function (c) { return c.f >= desde; }).length };
    vueltas.push(v);
  }
  return {
    vueltas: vueltas, aviso: aviso, esRemesa: esRemesa,
    sinUnir: { n: sinUnir.length, usdt: dashR_(sinUnir.reduce(function (s, o) { return s + o.cant; }, 0)),
               filas: sinUnir.slice(0, 8).map(function (o) { return o.fila; }) }
  };
}

/**
 * Clientes BEXO para marketing (tarjeta "Clientes de remesas"), todo de Movimientos:
 *   faltan   clientes con ritmo conocido (3+ días con envío) que ya pasaron bastante de su ritmo: a esos se les escribe.
 *   tramos   pesos por tramo del mes (1–5, 6–10…) y por día de la semana, para saber cuándo lanzar promos.
 *   mes      últimos 30 días: clientes, envíos, pesos, parte de los 10 mejores, clientes nuevos.
 * Un "envío" es un cliente en un día (si partió el pago en dos comprobantes cuenta una vez). Solo cuentan los pesos
 * (Moneda ARS); los comprobantes en Bs suman al ritmo del cliente pero no al monto. null si no se puede leer.
 */
function dashClientesBexo_(ahora, zona) {
  try {
    var sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName('Movimientos');
    if (!sh || sh.getLastRow() < 2) return null;
    var v = sh.getDataRange().getValues();
    var h = {};
    v[0].forEach(function (n, i) { h[String(n).trim()] = i; });
    if (h['Estado'] === undefined || h['Nombre'] === undefined || h['Recibido'] === undefined) return null;
    var meses = { ene: 0, feb: 1, mar: 2, abr: 3, may: 4, jun: 5, jul: 6, ago: 7, sep: 8, oct: 9, nov: 10, dic: 11 };
    var dia0 = function (d) { return new Date(d.getFullYear(), d.getMonth(), d.getDate()); };
    var hoy = dia0(ahora);
    var clientes = {}, primero = null;
    v.slice(1).forEach(function (r) {
      var est = String(r[h['Estado']]).trim();
      if (est === 'DESCARTADO' || est === 'DUPLICADO' || est === '') return;
      var nombre = String(r[h['Nombre']] || '').trim();
      if (!/^bexo\s/i.test(nombre) || /john ray/i.test(nombre)) return;   // solo clientes BEXO, sin tus propias cuentas
      var rec = r[h['Recibido']], f = null;
      if (rec instanceof Date) f = dia0(rec);
      else {
        var t = String(rec || '').toLowerCase().match(/(\d{1,2})\s+([a-z]{3})/);
        if (t && meses[t[2]] !== undefined) {
          f = new Date(ahora.getFullYear(), meses[t[2]], +t[1]);
          if (f - ahora > 7 * 864e5) f.setFullYear(f.getFullYear() - 1);
        }
      }
      if (!f || f > ahora) return;
      var ars = String(r[h['Moneda']] || '').trim() === 'ARS' ? (dashNum_(r[h['Monto']]) || 0) : 0;
      var k = nombre.toLowerCase().replace(/\s+/g, ' ');
      var c = clientes[k] || (clientes[k] = { nombre: nombre.replace(/^bexo\s+/i, ''), dias: {} });
      c.dias[+f] = (c.dias[+f] || 0) + ars;
      if (!primero || f < primero) primero = f;
    });
    if (!primero) return null;
    var hace30 = new Date(hoy.getTime() - 29 * 864e5);
    var historia = Math.round((hoy - primero) / 864e5) + 1;
    var tramos = [0, 0, 0, 0, 0, 0], semana = [0, 0, 0, 0, 0, 0, 0];
    var faltan = [], mes = { clientes: 0, envios: 0, ars: 0, nuevos: [] }, porCliente30 = [];
    Object.keys(clientes).forEach(function (k) {
      var c = clientes[k];
      var dias = Object.keys(c.dias).map(Number).sort(function (a, b) { return a - b; });
      var total = 0, en30 = 0, n30 = 0;
      dias.forEach(function (d) {
        var fd = new Date(d), ars = c.dias[d];
        total += ars;
        tramos[Math.min(5, Math.floor((fd.getDate() - 1) / 5))] += ars;
        semana[(fd.getDay() + 6) % 7] += ars;
        if (fd >= hace30) { en30 += ars; n30++; }
      });
      if (n30) {
        mes.clientes++; mes.envios += n30; mes.ars += en30; porCliente30.push(en30);
        if (dias[0] >= +hace30 && historia >= 45) mes.nuevos.push(c.nombre);   // nuevo solo si hay historia de antes
      }
      if (dias.length < 3) return;
      // Ritmo = días promedio entre envíos (del primero al último). La mediana engaña con ráfagas (3 envíos en 3 días).
      var ritmo = Math.max(3, Math.round((dias[dias.length - 1] - dias[0]) / 864e5 / (dias.length - 1)));
      var hace = Math.round((hoy - dias[dias.length - 1]) / 864e5);
      var envios = dias.length, promedio = total / envios;
      if (hace >= Math.max(ritmo * 1.5, ritmo + 4) && hace <= 75) {
        faltan.push({ nombre: c.nombre, ritmo: ritmo, hace: hace, envios: envios, promedio: Math.round(promedio / 100) * 100,
          ultima: Utilities.formatDate(new Date(dias[dias.length - 1]), zona, 'dd/MM'),
          // cuánto se pierde por mes si no vuelve: lo que manda en 30 días a su ritmo
          valorMes: Math.round(promedio * 30 / ritmo) });
      }
    });
    faltan.sort(function (a, b) { return b.valorMes - a.valorMes; });
    porCliente30.sort(function (a, b) { return b - a; });
    var top10 = porCliente30.slice(0, 10).reduce(function (s, x) { return s + x; }, 0);
    return {
      historia: historia, desde: Utilities.formatDate(primero, zona, 'dd/MM'),
      faltan: faltan.slice(0, 8), faltanTotal: faltan.length,
      tramos: tramos.map(Math.round), semana: semana.map(Math.round),
      mes: { clientes: mes.clientes, envios: mes.envios, ars: Math.round(mes.ars),
             top10: mes.ars ? Math.round(top10 / mes.ars * 100) : null, nuevos: mes.nuevos }
    };
  } catch (e) {
    logError_('dashClientesBexo_', e.message || e);
    return null;
  }
}

/**
 * Ganancia estimada por día (en USDT) de las últimas 6 semanas (o de todo el ciclo, si es más largo), separada en arbitraje UYU, remesas y otros arbitrajes.
 *   Arbitraje (cualquier moneda): cada VENTA deja cant × (precio de venta / precio de recompra − 1). El precio de
 *     recompra es el promedio de tus compras en esa moneda desde 7 días antes hasta 2 días después de la venta
 *     (si no hubo, el de todo el período). La compra en sí no suma: su costo ya está en la venta.
 *   Remesa: sale de cada comprobante CONTADO en pesos de Movimientos. Deja pesos ÷ tu precio de compra ARS − pesos ×
 *     tasa neta ÷ tu precio de venta VES (tus órdenes de ±1 día; si no hay, el mercado de la hoja Tasas).
 * Es una estimación: la recompra real puede ser otro día y a otro precio.
 */
function dashGanancias_(ok, ahora, zona, desde, esRemesa, tasas, vesCli, arsCli) {
  var dia0 = function (d) { return new Date(d.getFullYear(), d.getMonth(), d.getDate()); };
  var hoy = dia0(ahora);
  var lunes = new Date(hoy.getTime() - ((hoy.getDay() + 6) % 7) * 864e5);
  var inicio = new Date(lunes.getTime() - 5 * 7 * 864e5);   // 6 semanas, de lunes a domingo
  // 21/12: el ciclo (03/11) ya era más largo que las 6 semanas y cada lunes se le caía una semana a la ganancia, que
  // bajaba sola aunque no hubiera ventas nuevas. Si el ciclo empezó antes, se cuenta desde ahí.
  if (dia0(desde) < inicio) inicio = dia0(desde);
  // Solo USDT/USDC (valen lo mismo): una orden en BTC o ETH tiene otro precio y arruinaría la cuenta; se lista aparte.
  var estable = function (o) { return !o.cripto || o.cripto === 'USDT' || o.cripto === 'USDC'; };
  var ords = ok.filter(function (o) { return o.f >= new Date(inicio.getTime() - 7 * 864e5) && o.mon && o.cant > 0 && o.monto > 0 && estable(o); });
  var otrasCripto = ok.filter(function (o) { return o.f >= desde && !estable(o); });
  var precio = function (o) { return o.monto / o.cant; };
  var compraInfo = function (mon, f) {   // promedio ponderado de compras en mon de 7 días antes a 2 después de f
    var t = f.getTime(), m = 0, c = 0, n = 0, m2 = 0, c2 = 0;
    ords.forEach(function (o) {
      if (o.tipo !== 'Compra' || o.mon !== mon) return;
      m2 += o.monto; c2 += o.cant;
      if (o.f.getTime() >= t - 7 * 864e5 && o.f.getTime() <= t + 2 * 864e5) { m += o.monto; c += o.cant; n++; }
    });
    return c ? { p: m / c, n: n, cerca: true } : c2 ? { p: m2 / c2, n: 0, cerca: false } : { p: 0, n: 0, cerca: false };
  };
  var recompra = function (mon, f) { return compraInfo(mon, f).p; };
  var dias = {}, sinTasa = 0, sinTasaN = 0, ventas = [];   // ventas del ciclo con su cuenta, para "¿Están bien las cuentas?"
  var enCiclo = function (o) { return o.f >= desde; };
  // Rinde: ganancia por cada 100 USDT vendidos en el ciclo, por vuelta (dónde te conviene poner la plata).
  var volumen = { uyu: 0, rem: 0, otros: 0 };
  var vol = function (o, k) { if (enCiclo(o)) volumen[k] += o.cant; };
  var d0 = function (f) {
    var k = +dia0(f);
    return dias[k] || (dias[k] = { uyu: 0, rem: 0, otros: 0, n: 0 });
  };
  ords.forEach(function (o) {
    if (o.f < inicio) return;
    var d = d0(o.f);
    d.n++;
    if (o.tipo !== 'Venta') return;
    // Las ventas que pagaron remesas no se cuentan acá: la ganancia de la remesa sale del comprobante (Movimientos,
    // abajo). Esas ventas son caja: cuánto USDT salió para pagar (02/12: antes se adivinaba qué venta pagó a quién).
    if (esRemesa && esRemesa[o.fila]) return;
    var ic = compraInfo(o.mon, o.f);
    if (!ic.p) { if (enCiclo(o)) ventas.push({ o: o, tipo: 'arb', gan: null, pc: 0, n: 0, cerca: false }); return; }
    var ga = o.cant * (precio(o) / ic.p - 1);
    d[o.mon === 'UYU' ? 'uyu' : 'otros'] += ga;
    vol(o, o.mon === 'UYU' ? 'uyu' : 'otros');
    if (enCiclo(o)) ventas.push({ o: o, tipo: 'arb', gan: ga, pc: ic.p, n: ic.n, cerca: ic.cerca });
  });
  // Remesas ARS → VES (y a otros destinos), desde Movimientos: cada comprobante CONTADO es un trato cerrado. Entraron X
  // pesos y le diste al cliente X × tasa neta en Bs. Ganancia = X ÷ USDT ARS − X × neta ÷ USDT VES, con los precios de
  // mercado de la hoja Tasas de ese momento = X ÷ USDT ARS × (1 − neta ÷ tasa). No depende de que lleguen las órdenes.
  // A COP/PEN/USD les das mercado − 9%: da casi lo mismo (1 − 0,91 = 9% contra 1 − neta ÷ tasa ≈ 8,8%).
  // 11/12: con TUS precios, no los de mercado. Los Bs los sacás vendiendo USDT con tu anuncio (1.179 el 10/12, contra
  // 1.104 de mercado) y los pesos los pasás a USDT con tus compras: esa diferencia es ganancia de la remesa y antes no
  // contaba en ningún lado. Precio de tus órdenes de ese día (±1 día); si no hay, el de mercado de la hoja Tasas.
  var tuPrecio = function (mon, tipo, f) {
    var t = f.getTime(), m = 0, c = 0;
    ords.forEach(function (o) {
      if (o.mon !== mon || o.tipo !== tipo) return;
      if (o.f.getTime() >= t - 864e5 && o.f.getTime() <= t + 864e5) { m += o.monto; c += o.cant; }
    });
    return c ? m / c : 0;
  };
  var remesasMov = [];
  (arsCli || []).forEach(function (c) {
    if (c.f < inicio || /john ray/i.test(c.nombre)) return;
    var tb = dashTasaEn_(tasas, c.f), neta = tasas && tasas.length ? dashNetaEn_(tasas, c.f) : 0;
    var paM = dashUsdtArsEn_(tasas, c.f) || recompra('ARS', c.f);
    if (!(tb > 0 && neta > 0 && paM > 0)) { sinTasaN++; sinTasa += c.ars; return; }
    var pa = tuPrecio('ARS', 'Compra', c.f) || paM, pv = tuPrecio('VES', 'Venta', c.f) || tb * paM;
    var usdt = c.ars / pa, g = usdt - c.ars * neta / pv;   // USDT que te dan sus pesos − USDT que vendés para sus Bs
    var dd = d0(c.f); dd.rem += g; dd.n++;
    if (c.f >= desde) { volumen.rem += usdt; remesasMov.push(g); }
  });
  // Zelle → ARS (22/12): entran los USDT de la compra en USD y salen los pesos que le diste al cliente. Ganancia =
  // USDT de la compra − USDT que vendiste en ARS para pagarle − (pesos que pusiste de las remesas ÷ tu compra ARS del
  // día). Sin pesos anotados ni ventas unidas no se sabe cuánto le diste: no suma y queda en revisar.zelle.
  var zelleMov = [];
  remZelle_(ords, dashLeerClientesRemesa_(inicio, ahora, 'USD')).lista.forEach(function (z) {
    var c = z.o;
    if (c.f < inicio) return;
    var pa = tuPrecio('ARS', 'Compra', c.f) || dashUsdtArsEn_(tasas, c.f) || recompra('ARS', c.f);
    var resto = Math.max(0, z.pesos - z.pesosVentas);
    var g = z.pesos > 0 && (!resto || pa) ? c.cant - z.usdtVentas - (resto ? resto / pa : 0) : null;
    if (g != null) { var dz = d0(c.f); dz.rem += g; dz.n++; if (c.f >= desde) volumen.rem += c.cant; }
    if (c.f >= desde) zelleMov.push({ f: Utilities.formatDate(c.f, zona, 'dd/MM'), nombre: z.nombre, usd: dashR_(c.monto), usdt: dashR_(c.cant, 1),
      pesos: Math.round(z.pesos), vendido: dashR_(z.usdtVentas, 1), ventas: z.ventas.length, gan: g == null ? null : dashR_(g, 1) });
  });
  // Remesas VES → ARS (cruzadas): te mandan Bs a tu cuenta y les pasás Bs ÷ Tasa bruta en pesos. Esos Bs después
  // pagan remesas ARS → VES a la tasa neta sin vender USDT, así que cada Bs vale (Tasa / neta − 1) más que lo que
  // pagaste. Se cuenta el día que llegan los Bs, en USDT al precio de tus compras con ARS de esos días.
  // Supone que esos Bs se usan para clientes (si los vendieras por P2P, esa venta ya cuenta como arbitraje VES).
  var cruzadas = [];
  (vesCli || []).forEach(function (c) {
    if (c.f < inicio || /john ray/i.test(c.nombre)) return;
    var tb = c.tasa || dashTasaEn_(tasas, c.f), neta = tasas && tasas.length ? dashNetaEn_(tasas, c.f) : 0, pa = dashUsdtArsEn_(tasas, c.f) || recompra('ARS', c.f);
    if (!(tb > 0 && neta > 0 && pa > 0)) { sinTasaN++; return; }
    var pesos = c.ars / tb, g = pesos * (tb / neta - 1) / pa;
    d0(c.f).rem += g;
    if (c.f >= desde) volumen.rem += pesos / pa;
    if (c.f >= desde) { cruzadas.push({ f: Utilities.formatDate(c.f, zona, 'dd/MM'), nombre: c.nombre.replace(/^Bexo\s+/i, ''), bs: Math.round(c.ars),
      tasa: tb, pesos: Math.round(pesos), neta: neta, gan: dashR_(g, 1) }); d0(c.f).n++; }
  });
  // Para revisar a mano: las ventas que más pesan, las que dieron pérdida y las que no tenían compras cerca.
  var fv = function (v) {
    var o = v.o;
    return { f: Utilities.formatDate(o.f, zona, 'dd/MM HH:mm'), ex: o.ex, mon: o.mon, cant: dashR_(o.cant, 0), precio: dashR_(precio(o), 2),
             compra: v.pc ? dashR_(v.pc, 2) : null, compras: v.n, neta: v.neta || null, tipo: v.tipo,
             gan: v.gan == null ? null : dashR_(v.gan, 1), fila: o.fila };
  };
  var conGan = ventas.filter(function (v) { return v.gan != null; });
  var revisar = {
    ventas: ventas.length,
    top: conGan.slice().sort(function (a, b) { return b.gan - a.gan; }).slice(0, 3).map(fv),
    topSuma: dashR_(conGan.slice().sort(function (a, b) { return b.gan - a.gan; }).slice(0, 3).reduce(function (x, v) { return x + v.gan; }, 0), 1),
    perdidas: conGan.filter(function (v) { return v.gan < -0.5; }).sort(function (a, b) { return a.gan - b.gan; }).slice(0, 5).map(fv),
    perdidasN: conGan.filter(function (v) { return v.gan < -0.5; }).length,
    perdidasSuma: dashR_(conGan.filter(function (v) { return v.gan < -0.5; }).reduce(function (x, v) { return x + v.gan; }, 0), 1),
    lejos: ventas.filter(function (v) { return !v.cerca; }).slice(0, 5).map(fv),
    lejosN: ventas.filter(function (v) { return !v.cerca; }).length,
    cruzadas: cruzadas, cruzadasSuma: dashR_(cruzadas.reduce(function (x, c) { return x + c.gan; }, 0), 1),
    zelle: zelleMov, zelleSuma: dashR_(zelleMov.reduce(function (x, z) { return x + (z.gan || 0); }, 0), 1),
    otrasCripto: otrasCripto.slice(0, 5).map(function (o) {
      return { f: Utilities.formatDate(o.f, zona, 'dd/MM HH:mm'), ex: o.ex, tipo: o.tipo, cripto: o.cripto, mon: o.mon, cant: o.cant };
    })
  };
  var fila = function (f) {
    var d = dias[+f] || { uyu: 0, rem: 0, otros: 0, n: 0 };
    return { f: Utilities.formatDate(f, zona, 'dd/MM'), dia: ['Dom', 'Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb'][f.getDay()],
             uyu: dashR_(d.uyu, 1), rem: dashR_(d.rem, 1), otros: dashR_(d.otros, 1), total: dashR_(d.uyu + d.rem + d.otros, 1), trabajado: d.n > 0 };
  };
  var ultimos = [];
  for (var i = 13; i >= 0; i--) ultimos.push(fila(new Date(hoy.getTime() - i * 864e5)));
  var semanas = [];
  for (var w = 0; w < 6; w++) {
    var ini = new Date(lunes.getTime() - w * 7 * 864e5), s = { uyu: 0, rem: 0, otros: 0, total: 0, trabajados: 0, dias: [] };
    for (var j = 0; j < 7; j++) {
      var f = new Date(ini.getTime() + j * 864e5);
      if (f > hoy) break;
      var x = fila(f);
      s.uyu += x.uyu; s.rem += x.rem; s.otros += x.otros; s.total += x.total; if (x.trabajado) s.trabajados++;
      s.dias.push(x);
    }
    semanas.push({ desde: Utilities.formatDate(ini, zona, 'dd/MM'), hasta: Utilities.formatDate(new Date(ini.getTime() + 6 * 864e5), zona, 'dd/MM'),
      actual: w === 0, uyu: dashR_(s.uyu, 1), rem: dashR_(s.rem, 1), otros: dashR_(s.otros, 1), total: dashR_(s.total, 1),
      trabajados: s.trabajados, porDia: s.trabajados ? dashR_(s.total / s.trabajados, 1) : null, dias: s.dias });
  }
  var ciclo = 0, partes = { uyu: 0, rem: 0, otros: 0 }, nCiclo = 0;
  Object.keys(dias).forEach(function (k) {
    if (+k < +dia0(desde)) return;
    var d = dias[k];
    ciclo += d.uyu + d.rem + d.otros; partes.uyu += d.uyu; partes.rem += d.rem; partes.otros += d.otros;
    if (d.n) nCiclo++;
  });
  // Ritmo: promedio por día de los últimos 14 (contando los parados) y lo que daría en 30 días a ese ritmo.
  var suma14 = ultimos.reduce(function (a, x) { return a + x.total; }, 0);
  var trab14 = ultimos.filter(function (x) { return x.trabajado; }).length;
  var rem7 = ultimos.slice(7).reduce(function (a, x) { return a + x.rem; }, 0);
  // Para la barrita de "Cómo van tus cuentas" (22/12): cuánto ganaste hoy, en 7 días, en el mes y en el ciclo.
  var rango = function (nombre, desdeR) {
    var s = { uyu: 0, rem: 0, otros: 0 };
    Object.keys(dias).forEach(function (k) {
      if (+k < +dia0(desdeR)) return;
      s.uyu += dias[k].uyu; s.rem += dias[k].rem; s.otros += dias[k].otros;
    });
    return { nombre: nombre, desde: Utilities.formatDate(desdeR, zona, 'dd/MM'), total: dashR_(s.uyu + s.rem + s.otros, 1),
             uyu: dashR_(s.uyu, 1), rem: dashR_(s.rem, 1), otros: dashR_(s.otros, 1) };
  };
  var rangos = [rango('Hoy', hoy), rango('7 días', new Date(hoy.getTime() - 6 * 864e5)),
                rango('Mes', new Date(hoy.getFullYear(), hoy.getMonth(), 1)), rango('Ciclo', desde)];
  return {
    rangos: rangos,
    hoy: ultimos[13].total, ultimos: ultimos, semanas: semanas, ciclo: dashR_(ciclo, 0),
    cicloPartes: { uyu: dashR_(partes.uyu, 1), rem: dashR_(partes.rem, 1), otros: dashR_(partes.otros, 1) }, cicloDiasTrabajados: nCiclo,
    ritmo: { porDia: dashR_(suma14 / 14, 1), porDiaTrabajado: trab14 ? dashR_(suma14 / trab14, 1) : null, mes: Math.round(suma14 / 14 * 30) },
    rem7: dashR_(rem7, 1),
    rinde: ['uyu', 'rem', 'otros'].filter(function (k) { return volumen[k] >= 20; }).map(function (k) {
      return { k: k, por100: dashR_(partes[k] / volumen[k] * 100, 1), vendido: dashR_(volumen[k], 0), ganancia: dashR_(partes[k], 0) };
    }),
    cicloDesde: Utilities.formatDate(desde, zona, 'dd/MM'), cicloCompleto: dia0(desde) >= inicio,
    sinTasa: sinTasaN ? { ordenes: sinTasaN, ars: Math.round(sinTasa) } : null,
    remesasCiclo: { n: remesasMov.length, ganancia: dashR_(remesasMov.reduce(function (x, y) { return x + y; }, 0), 1) },
    revisar: revisar
  };
}

/**
 * "¿Están bien las cuentas?" (tarjeta debajo de Ganancias). No es un cuadre contable (john mezcla gastos de su vida):
 * es la balanza del ciclo moneda por moneda (cuánto entró y salió de cada una según las órdenes y los comprobantes)
 * y la lista de cosas que tienen que ser ciertas para que los números de Ganancias lo sean.
 *   balanza  ARS: comprobantes de clientes + ventas P2P − compras P2P − pesos que pagaste por remesas VES → ARS
 *            VES: ventas P2P + comprobantes en Bs (VES → ARS) − Bs que le diste a los clientes de ARS (con la tasa neta)
 *            UYU: ventas P2P − compras P2P.   USDT: compras P2P − ventas P2P.
 *   Los pesos de las remesas VES → ARS son Bs ÷ Tasa (la que anotó 13_CuentasVes.gs en la fila).
 */
function dashCuentas_(ords, ok, ahora, zona, desde, tasas, pUYU) {
  var ciclo = ok.filter(function (o) { return o.f >= desde && o.mon && o.cant > 0; });
  var propio = function (c) { return /john ray/i.test(c.nombre); };   // movimientos tuyos: no son clientes
  var arsCli = (dashLeerClientesRemesa_(desde, ahora, 'ARS') || []).filter(function (c) { return c.f >= desde && !propio(c); });
  var vesCli = (dashLeerClientesRemesa_(desde, ahora, 'VES') || []).filter(function (c) { return c.f >= desde && !propio(c); });
  var t = tasas || [];
  var bal = {}, refsOtras = {};
  var b0 = function (m) { return bal[m] || (bal[m] = { mon: m, entra: [], sale: [], estimado: false }); };
  var suma = function (lista, f) { return lista.reduce(function (x, o) { return x + f(o); }, 0); };
  var add = function (m, lado, que, monto, n, est) {
    if (!n || !monto) return;
    b0(m)[lado].push({ que: que, monto: Math.round(monto), n: n, estimado: !!est });
    if (est) bal[m].estimado = true;
  };
  ['ARS', 'VES', 'UYU'].forEach(function (m) {
    var v = ciclo.filter(function (o) { return o.mon === m && o.tipo === 'Venta'; });
    var c = ciclo.filter(function (o) { return o.mon === m && o.tipo === 'Compra'; });
    add(m, 'entra', 'Vendiste USDT', suma(v, function (o) { return o.monto; }), v.length);
    add(m, 'sale', 'Compraste USDT', suma(c, function (o) { return o.monto; }), c.length);
  });
  var arsTot = suma(arsCli, function (c) { return c.ars; });
  add('ARS', 'entra', 'Clientes de remesas', arsTot, arsCli.length);
  // Los clientes que mandan a Colombia, Perú o dólares no cobran en Bs: sus pesos ≈ USDT de esas ventas × tu precio
  // del USDT en ARS. El resto cobra en Bs a la tasa neta.
  var cArs = ciclo.filter(function (o) { return o.mon === 'ARS' && o.tipo === 'Compra'; });
  var pArsCiclo = suma(cArs, function (o) { return o.cant; }) ? suma(cArs, function (o) { return o.monto; }) / suma(cArs, function (o) { return o.cant; }) : 0;
  var otrosDest = ciclo.filter(function (o) { return o.tipo === 'Venta' && remDestino_(o.mon); });
  var arsOtros = Math.min(arsTot, suma(otrosDest, function (o) { return o.cant; }) * pArsCiclo);
  var parteVes = arsTot ? 1 - arsOtros / arsTot : 0;
  var pagoBs = suma(arsCli, function (c) { var n = t.length ? dashNetaEn_(t, c.f) : 0; return c.ars * n; }) * parteVes;
  add('VES', 'sale', 'Bs a clientes ARS → VES', pagoBs, pagoBs ? arsCli.length : 0, arsOtros > 0);
  add('VES', 'entra', 'Clientes VES → ARS', suma(vesCli, function (c) { return c.ars; }), vesCli.length);
  var pagoArs = suma(vesCli, function (c) { var x = c.tasa || dashTasaEn_(t, c.f); return x ? c.ars / x : 0; });
  add('ARS', 'sale', 'Pesos a clientes VES → ARS', pagoArs, pagoArs ? vesCli.length : 0, false);
  // Zelle → ARS: los pesos que le diste al cliente (si vendiste en ARS para eso, esa venta ya entró arriba).
  var zl = remZelle_(ciclo, dashLeerClientesRemesa_(desde, ahora, 'USD')).lista.filter(function (z) { return z.pesos > 0; });
  add('ARS', 'sale', 'Pesos a clientes Zelle → ARS', suma(zl, function (z) { return z.pesos; }), zl.length, false);
  // Otras monedas de arbitraje (BRL…): lo que cobraste por vender queda en tu cuenta. Las de remesa (COP, PEN, USD)
  // no: esa plata va directo al familiar del cliente.
  var otras = {};
  ciclo.forEach(function (o) { if (['ARS', 'VES', 'UYU'].indexOf(o.mon) < 0 && !remDestino_(o.mon)) otras[o.mon] = 1; });
  Object.keys(otras).forEach(function (m) {
    var v = ciclo.filter(function (o) { return o.mon === m && o.tipo === 'Venta'; }), c = ciclo.filter(function (o) { return o.mon === m && o.tipo === 'Compra'; });
    add(m, 'entra', 'Vendiste USDT', suma(v, function (o) { return o.monto; }), v.length);
    add(m, 'sale', 'Compraste USDT', suma(c, function (o) { return o.monto; }), c.length);
    var mv = suma(v, function (o) { return o.monto; }) + suma(c, function (o) { return o.monto; }), cv = suma(v, function (o) { return o.cant; }) + suma(c, function (o) { return o.cant; });
    if (cv) refsOtras[m] = dashR_(mv / cv, 4);
  });
  var balanza = ['ARS', 'VES', 'UYU'].concat(Object.keys(otras)).filter(function (m) { return bal[m]; }).map(function (m) {
    var x = bal[m], e = suma(x.entra, function (i) { return i.monto; }), s2 = suma(x.sale, function (i) { return i.monto; });
    return { mon: m, entra: x.entra, sale: x.sale, totalEntra: e, totalSale: s2, neto: e - s2, estimado: x.estimado };
  });
  var cu = ciclo.filter(function (o) { return !o.cripto || o.cripto === 'USDT' || o.cripto === 'USDC'; });
  var uC = suma(cu.filter(function (o) { return o.tipo === 'Compra'; }), function (o) { return o.cant; });
  var uV = suma(cu.filter(function (o) { return o.tipo === 'Venta'; }), function (o) { return o.cant; });
  // Precio del USDT en cada moneda para pasar todo a USDT si el VPS no trae el del radar: la última fila de Tasas.
  var refs = { UYU: pUYU ? dashR_(pUYU, 2) : null, ARS: null, VES: null };
  Object.keys(refsOtras).forEach(function (m) { refs[m] = refsOtras[m]; });
  try {
    var sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName('Tasas');
    if (sh && sh.getLastRow() >= 2) {
      var enc = sh.getRange(1, 1, 1, sh.getLastColumn()).getValues()[0], fila = sh.getRange(2, 1, 1, sh.getLastColumn()).getValues()[0];
      refs.VES = +fila[enc.indexOf('USDT VES')] || null;
      refs.ARS = +fila[enc.indexOf('USDT ARS')] || null;
    }
  } catch (e) { logError_('dashCuentas_', e.message || e); }
  // Última orden cargada de cada exchange (si uno quedó atrás, faltan órdenes y la ganancia da de menos).
  var ultima = {};
  ords.forEach(function (o) { if (o.ex && (!ultima[o.ex] || o.f > ultima[o.ex])) ultima[o.ex] = o.f; });
  var ultimas = Object.keys(ultima).sort(function (a, b) { return ultima[b] - ultima[a]; }).map(function (ex) {
    return { ex: ex, f: Utilities.formatDate(ultima[ex], zona, 'dd/MM HH:mm'), dias: Math.floor((ahora - ultima[ex]) / 864e5) };
  });
  var fc = function (c) { return { f: Utilities.formatDate(c.f, zona, 'dd/MM'), nombre: c.nombre.replace(/^Bexo\s+/i, ''), monto: Math.round(c.ars), fila: c.fila }; };
  return {
    desde: Utilities.formatDate(desde, zona, 'dd/MM'),
    balanza: balanza,
    usdt: { compraste: dashR_(uC, 0), vendiste: dashR_(uV, 0), neto: dashR_(uC - uV, 0) },
    refs: refs,
    vesArs: vesCli.slice().sort(function (a, b) { return b.f - a.f; }).map(fc),
    vesArsBs: Math.round(suma(vesCli, function (c) { return c.ars; })),
    // Órdenes sin moneda (OKX a veces no la trae): no entran en ninguna cuenta.
    sinMoneda: ords.filter(function (o) { return (!o.mon || o.supuesto) && o.f >= desde && o.estado === 'Completada'; }).map(function (o) {
      return { f: Utilities.formatDate(o.f, zona, 'dd/MM HH:mm'), ex: o.ex, tipo: o.tipo, cant: dashR_(o.cant, 0), fila: o.fila };
    }),
    ultimas: ultimas,
    // Órdenes en apelación (Estado = "En apelación", a mano o desde la app): no cuentan hasta que se resuelvan.
    apelacion: ords.filter(function (o) { return /apelaci/i.test(o.estado) && o.f >= new Date(ahora.getTime() - 60 * 864e5); }).map(function (o) {
      return { f: Utilities.formatDate(o.f, zona, 'dd/MM'), ex: o.ex, tipo: o.tipo, cant: dashR_(o.cant, 0), mon: o.mon, monto: Math.round(o.monto || 0),
               dias: Math.floor((ahora - o.f) / 864e5), fila: o.fila };
    })
  };
}

