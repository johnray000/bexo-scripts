// Prueba sin Google el capture al cliente: node pruebas/probar_capture_cliente_appscript.js (desde la raíz del repo)
const fs=require('fs'),vm=require('vm');
const enviados=[], errores=[]; let respuesta={code:201,txt:'{}'};
const cache={}; let chat=[], cae=false;
const ctx={console, C:{TELEFONO:3,NOMBRE:2}, WAHA_URL:'http://waha', WAHA_API_KEY:'k', MI_TELEFONO:'59899000000',
  propsBot_:()=>({getProperty:k=>k==='ORDENES_TOKEN'?'tok':null}),
  hojaMovimientos_:()=>null,
  filaPorId_:(sh,id)=>id==='MOV-1'?{datos:['MOV-1','Cliente','+58 414-000-0000']}:(id==='MOV-2'?{datos:['MOV-2','X','']}:null),
  logError_:(e,d)=>errores.push(e+' '+d),
  CacheService:{getScriptCache:()=>({get:k=>cache[k]||null,put:(k,v)=>{cache[k]=v;},remove:k=>{delete cache[k];}})},
  LockService:{getUserLock:()=>({waitLock(){},releaseLock(){}})},escGet_:()=>chat,
  ContentService:{createTextOutput:t=>({t,setMimeType(){return JSON.parse(t);}}),MimeType:{JSON:1}},
  UrlFetchApp:{fetch:(u,o)=>{enviados.push({u,p:JSON.parse(o.payload)});if(cae)throw new Error('Timeout');return {getResponseCode:()=>respuesta.code,getContentText:()=>respuesta.txt};}},
  Logger:{log:()=>{}}};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('apps-script/29_CaptureCliente.gs','utf8'),ctx);
const img='A'.repeat(500); let bien=0, total=0;
const ver=(n,ok,d)=>{total++;bien+=!!ok;console.log((ok?'BIEN ':'MAL  ')+n+(ok?'':' → '+JSON.stringify(d)));};
let r=ctx.captureClienteWeb_({captureCliente:'MOV-1',imagen:img,token:'mal'});
ver('token malo: no manda',r.error==='no autorizado'&&!enviados.length,r);
r=ctx.captureClienteWeb_({captureCliente:'MOV-1',imagen:img,token:'tok'});
ver('manda la foto al teléfono del cliente',r.ok&&enviados.length===1&&enviados[0].u==='http://waha/api/sendImage'&&enviados[0].p.chatId==='584140000000@c.us'&&enviados[0].p.file.data===img,{r,e:enviados});
r=ctx.captureClienteWeb_({captureCliente:'MOV-1',imagen:img,token:'tok'});
ver('la segunda vez no la repite',r.ok&&r.estado==='ya enviado'&&enviados.length===1,r);
r=ctx.captureClienteWeb_({captureCliente:'MOV-1#2',imagen:img,token:'tok'});
ver('reparto: el pago 2 va aparte, al mismo cliente',r.ok&&enviados.length===2&&enviados[1].p.chatId==='584140000000@c.us',r);
r=ctx.captureClienteWeb_({captureCliente:'MOV-9',imagen:img,token:'tok'});
ver('comprobante que no existe',r.error&&/no encontré/.test(r.error)&&enviados.length===2,r);
r=ctx.captureClienteWeb_({captureCliente:'MOV-2',imagen:img,token:'tok'});
ver('sin teléfono',r.error&&/teléfono/.test(r.error),r);
respuesta={code:422,txt:'{"message":"Available in WAHA Plus"}'};
r=ctx.captureClienteWeb_({captureCliente:'MOV-1#3',imagen:img,token:'tok'});
ver('WAHA sin fotos: lo dice en palabras y no lo marca como enviado',r.error&&/no deja mandar fotos/.test(r.error)&&!cache['capt_MOV-1#3']&&errores.length===1,r);
r=ctx.captureClienteWeb_({captureCliente:'MOV-1#4',imagen:'',token:'tok'});
ver('foto vacía',r.error==='la foto llegó vacía',r);
respuesta={code:201,txt:'{}'};
ver('probarCaptureCliente te la manda a vos',ctx.probarCaptureCliente().ok&&enviados[enviados.length-1].p.chatId==='59899000000@c.us',enviados[enviados.length-1]);
// 30/12: el capture del chat de Binance se lee antes de darlo por bueno, sin mandar nada
const antes=enviados.length, rev=(lectura,monto)=>{ctx.leerComprobante_=()=>lectura;return ctx.captureClienteWeb_({captureCliente:'MOV-1',revisar:true,monto:monto,imagen:img,token:'tok'});};
ver('revisar: mismo monto',rev({es_comprobante:true,monto:47600},47600).ok===true);
ver('revisar: otro monto',/dice Bs 40000/.test(rev({es_comprobante:true,monto:40000},47600).error));
ver('revisar: no es comprobante',rev({es_comprobante:false},47600).error==='no es un comprobante');
ver('revisar: no se pudo leer',rev(null,47600).error==='no pude leerlo');
ver('revisar no manda nada',enviados.length===antes);
ctx.captureClienteWeb_({captureCliente:'MOV-1#7',imagen:'/9j/'+img,token:'tok'});
ver('un JPG va como JPG',enviados[enviados.length-1].p.file.mimetype==='image/jpeg');
// ventas a mano: de qué cliente puede ser
const D=vm.runInContext('Date',ctx), h=t=>new D(Date.now()-t*3600e3);
Object.assign(ctx,{E_DESC:'DESCARTADO',E_DUPL:'DUPLICADO',nombreTarjeta_:x=>x,tasaComprobante_:()=>0.5,bsAEnviar_:(a,t)=>a*t,urlFin_:i=>'https://x/'+i,
  Utilities:{formatDate:()=>'10:00'},Session:{getScriptTimeZone:()=>'x'}});
