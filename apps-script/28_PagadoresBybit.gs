/**
 * 28_PagadoresBybit.gs — ¿Quién te paga las ventas de Bybit en Bs? (22/12, pedido de john)
 *
 * john les prohíbe a sus compradores de Bybit mandar más de PAGADORES_LIMITE_BS por orden y quiere ver, con todos los
 * que le pagan, si alguno puede afectarle la cuenta. La Brújula lo muestra en un apartado cerrado.
 *
 * De dónde sale:
 *   - Ordenes_P2P (Exchange = Bybit, Venta, VES): fecha, monto, apodo y estado de cada venta.
 *   - Hoja "Pagadores Bybit": lo que suma el teléfono (bybit_ordenes.py) a cada venta: nombre verificado (KYC) del
 *     comprador, su ID, el link a su perfil y, si la alarma ya le hizo la ficha, negativos y días de cuenta.
 *     La llena recibirOrdenesBybit_ (16_Bybit.gs) con pagadoresGuardar_.
 *   - "Movs Mercantil" (27_CotejoMercantil.gs): la entrada del mismo monto (±1 Bs) cerca de la orden. Cuando el
 *     recorrido lea el detalle de las entradas, trae también quién mandó la plata (columnas "Ordenante", "Cédula",
 *     "Banco origen", "Cuenta origen", que se leen por nombre y pueden no existir).
 *
 * Semáforo de cada comprador (lo más grave manda):
 *   🔴 pagó alguna orden de más del límite en los últimos 7 días · la plata la mandó otra persona (ordenante distinto
 *      del nombre de Bybit) · el mismo nombre compra con varias cuentas de Bybit · su cuenta de Bybit tiene menos de 30 días
 *   🟡 pagó más del límite antes de esta semana · le pagaron varias personas (cédulas distintas) · tiene negativos
 *   🟢 lo demás
 */
var HOJA_PAGADORES_BYBIT = 'Pagadores Bybit';
var ENC_PAGADORES_BYBIT = ['Orden', 'Fecha', 'Monto Bs', 'Apodo', 'ID', 'Nombre Bybit', 'Perfil', 'Negativos', 'Días cuenta'];
var PAGADORES_LIMITE_BS = 50000;
var PAGADORES_DIAS = 60;
var PAGADORES_PERFIL = 'https://www.bybit.com/fiat/trade/otc/profile/%s/USDT/USD/item';

