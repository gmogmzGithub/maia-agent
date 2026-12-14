import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire, Module } from 'node:module';
import { test, after } from 'node:test';
import ts from 'typescript';
import { JSDOM } from 'jsdom';
const require=createRequire(import.meta.url);
const dom=new JSDOM('<main></main>',{url:'https://example.test'});
globalThis.window=dom.window;globalThis.document=dom.window.document;globalThis.IS_REACT_ACT_ENVIRONMENT=true;
const React=require('react'),{act,useState}=React;
const {createRoot}=await import('react-dom/client');
const compiled=new Module('live-refresh.cjs');compiled.require=require;
compiled._compile(ts.transpileModule(readFileSync('src/shared/hooks/useLiveRefresh.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,'live-refresh.cjs');
const {useLiveRefresh}=compiled.exports;
let hidden=false,sequence=0;
const timers=new Map();
Object.defineProperty(document,'hidden',{get:()=>hidden});
window.setTimeout=(fn,delay)=>{const id=++sequence;timers.set(id,{fn,delay});return id;};
window.clearTimeout=id=>timers.delete(id);
function Probe({read,enabled=true}){const [value,setValue]=useState('initial');const state=useLiveRefresh(async()=>setValue(await read()),enabled);return React.createElement('output',{'data-state':state},value);}
const output=()=>document.querySelector('output');
const deferred=()=>{let resolve;const promise=new Promise(done=>{resolve=done;});return{resolve,promise};};
async function mount(read){hidden=false;timers.clear();const root=createRoot(document.querySelector('main'));const render=enabled=>act(async()=>root.render(React.createElement(Probe,{read,enabled})));await render(true);return{render,close:()=>act(async()=>root.unmount())};}
async function tick(){assert.equal(timers.size,1);const [id,item]=[...timers][0];timers.delete(id);await act(async()=>item.fn());}
async function event(target,name){await act(async()=>target.dispatchEvent(new dom.window.Event(name)));}
after(()=>dom.window.close());
test('another session can accept and publish without remounting the page or F5',async()=>{
  let record='approved';const view=await mount(async()=>record);
  try{assert.equal(output().textContent,'approved');assert.equal([...timers.values()][0].delay,2000);record='accepted';await tick();assert.equal(output().textContent,'accepted');record='published';await tick();assert.equal(output().textContent,'published');assert.equal(output().dataset.state,'live');}finally{await view.close();}
});
test('focus and write events never overlap reads and coalesce into one follow-up',async()=>{
  const pending=deferred();let calls=0;const view=await mount(async()=>{calls++;return pending.promise;});
  try{await event(window,'focus');await event(window,'maia:crm-updated');assert.equal(calls,1);await act(async()=>pending.resolve('accepted'));assert.equal(timers.size,1);assert.equal([...timers.values()][0].delay,0);await tick();assert.equal(calls,2);assert.equal(timers.size,1);}finally{await view.close();}
});
test('network failure retains data, backs off and reconnects immediately when online',async()=>{
  let offline=false;const view=await mount(async()=>{if(offline)throw new Error('offline');return 'saved';});
  try{offline=true;await tick();assert.equal(output().textContent,'saved');assert.equal(output().dataset.state,'retrying');assert.equal([...timers.values()][0].delay,4000);offline=false;await event(window,'online');assert.equal(output().dataset.state,'live');assert.equal([...timers.values()][0].delay,2000);}finally{await view.close();}
});
test('hidden pages stop requests and fetch immediately when visible again',async()=>{
  let calls=0;const view=await mount(async()=>String(++calls));
  try{hidden=true;await event(document,'visibilitychange');assert.equal(calls,1);assert.equal(timers.size,0);assert.equal(output().dataset.state,'paused');hidden=false;await event(document,'visibilitychange');assert.equal(calls,2);}finally{await view.close();}
});
test('editing pauses refresh and resuming adopts the latest data',async()=>{
  let data='approved';const view=await mount(async()=>data);
  try{await view.render(false);data='accepted';assert.equal(output().textContent,'approved');assert.equal(timers.size,0);await event(window,'focus');assert.equal(output().textContent,'approved');await view.render(true);assert.equal(output().textContent,'accepted');}finally{await view.close();}
});
test('unmount cancels timers and ignores later wake-ups',async()=>{
  let calls=0;const view=await mount(async()=>String(++calls));await view.close();await event(window,'focus');assert.equal(calls,1);assert.equal(timers.size,0);
});
