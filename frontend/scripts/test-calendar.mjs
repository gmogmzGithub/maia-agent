import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire, Module } from 'node:module';
import { test, after } from 'node:test';
import ts from 'typescript';
import { JSDOM } from 'jsdom';
const require = createRequire(import.meta.url);
const load = (path, imports = {}) => {
  const compiled = new Module(path);
  compiled.require = name => imports[name] || require(name);
  compiled._compile(ts.transpileModule(readFileSync(path,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText,path);
  return compiled.exports;
};
const calendar = load('src/crm/lib/calendar.ts');
const visit = (id,start,end) => ({id,property_title:'Casa '+id,advisor:'Asesor '+id,start,end,status:'confirmed',operation_status:'',operation_error:''});
const at = time => '2026-12-13T'+time+':00-06:00';
test('Guadalajara dates and Monday weeks ignore the machine timezone',()=>{
  assert.equal(calendar.dayKey('2026-12-14T03:00:00Z'),'2026-12-13');
  assert.equal(calendar.weekStart('2026-12-13'),'2026-12-07');
  assert.equal(calendar.periodDays('2026-12-13','month').length,42);
  assert.equal(calendar.periodDays('2026-12-13','week')[6],'2026-12-13');
});
test('month navigation clamps dates and crosses years',()=>{
  assert.equal(calendar.shiftPeriod('2026-01-31','month',1),'2026-02-28');
  assert.equal(calendar.shiftPeriod('2026-12-31','month',1),'2027-01-31');
});
test('overlapping visits share columns while adjacent visits reuse them',()=>{
  const rows=calendar.daySegments([visit('a',at('09:00'),at('11:00')),visit('b',at('10:00'),at('12:00')),visit('c',at('11:00'),at('13:00'))],'2026-12-13');
  assert.deepEqual(rows.map(r=>[r.column,r.columns]),[[0,2],[1,2],[0,2]]);
});
test('overnight visits split across dates without a phantom midnight visit',()=>{
  const row=visit('a',at('23:00'),'2026-12-14T01:00:00-06:00');
  assert.equal(calendar.daySegments([row],'2026-12-13')[0].end,1440);
  assert.equal(calendar.daySegments([row],'2026-12-14')[0].start,0);
  assert.equal(calendar.daySegments([{...row,end:'2026-12-14T00:00:00-06:00'}],'2026-12-14').length,0);
});
test('attention excludes future and cancelled visits',()=>{
  const row=visit('a',at('09:00'),at('10:00'));
  assert.equal(calendar.needsAttention(row,Date.parse(at('11:00'))),true);
  assert.equal(calendar.needsAttention(row,Date.parse(at('08:00'))),false);
  assert.equal(calendar.needsAttention({...row,status:'cancelled'}),false);
});
const dom=new JSDOM('<main></main>',{url:'https://example.test'});
globalThis.window=dom.window;globalThis.document=dom.window.document;globalThis.localStorage=dom.window.localStorage;globalThis.sessionStorage=dom.window.sessionStorage;globalThis.IS_REACT_ACT_ENVIRONMENT=true;
window.matchMedia=()=>({matches:false});
const React=require('react'),{act}=React;
const {createRoot}=await import('react-dom/client');
const booking=load('src/shared/lib/booking.ts');
const Calendar=load('src/crm/components/VisitCalendar.tsx',{'@/shared/lib/booking':booking,'@/crm/lib/calendar':calendar}).default;
after(()=>dom.window.close());
test('real calendar opens a day from month and selects a visit',async()=>{
  const day=calendar.dayKey(new Date());
  const row=visit('a',day+'T10:00:00-06:00',day+'T11:00:00-06:00'),selected=[];
  localStorage.setItem('maia.calendar.view','month');
  const root=createRoot(document.querySelector('main'));
  try {
    await act(async()=>root.render(React.createElement(Calendar,{visits:[row],attentionOnly:false,onSelect:v=>selected.push(v.id)})));
    const click=async node=>act(async()=>node.dispatchEvent(new dom.window.MouseEvent('click',{bubbles:true})));
    const dayButton=[...document.querySelectorAll('button')].find(node=>node.getAttribute('aria-label')==='Ver '+calendar.calendarLabel(day,{dateStyle:'full'}));
    await click(dayButton);
    assert.equal(localStorage.getItem('maia.calendar.view'),'day');
    assert.equal(document.querySelectorAll('.calendar-event').length,1);
    await click(document.querySelector('.calendar-event'));
    assert.deepEqual(selected,['a']);
  } finally {await act(async()=>root.unmount());}
});
