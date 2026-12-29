// Prueba sin Google el capture al cliente: node pruebas/probar_capture_cliente_appscript.js (desde la raíz del repo)
const fs=require('fs'),vm=require('vm');
const enviados=[], errores=[]; let respuesta={code:201,txt:'{}'};
const cache={};
const ctx={console, C:{TELEFONO:3,NOMBRE:2}, WAHA_URL:'http://waha', WAHA_API_KEY:'k', MI_TELEFONO:'59899000000',
  propsBot_:()=>({getProperty:k=>k==='ORDENES_TOKEN'?'tok':null}),
  hojaMovimientos_:()=>null,
  filaPorId_:(sh,id)=>id==='MOV-1'?{datos:['MOV-1','Cliente','+58 414-000-0000']}:(id==='MOV-2'?{datos:['MOV-2','X','']}:null),
  logError_:(e,d)=>errores.push(e+' '+d),
  CacheService:{getScriptCache:()=>({get:k=>cache[k]||null,put:(k,v)=>{cache[k]=v;}})},
  ContentService:{createTextOutput:t=>({t,setMimeType(){return JSON.parse(t);}}),MimeType:{JSON:1}},
  UrlFetchApp:{fetch:(u,o)=>{enviados.push({u,p:JSON.parse(o.payload)});return {getResponseCode:()=>respuesta.code,getContentText:()=>respuesta.txt};}},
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
console.log(bien+'/'+total+' bien'); process.exit(bien===total?0:1);
