
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';
const source=readFileSync(new URL('../web/app.js',import.meta.url),'utf8');
function helper(name,next){
  const start=source.indexOf('function '+name+'(');
  const end=source.indexOf(next,start);
  assert.ok(start>=0&&end>start);
  return runInNewContext(source.slice(start,end)+';'+name);
}
test('stable blocks retained only on append; last two can change',()=>{
  const stable=helper('stableBlockCount','function rememberMarkdown');
  assert.equal(stable(10,true),8);
  assert.equal(stable(1,true),0);
  assert.equal(stable(10,false),0);
});
test('adaptive polling backs off and pauses hidden tabs',()=>{
  const delay=helper('pollDelay','function schedulePoll');
  assert.equal(delay(false,true,0,0),300);
  assert.equal(delay(false,true,4,0),750);
  assert.equal(delay(false,false,0,0),5000);
  assert.ok(delay(false,true,0,3)>delay(false,true,0,1));
  assert.equal(delay(true,true,0,0),20000);
});

test('reading navigation threshold',()=>{
  const near=helper('nearBottom','function smoothInProgress');
  assert.equal(near(1000,700,300),true);
  assert.equal(near(1000,600,300),false);
  assert.equal(near(1000,600,300,110),true);
});

test('precision layout clamps persisted values',()=>{
  const start=source.indexOf('function clampLayout('),end=source.indexOf('function setupPrecision(',start);
  const normalize=runInNewContext(source.slice(start,end)+';normalizeLayout');
  const result=normalize({split:90,width:5,position:-5});
  assert.equal(result.split,60);assert.equal(result.width,55);assert.equal(result.position,0);
  assert.equal(normalize(null).split,42);
});
test('list markers distinguish depth, ordering and continuations',()=>{
  const mark=helper('listMark','function parseList');
  assert.equal(mark('    12. пункт').indent,4);
  assert.equal(mark('    12. пункт').number,12);
  assert.equal(mark('  - подпункт').ordered,false);
  assert.equal(mark('обычный текст'),null);
});

test('composer height is bounded and keeps compact minimum',()=>{
  const height=helper('composerHeight','function resizeComposer');
  assert.equal(height(20,900),36);
  assert.equal(height(100,900),100);
  assert.equal(height(900,900),220);
  assert.equal(height(900,400),128);
});
test('visible row search is logarithmic',()=>{
  const first=helper('firstVisible','function captureScroll');
  let reads=0;
  const rows=Array.from({length:160},(_,i)=>({id:i,getBoundingClientRect(){reads++;return {bottom:(i+1)*20};}}));
  assert.equal(first(rows,1200).id,60);
  assert.ok(reads<=8);
  assert.equal(first([],0),null);
});

test('restore only missing requests, retaining files and unsent text',async()=>{
  const draft={id:'a',text:'original',files:[{id:'file'}],skill:'analysis',agent:'reviewer'};
  const input={value:'next',focus(){}};
  const noop=()=>{};
  const ctx={pending:draft,sending:false,active:false,updating:false,revision:0,
    syncSend:noop,schedulePoll:noop,persistPending:noop,renderAttachments:noop,resizeComposer:noop,
    document:{getElementById:()=>null},notice:noop,el:id=>id==='prompt'?input:{classList:{toggle:noop}},
    api:async()=>({request_status:'done'})};
  const edit=runInNewContext(source.slice(source.indexOf('async function editPending('),
    source.indexOf('async function sendPending('))+';editPending',ctx);
  await edit();
  assert.equal(ctx.pending,draft);
  ctx.api=async()=>({request_status:'missing'});
  await edit();
  assert.equal(ctx.pending,null);
  assert.equal(ctx.attachments[0].id,'file');
  assert.equal(input.value,'original\nnext');
  assert.equal(ctx.sending,false);
});

test('queen chart dates retain their UTC day',()=>{
  const day=helper('qDay','function qDuration');
  assert.match(day('2026-01-01'),/^1\s/);
  assert.match(day('2026-12-31'),/^31\s/);
});
test('queen latency labels switch units without losing sub-second readings',()=>{
  const duration=helper('qDuration','function qTrend');
  assert.equal(duration(0),'0 мс');
  assert.equal(duration(925),'925 мс');
  assert.equal(duration(1000),'1 с');
  assert.equal(duration(2160),'2,16 с');
});

test('gradient paths split at missing days and preserve isolated measurements',()=>{
  const svg=[],dots=[];
  const node=(tag,attrs)=>({tag,attrs,append(){},style:{}});
  const area=runInNewContext(source.slice(source.indexOf('function qCurve('),source.indexOf('function qRadar('))+';qArea',{qSvg:node,qNode:node});
  area({append:n=>svg.push(n)},{append:n=>dots.push(n)},[80,40,null,0,null,100,90],'test','gold');
  const fills=svg.filter(n=>n.attrs?.fill==='url(#test)');
  assert.equal(fills.length,2);
  assert.equal(dots.length,5);
  assert.match(fills[0].attrs.d,/ C/);
  assert.match(fills[1].attrs.d,/ Z$/);
});

test('failed reply restores only text and preserves existing drafts',()=>{
  const input={value:'draft',focus(){}};
  const ctx={el:()=>input,notice:()=>{},resizeComposer:()=>{},messageCache:new Map([[2,{role:'user',content:'original'}]]),
    pending:null,sending:false,uploading:false,active:false,updating:false,attachments:[]};
  const restore=runInNewContext(source.slice(source.indexOf('function restoreFailedText('),
    source.indexOf('function renderMessage('))+';restoreFailedText',ctx);
  restore(2);
  assert.equal(input.value,'draft');
  input.value='';
  restore(2);
  assert.equal(input.value,'original');
});
