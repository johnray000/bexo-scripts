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
 *   COP, PEN, USD: venta → remesa (no hay tasa para unirlas) · compra → arbitraje de esa moneda.
 *   Otras (BRL…): todo arbitraje de esa moneda.
 * Si no puedo leer Movimientos o Tasas, todas las ventas VES cuentan como remesa (como antes) y se avisa.
 */
var REM_TOLERANCIA = 0.03;
var REM_DESTINOS = ['COP', 'PEN', 'USD'];   // además de VES: monedas donde una venta paga una remesa
var REM_ANTES_MS = 36e5, REM_DESPUES_MS = 48 * 36e5;

/** Clientes BEXO que mandaron pesos: [{f, ars, nombre, fila}] de Movimientos (CONTADO, ARS). null si no se puede leer. */
function dashLeerClientesRemesa_(desde, ahora) {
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
      if (String(r[h['Estado']]).trim() !== 'CONTADO' || String(r[h['Moneda']]).trim() !== 'ARS') return;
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
      lista.push({ f: f, ars: ars, nombre: String(r[h['Nombre']] || ''), fila: i + 2 });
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
    var iF = v[0].indexOf('Fecha'), iN = v[0].indexOf('Tasa neta');
    if (iF < 0 || iN < 0) return null;
    return v.slice(1).map(function (r) { return { f: dashFecha_(r[iF]), neta: +r[iN] || 0 }; })
      .filter(function (x) { return x.f && x.neta > 0 && x.neta < 5; })
      .sort(function (a, b) { return a.f - b.f; });
  } catch (e) {
    logError_('dashLeerTasasNeta_', e.message || e);
    return null;
  }
}

function dashNetaEn_(tasas, f) {
  var neta = 0;
  for (var i = 0; i < tasas.length; i++) { if (tasas[i].f <= f) neta = tasas[i].neta; else break; }
  return neta || (tasas.length ? tasas[0].neta : 0);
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
  ciclo.forEach(function (o) {
    var compra = o.tipo === 'Compra';
    if (o.mon === 'UYU') { var u = a0('UYU'); if (compra) u.entro += o.cant; else u.salio += o.cant; u.n++; }
    else if (o.mon === 'VES') {
      if (compra) { a0('VES').entro += o.cant; arb.VES.n++; }
      else if (!puedeUnir || unida[o.fila]) dest(o);
      else sueltas.push(o);
    } else if (o.mon === 'ARS') {
      if (compra) arsCompras.push(o); else { a0('ARS').salio += o.cant; arb.ARS.n++; }
    } else if (compra) { a0(o.mon).entro += o.cant; arb[o.mon].n++; }
    else if (REM_DESTINOS.indexOf(o.mon) >= 0) dest(o);
    else { a0(o.mon).salio += o.cant; arb[o.mon].n++; }   // BRL u otra moneda que no es destino de remesas: arbitraje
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
    var v = vuelta('Remesas', 'ARS → ' + ds.map(function (d) { return d.moneda; }).join(', '), rem, 'repusiste|con ARS');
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
 * Ganancia estimada por día (en USDT) de las últimas 6 semanas, separada en arbitraje UYU, remesas y otros arbitrajes.
 *   Arbitraje (cualquier moneda): cada VENTA deja cant × (precio de venta / precio de recompra − 1). El precio de
 *     recompra es el promedio de tus compras en esa moneda desde 7 días antes hasta 2 días después de la venta
 *     (si no hubo, el de las 6 semanas). La compra en sí no suma: su costo ya está en la venta.
 *   Remesa en Bs: el cliente pagó en pesos y vos vendiste USDT para darle sus Bs. Deja
 *     cant × (precio VES / (tasa neta × precio de recompra ARS) − 1): los USDT que comprás con sus pesos menos los que vendiste.
 *   Remesas en otras monedas (COP, PEN, USD): no hay tasa para saber cuánto pagó el cliente, así que no suman (se avisa).
 * Es una estimación: la recompra real puede ser otro día y a otro precio.
 */
function dashGanancias_(ok, ahora, zona, desde, esRemesa, tasas) {
  var dia0 = function (d) { return new Date(d.getFullYear(), d.getMonth(), d.getDate()); };
  var hoy = dia0(ahora);
  var lunes = new Date(hoy.getTime() - ((hoy.getDay() + 6) % 7) * 864e5);
  var inicio = new Date(lunes.getTime() - 5 * 7 * 864e5);   // 6 semanas, de lunes a domingo
  var ords = ok.filter(function (o) { return o.f >= new Date(inicio.getTime() - 7 * 864e5) && o.mon && o.cant > 0 && o.monto > 0; });
  var precio = function (o) { return o.monto / o.cant; };
  var recompra = function (mon, f) {   // promedio ponderado de compras en mon cerca de f
    var t = f.getTime(), m = 0, c = 0, m2 = 0, c2 = 0;
    ords.forEach(function (o) {
      if (o.tipo !== 'Compra' || o.mon !== mon) return;
      m2 += o.monto; c2 += o.cant;
      if (o.f.getTime() >= t - 7 * 864e5 && o.f.getTime() <= t + 2 * 864e5) { m += o.monto; c += o.cant; }
    });
    return c ? m / c : c2 ? m2 / c2 : 0;
  };
  var dias = {}, sinTasa = 0, sinTasaN = 0;
  var d0 = function (f) {
    var k = +dia0(f);
    return dias[k] || (dias[k] = { uyu: 0, rem: 0, otros: 0, n: 0 });
  };
  ords.forEach(function (o) {
    if (o.f < inicio) return;
    var d = d0(o.f);
    d.n++;
    if (o.tipo !== 'Venta') return;
    if (esRemesa && esRemesa[o.fila]) {
      var neta = o.mon === 'VES' && tasas && tasas.length ? dashNetaEn_(tasas, o.f) : 0, pa = recompra('ARS', o.f);
      if (neta && pa) d.rem += o.cant * (precio(o) / (neta * pa) - 1);
      else { sinTasa += o.cant; sinTasaN++; }
      return;
    }
    var pc = recompra(o.mon, o.f);
    if (!pc) return;
    d[o.mon === 'UYU' ? 'uyu' : 'otros'] += o.cant * (precio(o) / pc - 1);
  });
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
  return {
    hoy: ultimos[13].total, ultimos: ultimos, semanas: semanas, ciclo: dashR_(ciclo, 0),
    cicloPartes: { uyu: dashR_(partes.uyu, 1), rem: dashR_(partes.rem, 1), otros: dashR_(partes.otros, 1) }, cicloDiasTrabajados: nCiclo,
    ritmo: { porDia: dashR_(suma14 / 14, 1), porDiaTrabajado: trab14 ? dashR_(suma14 / trab14, 1) : null, mes: Math.round(suma14 / 14 * 30) },
    rem7: dashR_(rem7, 1),
    cicloDesde: Utilities.formatDate(desde, zona, 'dd/MM'), cicloCompleto: dia0(desde) >= inicio,
    sinTasa: sinTasaN ? { ordenes: sinTasaN, usdt: dashR_(sinTasa, 0) } : null
  };
}