ctx.C={TELEFONO:3,NOMBRE:2,ID:1,RECIBIDO:4,ESTADO:5,MONEDA:6,MONTO:7}; cache['capt_Y']='1';
const F=[['ID'],['A','Ana','54911',h(1),'LEIDO','ARS',20000],['B','Beto','54912',h(2),'CONTADO','ARS',10000],['D','Dup','54913',h(1),'DUPLICADO','ARS',10000],
  ['V','Viejo','54914',h(30),'LEIDO','ARS',10000],['Y','Ya','54915',h(1),'LEIDO','ARS',10000],['U','Uy','598',h(1),'LEIDO','UYU',10000]];
ctx.hojaMovimientos_=()=>({getDataRange:()=>({getValues:()=>F})});
const cl=ctx.captureClienteWeb_({captureCliente:'-',candidatos:5000,token:'tok'});
ver('candidatos: el de Bs más parecidos primero, sin viejos, duplicados, otra moneda ni ya enviados',cl.ok&&cl.clientes.map(x=>x.id).join()==='B,A',cl);
// 30/12: la planilla o WAHA lentas
ctx.C={TELEFONO:3,NOMBRE:2};ctx.hojaMovimientos_=()=>null;
const pide=(mov,x)=>ctx.captureClienteWeb_(Object.assign({captureCliente:mov,imagen:img,token:'tok'},x)), va=()=>enviados.length;
ver('consultar uno sin mandar: nada, y no manda',(()=>{const a=va();return pide('MOV-1#20',{consultar:true}).estado==='nada'&&va()===a;})());
cache['capt_MOV-1#21']='E'+Date.now();
ver('si otro pedido lo está mandando, no lo repite',(()=>{const a=va();return pide('MOV-1#21').estado==='enviando'&&va()===a;})());
cae=true; r=pide('MOV-1#22'); cae=false;
ver('WAHA no contesta: queda en duda',r.estado==='duda'&&!r.ok&&pide('MOV-1#22',{consultar:true}).estado==='duda',r);
ver('en duda no repite solo',(()=>{const a=va();return pide('MOV-1#22').estado==='duda'&&va()===a;})());
ver('con Mandar de nuevo, sí',(()=>{const a=va();return pide('MOV-1#22',{denuevo:true}).ok&&va()===a+1;})());
ver('ya enviado: ni con Mandar de nuevo',(()=>{const a=va();return pide('MOV-1#22',{denuevo:true}).estado==='ya enviado'&&va()===a;})());
cae=true; pide('MOV-1#23'); cae=false; chat=[{fromMe:true,hasMedia:true,timestamp:Math.floor(Date.now()/1000)}];
ver('en duda, pero la foto está en el chat: enviado',pide('MOV-1#23',{consultar:true}).estado==='enviado'); chat=[];
cache['capt_MOV-1#24']='E'+(Date.now()-8*60e3);
ver('un envío cortado a la mitad queda en duda',pide('MOV-1#24',{consultar:true}).estado==='duda');
// 30/12 (john): si el capture ya se lo mandó él, no se repite
let lecturas=0, monto=47600, esComp=true, sinLeer=false, chatCae=null;
Object.assign(ctx,{telefonoChat_:p=>String(p.to||'').replace(/\D/g,''),esComprobanteMedia_:m=>m.hasMedia&&!m.audio,
  leerComprobante_:()=>{lecturas++;return sinLeer?null:{es_comprobante:esComp,monto:monto};},
  escGet_:u=>{if(chatCae)throw new Error(chatCae);return u.includes('/messages/')?{media:{url:'http://waha/f'}}:chat;}});