/** Anota (o completa) las ventas en VES que mandó el teléfono con el nombre del comprador. */
function pagadoresGuardar_(lista) {
  var ventas = (lista || []).filter(function (o) {
    return o && o.numero && o.tipo === 'SELL' && o.fiat === 'VES' && (o.nombre || o.uid);
  });
  if (!ventas.length) return 0;
  var ss = SpreadsheetApp.getActiveSpreadsheet(), sh = ss.getSheetByName(HOJA_PAGADORES_BYBIT);
  if (!sh) {
    sh = ss.insertSheet(HOJA_PAGADORES_BYBIT);
    sh.getRange(1, 1, 1, ENC_PAGADORES_BYBIT.length).setValues([ENC_PAGADORES_BYBIT]).setFontWeight('bold');
    sh.setFrozenRows(1);
  }
  var filas = sh.getLastRow() > 1 ? sh.getRange(2, 1, sh.getLastRow() - 1, ENC_PAGADORES_BYBIT.length).getValues() : [];
  var porNum = {};
  filas.forEach(function (f, i) { porNum[String(f[0]).replace(/^'/, '')] = i; });
  var nuevas = 0;
  ventas.forEach(function (o) {
    var num = String(o.numero), i = porNum[num];
    var f = i === undefined ? ['', '', '', '', '', '', '', '', ''] : filas[i];
    var poner = function (col, v) { if (v !== undefined && v !== null && v !== '') f[col] = v; };
    poner(0, "'" + num);
    poner(1, o.hora ? new Date(Number(o.hora)) : '');
    poner(2, Number(o.total) || '');
    poner(3, o.contraparte);
    poner(4, o.uid ? "'" + o.uid : '');
    poner(5, o.nombre);
    poner(6, o.perfil);
    poner(7, o.negativos);
    poner(8, o.dias_cuenta);
    if (i === undefined) { porNum[num] = filas.length; filas.push(f); nuevas++; }
  });
  sh.getRange(2, 1, filas.length, ENC_PAGADORES_BYBIT.length).setValues(filas);
  return nuevas;
}

/** Lee una hoja entera como objetos por nombre de encabezado ({} si no existe). */
function pagadoresHoja_(nombre) {
  var sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(nombre);
  if (!sh || sh.getLastRow() < 2) return [];
  var v = sh.getDataRange().getValues(), h = v[0];
  return v.slice(1).map(function (r) {
    var o = {};
    h.forEach(function (k, i) { if (k) o[k] = r[i]; });
    return o;
  });
}

/** "José Pérez" → ['JOSE', 'PEREZ'] (sin tildes ni palabras de menos de 3 letras). */
function pagadoresPalabras_(t) {
  return String(t || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toUpperCase()
    .replace(/[^A-Z ]/g, ' ').split(/\s+/).filter(function (p) { return p.length >= 3 && ['DEL', 'LAS', 'LOS'].indexOf(p) < 0; });
}

/** ¿El nombre del banco y el de Bybit son la misma persona? null si falta alguno. Bastan 2 palabras en común
 * (o 1 si alguno tiene una sola): el banco suele abreviar ("PEREZ G JUAN C"). */
function pagadoresMismaPersona_(a, b) {
  var x = pagadoresPalabras_(a), y = pagadoresPalabras_(b);
  if (!x.length || !y.length) return null;
  var comunes = x.filter(function (p) { return y.indexOf(p) >= 0; }).length;
  return comunes >= Math.min(2, x.length, y.length);
}

/** ¿La entrada de Mercantil puede ser el pago de esta orden? Lo de siempre del cotejo (con hora: de 3 h antes a 24 h
 * después; sin hora: del mismo día a 4 días después) y, con hora, también la misma hora hasta 4 días después: el banco
 * fecha el lunes lo del fin de semana, también en el detalle, pero la hora es la real. */
function pagadoresEnVentana_(m, base) {
  if (cotejoEnVentana_(m, base, COTEJO_P2P_ANTES_MS, COTEJO_P2P_DESPUES_MS)) return true;
  if (!m.conHora) return false;
  var d = m.f - base, resto = ((d % 864e5) + 864e5) % 864e5;
  return d > 0 && d <= COTEJO_DIAS_BANCO * 864e5 + COTEJO_P2P_ANTES_MS &&
         (resto <= COTEJO_P2P_ANTES_MS || resto >= 864e5 - COTEJO_P2P_ANTES_MS);
}

/**
 * Lo que muestra la Brújula. fuentes (para probar sin planilla): {ordenes, pagadores, movs, ahora, zona}.
 * Devuelve {limite, dias, mercantilDesde, resumen, compradores: [...]} o null si no hay ventas de Bybit en Bs.
 */
function pagadoresBybit_(fuentes) {
  fuentes = fuentes || {};
  var ahora = fuentes.ahora || new Date(), zona = fuentes.zona || Session.getScriptTimeZone();
  var desde = new Date(ahora.getTime() - PAGADORES_DIAS * 864e5), semana = ahora.getTime() - 7 * 864e5;
  var hora = function (f) { return Utilities.formatDate(f, zona, 'dd/MM HH:mm'); };
  var ords = (fuentes.ordenes || dashLeerOrdenes_()).filter(function (o) {
    return o.ex === 'Bybit' && o.tipo === 'Venta' && o.mon === 'VES' && o.monto > 0 && o.f >= desde &&
           (o.estado === 'Completada' || o.estado === 'En curso' || o.estado === 'En apelación');
  }).sort(function (a, b) { return a.f - b.f; });
  if (!ords.length) return null;

  var extra = {};
  (fuentes.pagadores || pagadoresHoja_(HOJA_PAGADORES_BYBIT)).forEach(function (p) {
    extra[String(p['Orden'] || '').replace(/^'/, '')] = p;
  });

  // Entradas de Mercantil (las de la hoja del cotejo), para ver con qué cuenta llegó cada orden.
  var movs = (fuentes.movs || pagadoresHoja_(HOJA_MOVS_MERCANTIL)).map(function (r) {
    var real = dashFecha_(r['Hora real']), f = real || (r['Fecha'] instanceof Date ? r['Fecha'] : dashFecha_(r['Fecha']));
    return { f: f, conHora: !!real || !!(f && (f.getHours() !== 12 || f.getMinutes() !== 0)), monto: dashNum_(r['Monto Bs']),
             cuenta: String(r['Cuenta'] || ''), desc: String(r['Descripción'] || ''),
             ordenante: String(r['Ordenante'] || '').trim(), cedula: String(r['Cédula'] || '').replace(/^'/, '').trim(),
             banco: String(r['Banco origen'] || '').trim(), origen: String(r['Cuenta origen'] || '').replace(/^'/, '').trim() };
  }).filter(function (m) { return m.f && m.monto; });
  var mercantilDesde = movs.reduce(function (min, m) { return !min || m.f < min ? m.f : min; }, null);   // hasta dónde se leyó
  movs = movs.filter(function (m) { return m.monto > 0; });
  var usados = {};

  var grupos = {}, orden = [];
  ords.forEach(function (o) {
    var x = extra[o.orden] || {}, uid = String(x['ID'] || '').replace(/^'/, '');
    var k = uid ? 'id:' + uid : 'apodo:' + (o.contra || '?');
    var g = grupos[k];
    if (!g) {
      g = grupos[k] = { apodo: o.contra || String(x['Apodo'] || '') || '?', uid: uid, nombres: {}, perfil: '', negativos: null,
                        diasCuenta: null, ordenes: [], cuentas: {} };
      orden.push(k);
    }
    if (x['Nombre Bybit']) g.nombres[String(x['Nombre Bybit']).trim()] = 1;
    if (x['Perfil']) g.perfil = String(x['Perfil']);
    if (x['Negativos'] !== '' && x['Negativos'] != null) g.negativos = Number(x['Negativos']);
    if (x['Días cuenta'] !== '' && x['Días cuenta'] != null) g.diasCuenta = Number(x['Días cuenta']);
    if (o.contra) g.apodo = o.contra;

    // La entrada de Mercantil del mismo monto, la más cercana en el tiempo y no usada por otra orden.
    var m = movs.filter(function (m, i) {
      m._i = i;
      return !usados[i] && Math.abs(m.monto - o.monto) <= COTEJO_TOLERANCIA_BS &&
             pagadoresEnVentana_(m, o.f);
    }).sort(function (a, b) { return Math.abs(a.f - o.f) - Math.abs(b.f - o.f); })[0];
    if (m) usados[m._i] = 1;
    var llego = m ? { f: Utilities.formatDate(m.f, zona, m.conHora ? 'dd/MM HH:mm' : 'dd/MM'), cuenta: m.cuenta,
                      canal: /pago m[oó]vil/i.test(m.desc) ? 'Pago móvil' : /c[aá]mara|inmediato/i.test(m.desc) ? 'Transferencia' : m.desc,
                      ordenante: m.ordenante, cedula: m.cedula, banco: m.banco, origen: m.origen } : null;
    // Quién pagó se cuenta por cédula: dos personas distintas pueden mandar desde la misma cuenta (lo vio el hilo de
    // Mercantil en las grabaciones). Sin cédula, por nombre del ordenante. Sin ninguno, no cuenta (no es raro).
    if (llego && (llego.cedula || llego.ordenante)) g.cuentas[(llego.cedula || llego.ordenante).replace(/\D/g, '') || llego.ordenante] = 1;
    g.ordenes.push({ ms: o.f.getTime(), f: hora(o.f), monto: Math.round(o.monto), estado: o.estado, orden: o.orden,
                     llego: llego, leido: !!(mercantilDesde && o.f >= mercantilDesde) });
  });

  // El mismo nombre verificado con varias cuentas de Bybit.
  var porNombre = {};
  orden.forEach(function (k) {
    Object.keys(grupos[k].nombres).forEach(function (nm) {
      var clave = pagadoresPalabras_(nm).sort().join(' ');
      if (clave) (porNombre[clave] = porNombre[clave] || []).push(k);
    });
  });

  var compradores = orden.map(function (k) {
    var g = grupos[k], nombres = Object.keys(g.nombres), rojo = [], amarillo = [];
    var mas = g.ordenes.filter(function (o) { return o.monto > PAGADORES_LIMITE_BS; });
    var masSemana = mas.filter(function (o) { return o.ms >= semana; });
    if (masSemana.length) rojo.push(masSemana.length + (masSemana.length === 1 ? ' orden' : ' órdenes') + ' de más de ' + fmtEntero_(PAGADORES_LIMITE_BS) + ' Bs esta semana (la mayor, ' + fmtEntero_(Math.max.apply(null, masSemana.map(function (o) { return o.monto; }))) + ')');
    else if (mas.length) amarillo.push(mas.length + (mas.length === 1 ? ' orden' : ' órdenes') + ' de más de ' + fmtEntero_(PAGADORES_LIMITE_BS) + ' Bs (la última el ' + mas[mas.length - 1].f.slice(0, 5) + ')');
    // Otra persona: el banco da un nombre y no coincide con ninguno de los de Bybit de este comprador.
    var terceros = g.ordenes.filter(function (o) {
      return o.llego && o.llego.ordenante && nombres.length &&
             !nombres.some(function (nm) { return pagadoresMismaPersona_(o.llego.ordenante, nm) !== false; });
    });
    terceros.forEach(function (o) { o.tercero = true; });
    if (terceros.length) rojo.push('le pagó otra persona: ' + terceros.map(function (o) { return o.llego.ordenante; }).filter(function (x, i, a) { return a.indexOf(x) === i; }).join(', '));
    if (nombres.length > 1) rojo.push('su cuenta de Bybit cambió de nombre: ' + nombres.join(' / '));
    var otras = [];
    nombres.forEach(function (nm) {
      (porNombre[pagadoresPalabras_(nm).sort().join(' ')] || []).forEach(function (k2) { if (k2 !== k && otras.indexOf(k2) < 0) otras.push(k2); });
    });
    if (otras.length) rojo.push('el mismo nombre compra también como ' + otras.map(function (k2) { return grupos[k2].apodo; }).join(', '));
    if (g.diasCuenta !== null && g.diasCuenta >= 0 && g.diasCuenta < 30) rojo.push('cuenta de Bybit de ' + g.diasCuenta + ' días');
    var nCuentas = Object.keys(g.cuentas).length;
    if (nCuentas > 1) amarillo.push('le pagaron ' + nCuentas + ' personas distintas (por cédula)');
    if (g.negativos) amarillo.push(g.negativos + (g.negativos === 1 ? ' negativo' : ' negativos') + ' en Bybit');
    var total = g.ordenes.reduce(function (s, o) { return s + o.monto; }, 0);
    var porDia = {};
    g.ordenes.forEach(function (o) { var d = o.f.slice(0, 5); porDia[d] = (porDia[d] || 0) + o.monto; });
    var diaMax = Object.keys(porDia).sort(function (a, b) { return porDia[b] - porDia[a]; })[0];
    var ult = g.ordenes[g.ordenes.length - 1];
    return {
      apodo: g.apodo, nombre: nombres.join(' / '), uid: g.uid,
      perfil: g.perfil ? PAGADORES_PERFIL.replace('%s', encodeURIComponent(g.perfil)) : '',
      color: rojo.length ? 'rojo' : amarillo.length ? 'amarillo' : 'verde', motivos: rojo.concat(amarillo),
      ordenes: g.ordenes.length, total: total, mayor: Math.max.apply(null, g.ordenes.map(function (o) { return o.monto; })),
      masLimite: mas.length, diaMax: diaMax ? { dia: diaMax, bs: porDia[diaMax] } : null,
      negativos: g.negativos, diasCuenta: g.diasCuenta, cuentasBanco: nCuentas,
      ultima: ult.f, ultimaMs: ult.ms,
      lista: g.ordenes.slice(-20).reverse().map(function (o) {
        return { f: o.f, monto: o.monto, estado: o.estado, mas: o.monto > PAGADORES_LIMITE_BS, tercero: !!o.tercero,
                 llego: o.llego, leido: o.leido };
      })
    };
  });
  var peso = { rojo: 0, amarillo: 1, verde: 2 };
  compradores.sort(function (a, b) { return peso[a.color] - peso[b.color] || b.ultimaMs - a.ultimaMs; });
  var cuenta = function (c) { return compradores.filter(function (x) { return x.color === c; }).length; };
  return {
    limite: PAGADORES_LIMITE_BS, dias: PAGADORES_DIAS, hora: hora(ahora),
    conNombre: Object.keys(extra).length > 0,
    conOrdenante: movs.some(function (m) { return m.ordenante || m.origen; }),
    mercantilDesde: mercantilDesde ? Utilities.formatDate(mercantilDesde, zona, 'dd/MM') : '',
    resumen: { compradores: compradores.length, ordenes: ords.length, total: Math.round(ords.reduce(function (s, o) { return s + o.monto; }, 0)),
               masLimite: ords.filter(function (o) { return o.monto > PAGADORES_LIMITE_BS; }).length,
               rojos: cuenta('rojo'), amarillos: cuenta('amarillo') },
    compradores: compradores
  };
}
