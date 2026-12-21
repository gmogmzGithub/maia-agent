import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire,Module} from 'node:module';
import {test,after} from 'node:test';
import ts from 'typescript';
import {JSDOM} from 'jsdom';
const require=createRequire(import.meta.url),dom=new JSDOM('<main></main>',{url:'https://example.test'});
globalThis.window=dom.window;globalThis.document=dom.window.document;globalThis.IS_REACT_ACT_ENVIRONMENT=true;
const React=require('react'),{act}=React,{createRoot}=await import('react-dom/client');
const requests = [];
let rejection = null;
function load(path, imports = {}) {
  const runtime = new Module(path);
  runtime.require = id => id in imports ? imports[id] : require(id);
  const compilerOptions = { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX };
  runtime._compile(ts.transpileModule(readFileSync(path, 'utf8'), { compilerOptions }).outputText, path);
  return runtime.exports;
}
const Pending = load('src/crm/components/PendingWork.tsx', {
  '@/shared/components/SiteLink': load('src/shared/components/SiteLink.tsx', {
    '@/shared/lib/site-routes': load('src/shared/lib/site-routes.ts', { "../../../website-routes.json": { default: require("../website-routes.json") } }),
  }),
  '@/shared/lib/api': { api: async (path, options) => {
    requests.push({ path, options });
    if (rejection) throw rejection;
  } },
}).default;
after(()=>dom.window.close());
test('pending work shows responsibility, waiting time and direct record action; disappears only when server predicate resolves',async()=>{
 const root=createRoot(document.querySelector('main'));
 const item={id:'capture:publish',title:'Casa con patio',action:'publish',responsible:'Asesor uno',since:new Date(Date.now()-3600000).toISOString(),href:'/crm?capture=one',priority:2,reason:'Exclusividad aceptada'};
 try {await act(async()=>root.render(React.createElement(Pending,{items:[item],available:true})));assert.match(document.body.textContent,/Casa con patio/);assert.match(document.body.textContent,/Asesor uno/);assert.match(document.body.textContent,/Hace 1 h/);assert.equal(document.querySelector('a').getAttribute('href'),'/crm?capture=one');assert.match(document.querySelector('a').textContent,/publicación/);await act(async()=>root.render(React.createElement(Pending,{items:[],available:true})));assert.equal(document.querySelectorAll('article').length,0);assert.match(document.body.textContent,/Sin pendientes/);} finally {await act(async()=>root.unmount());}
});
test('connection failure never claims that no work remains',async()=>{const root=createRoot(document.querySelector('main'));try{await act(async()=>root.render(React.createElement(Pending,{items:[],available:false})));assert.match(document.body.textContent,/Reconectando/);assert.doesNotMatch(document.body.textContent,/Sin pendientes/);}finally{await act(async()=>root.unmount());}});

test('team delivery retries use their authorized notice without opening the conversation; uncertain results offer no resend',async()=>{
 const root=createRoot(document.querySelector('main'));
 const item={id:'notice:7',notification_id:7,can_retry:true,title:'Aviso al equipo',action:'team_notification',responsible:'Asesor de cita',since:null,href:'/crm?appointment=visit-one',priority:0,reason:'Entrega bloqueada'};
 try {
  await act(async()=>root.render(React.createElement(Pending,{items:[item],available:true})));
  assert.equal(document.querySelector('a').getAttribute('href'),'/crm?appointment=visit-one');
  await act(async()=>document.querySelector('button').click());
  assert.deepEqual(requests.at(-1),{path:'/crm/notifications/7/retry',options:{method:'POST'}});
  assert.match(document.querySelector('[role="status"]').textContent,/Reintento programado/);
  rejection=new Error('El aviso ya tiene resultado incierto.');
  await act(async()=>document.querySelector('button').click());
  assert.match(document.querySelector('[role="alert"]').textContent,/resultado incierto/);
  await act(async()=>root.render(React.createElement(Pending,{items:[{...item,can_retry:false}],available:true})));
  assert.equal(document.querySelectorAll('button').length,0);
 }finally {rejection=null;await act(async()=>root.unmount());}
});