ctx.Utilities.base64Encode=()=>'x';
let nEnv=0; ctx.UrlFetchApp.fetch=(u,o)=>{if(o.payload)nEnv++;return {getResponseCode:()=>200,getContentText:()=>JSON.stringify({id:'true_584140000000@c.us_BOTBOT'+nEnv}),getBlob:()=>({getBytes:()=>[]})};};
const T0=Math.floor(Date.now()/1000), limpia=()=>{Object.keys(cache).forEach(k=>delete cache[k]);chat=[];lecturas=0;monto=47600;esComp=true;sinLeer=false;chatCae=null;nEnv=0;};
const foto=(id,x)=>ctx.anotarFotoTuya_(Object.assign({id:'true_584140000000@c.us_'+id,to:'584140000000@c.us',hasMedia:true,timestamp:T0,media:{url:'http://waha/x'}},x));
const V={monto:47600,desde:T0-300}, manda=(m,x)=>pide(m,Object.assign({},V,x)), cons=(m,x)=>pide(m,Object.assign({consultar:true},V,x));
limpia(); r=manda('MOV-1'); ver('sin foto tuya: la manda',r.ok&&r.estado==='enviado'&&nEnv===1,r);
foto('BOTBOT1'); r=manda('MOV-1#2'); ver('la foto que mandó el bot por otra venta no cuenta como tuya',r.estado==='enviado'&&nEnv===2&&!lecturas,r);
limpia(); foto('AAAAAA'); r=cons('MOV-1'); ver('mandaste el capture: lo reconoce por los Bs',r.estado==='a mano',r);
r=manda('MOV-1'); ver('y no lo repite',r.ok&&r.estado==='a mano'&&nEnv===0&&lecturas===1,r);
r=cons('MOV-1#2'); ver('una foto cuenta para una sola venta',r.estado==='nada',r);
limpia(); foto('AAAAAA'); monto=5000; r=manda('MOV-1'); ver('foto tuya por otros Bs: es de otra cosa, lo manda',r.estado==='enviado'&&nEnv===1,r);
limpia(); foto('AAAAAA'); esComp=false; r=manda('MOV-1'); ver('foto que no es comprobante: lo manda',r.estado==='enviado',r);
limpia(); foto('AAAAAA',{timestamp:T0-900}); r=manda('MOV-1'); ver('foto de antes de la orden: no cuenta',r.estado==='enviado'&&!lecturas,r);
limpia(); foto('AAAAAA'); sinLeer=true; r=manda('MOV-1'); ver('no se puede leer: no la manda, pregunta',!r.ok&&r.estado==='quiza'&&nEnv===0,r);
cons('MOV-1');cons('MOV-1'); ver('y no la lee de nuevo en cada consulta',lecturas===1,lecturas);
r=manda('MOV-1',{denuevo:true}); ver('si decís Mandarlo, sale',r.estado==='enviado'&&nEnv===1,r);
limpia(); foto('AAAAAA',{audio:true}); r=manda('MOV-1'); ver('un audio tuyo no cuenta',r.estado==='enviado'&&!lecturas,r);
limpia(); chat=[{id:'true_584140000000@c.us_CCCCCC',fromMe:true,hasMedia:true,timestamp:T0}]; r=cons('MOV-1'); const sinVps=r.estado==='nada'; r=manda('MOV-1');
ver('webhook cortado: la encuentra en el chat antes de mandar (consultar no le pregunta al VPS)',sinVps&&r.estado==='a mano'&&nEnv===0,r);
limpia(); chatCae='Timeout'; r=manda('MOV-1'); ver('WhatsApp no contesta: no manda y queda para reintentar',r.error==='WhatsApp no contesta'&&nEnv===0&&!cache['capt_MOV-1'],r);
limpia(); chatCae='WAHA 404 en x'; r=manda('MOV-1'); ver('chat que no se deja leer: lo manda igual',r.estado==='enviado',r);
console.log(bien+'/'+total+' bien'); process.exit(bien===total?0:1);
