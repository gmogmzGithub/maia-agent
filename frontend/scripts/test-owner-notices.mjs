import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire, Module } from 'node:module';
import { test, after } from 'node:test';
import ts from 'typescript';
import { JSDOM } from 'jsdom';
const require=createRequire(import.meta.url);
const dom=new JSDOM('<main></main>',{url:'https://example.test'});
globalThis.window=dom.window;globalThis.document=dom.window.document;globalThis.IS_REACT_ACT_ENVIRONMENT=true;
const React=require('react'),{act}=React;
const {createRoot}=await import('react-dom/client');
function load(path){const compiled=new Module(path);compiled.require=id=>id==="./OwnerNoticeStatus"?{default:Status}:require(id);compiled._compile(ts.transpileModule(readFileSync(path,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText,path);return compiled.exports.default;}
const Pending=load('src/main-website/components/OwnerPendingActions.tsx');
const Status=load('src/main-website/components/OwnerNoticeStatus.tsx');
const Updates=load('src/main-website/components/OwnerUpdates.tsx');
async function mount(view){const root=createRoot(document.querySelector('main'));await act(async()=>root.render(view));return()=>act(async()=>root.unmount());}
after(()=>dom.window.close());
test('several pending agreements have individual review actions without accepting',async()=>{
  const rows=[{id:'one',status:'approved',data:{title:'Casa uno'}},{id:'two',status:'approved',data:{title:'Casa dos'}},{id:'old',status:'accepted',data:{title:'Ya aceptada'}}],opened=[];
  const close=await mount(React.createElement(Pending,{rows,onOpen:row=>opened.push(row.id)}));
  try{assert.match(document.body.textContent,/2 acuerdos/);assert.equal(document.querySelectorAll('button').length,2);await act(async()=>document.querySelectorAll('button')[1].click());assert.deepEqual(opened,['two']);assert.equal(rows[1].status,'approved');assert.doesNotMatch(document.body.textContent,/Ya aceptada/);}finally{await close();}
});
test('the pending banner disappears once agreements are accepted',async()=>{const close=await mount(React.createElement(Pending,{rows:[{status:'accepted'}],onOpen:()=>assert.fail()}));try{assert.equal(document.querySelector('section'),null);}finally{await close();}});
test('simulation is never shown as WhatsApp delivered',async()=>{const close=await mount(React.createElement(Status,{notices:[{channel:'email',notice:'approval',status:'delivered'},{channel:'whatsapp',notice:'approval',status:'simulated'}]}));try{assert.match(document.body.textContent,/Correo: entregado/);assert.match(document.body.textContent,/WhatsApp: simulado.*no se envió/);assert.doesNotMatch(document.body.textContent,/WhatsApp: entregado/);}finally{await close();}});

test('all owner updates retain their own email and WhatsApp results and update without remounting',async()=>{
 const root=createRoot(document.querySelector('main'));
 const first={id:'one',title:'Propiedad publicada',message:'Visible en el catálogo',created_at:'2026-12-13T18:00:00-06:00',notice:'published',channels:[{channel:'email',notice:'published',status:'delivered'},{channel:'whatsapp',notice:'published',status:'simulated'}]};
 try{await act(async()=>root.render(React.createElement(Updates,{updates:[first]})));assert.match(document.body.textContent,/Última actualización: Propiedad publicada/);assert.match(document.body.textContent,/WhatsApp: simulado/);
 const next={...first,id:'two',title:'Propiedad retirada',notice:'update',message:'Fuera del catálogo',channels:[{channel:'email',notice:'update',status:'pending'},{channel:'whatsapp',notice:'update',status:'pending'}]};
 await act(async()=>root.render(React.createElement(Updates,{updates:[next,first]})));assert.match(document.body.textContent,/Última actualización: Propiedad retirada/);assert.match(document.querySelector('summary').textContent,/actualizaciones \(2\)/);assert.equal(document.querySelectorAll('li').length,2);assert.match(document.body.textContent,/Correo: pendiente de envío/);assert.doesNotMatch(document.body.textContent,/WhatsApp: entregado/);
 }finally{await act(async()=>root.unmount());}
});
