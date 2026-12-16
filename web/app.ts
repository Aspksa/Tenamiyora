type Message = {id:number;role:string;content:string;status?:string;error?:string;request_id?:string};
type Memory = {id:number;content:string};
type State = {embedding_model:string;update_result:string;configured:boolean;model:string;messages:Message[];memories:Memory[];counts:{messages:number;memories:number}};
const el = <T extends HTMLElement = HTMLElement>(id:string):T => document.getElementById(id) as T;
let token = '';
let current:State;
class ApiError extends Error{status:number;constructor(message:string,status:number){super(message);this.status=status;}}
let sessionTask:Promise<void>|null=null;
async function session(){
  if(!sessionTask)sessionTask=(async()=>{const r=await fetch('/api/session',{cache:'no-store',signal:AbortSignal.timeout(10000)});if(!r.ok)throw new Error('Локальное ядро недоступно');token=(await r.json()).token;})().finally(()=>{sessionTask=null;});
  await sessionTask;
}
async function api<T>(path:string, body?:unknown):Promise<T>{
  const request=()=>fetch('/api/'+path,{method:body===undefined?'GET':'POST',headers:{'X-Session':token,'Content-Type':'application/json'},cache:'no-store',signal:AbortSignal.timeout(path==='update/install'?300000:path==='composer/upload'?60000:(path==='cloud/connect'||path==='cloud/refresh')?120000:15000),...(body===undefined?{}:{body:JSON.stringify(body)})});
  let response=await request();
  if(response.status===403){await session();response=await request();}
  const data=await response.json();
  if(!response.ok)throw new ApiError(data.error||'Ошибка запроса',response.status);
  return data as T;
}
function notice(error:unknown,target='notice'){el(target).textContent=error instanceof Error?error.message:String(error);}
function draw(count:number){
  const g=document.getElementById('nodes')!;
  g.replaceChildren();
  const ns='http://www.w3.org/2000/svg';
  for(let i=0;i<Math.min(count,60);i++){
    const angle=i*2.399963, r=56+Math.sqrt(i)*11;
    const x=180+Math.cos(angle)*r,y=180+Math.sin(angle)*r;
    const line=document.createElementNS(ns,'line');
    for(const [k,v] of Object.entries({x1:180,y1:180,x2:x,y2:y}))line.setAttribute(k,String(v));
    line.setAttribute('class','edge');g.append(line);
    const circle=document.createElementNS(ns,'circle');
    for(const [k,v] of Object.entries({cx:x,cy:y,r:3}))circle.setAttribute(k,String(v));
    circle.setAttribute('class','node');g.append(circle);
  }
}
function inline(parent:HTMLElement,text:string){
  const pattern=/(\x60[^\x60\n]+\x60|\*\*[^*\n]+\*\*|__[^_\n]+__|~~[^~\n]+~~|\*[^*\n]+\*|_([^_\n]+)_|\[[^\]\n]+\]\(https?:\/\/[^)\s]+\))/g;
  let last=0;
  for(const match of text.matchAll(pattern)){
    const pos=match.index!;parent.append(document.createTextNode(text.slice(last,pos)));
    const value=match[0];let node:HTMLElement;
    if(value.startsWith('[')){
      const parts=/^\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)$/.exec(value);
      if(!parts){parent.append(document.createTextNode(value));last=pos+value.length;continue;}
      const a=document.createElement('a');a.textContent=parts[1];a.href=parts[2];a.target='_blank';a.rel='noopener noreferrer';node=a;
    }else{
      const strong=value.startsWith('**')||value.startsWith('__'), strike=value.startsWith('~~');
      const n=strong||strike?2:1;
      node=document.createElement(value.charCodeAt(0)===96?'code':strong?'strong':strike?'s':'em');node.textContent=value.slice(n,-n);
    }
    parent.append(node);last=pos+value.length;
  }
  parent.append(document.createTextNode(text.slice(last)));
}
type ListMark={indent:number;ordered:boolean;number:number;text:string};
function listMark(line:string):ListMark|null{
  const match=/^([ \t]*)(?:([-+*])|(\d{1,9})[.)])[ \t]+(.+)$/.exec(line);
  if(!match)return null;
  return {indent:match[1].replace(/\t/g,'    ').length,ordered:!!match[3],number:Number(match[3]||1),text:match[4]};
}
function parseList(lines:string[],start:number,depth=0):{node:HTMLElement;end:number}{
  const first=listMark(lines[start])!;
  const node=document.createElement(first.ordered?'ol':'ul');
  node.className='precision-list';
  if(first.ordered)(node as HTMLOListElement).start=first.number;
  let i=start,digits=1;
  while(i<lines.length){
    const mark=listMark(lines[i]);
    if(!mark||mark.indent!==first.indent||mark.ordered!==first.ordered)break;
    const li=document.createElement('li'),text=document.createElement('div');text.className='list-text';
    if(mark.ordered){(li as HTMLLIElement).value=mark.number;digits=Math.max(digits,String(mark.number).length);}
    inline(text,mark.text);li.append(text);node.append(li);i++;
    while(i<lines.length){
      const nested=listMark(lines[i]);
      if(nested&&nested.indent>first.indent){
        if(depth>=7){text.append(document.createElement('br'));inline(text,lines[i].trim());i++;continue;}
        const child=parseList(lines,i,depth+1);li.append(child.node);i=child.end;continue;
      }
      if(nested||!lines[i].trim())break;
      const indentation=(/^[ \t]*/.exec(lines[i])?.[0]||'').replace(/\t/g,'    ').length;
      if(indentation<=first.indent)break;
      text.append(document.createElement('br'));inline(text,lines[i].trim());i++;
    }
    // A blank line between same-level items is still one list.
    let next=i;while(next<lines.length&&!lines[next].trim())next++;
    const continuation=listMark(lines[next]||'');
    if(continuation&&continuation.indent===first.indent&&continuation.ordered===first.ordered)i=next;
  }
  if(first.ordered)node.dataset.digits=String(digits);
  return {node,end:i};
}

type MarkdownBlock={start:number;end:number;node:HTMLElement};
function parseMarkdown(parent:HTMLElement,source:string,offset=0):MarkdownBlock[]{
  const blocks:MarkdownBlock[]=[];
  const lines=source.replace(/\r\n/g,'\n').split('\n');
  const fence=String.fromCharCode(96).repeat(3);
  const cells=(line:string)=>line.trim().replace(/^\||\|$/g,'').split('|').map(v=>v.trim());
  for(let i=0;i<lines.length;){
    const start=i, previous=parent.lastElementChild;
    try{
    const line=lines[i];
    if(!line.trim()){i++;continue;}
    if(line.trimStart().startsWith(fence)){
      const block=[];i++;
      while(i<lines.length&&!lines[i].trimStart().startsWith(fence))block.push(lines[i++]);
      if(i<lines.length)i++;
      const pre=document.createElement('pre'),code=document.createElement('code');code.textContent=block.join('\n');pre.append(code);parent.append(pre);continue;
    }
    const heading=/^(#{1,6})\s+(.+)$/.exec(line);
    if(heading){const node=document.createElement('h'+heading[1].length);inline(node,heading[2]);parent.append(node);i++;continue;}
    if(/^\s*(?:---+|\*\*\*+)\s*$/.test(line)){parent.append(document.createElement('hr'));i++;continue;}
    if(line.includes('|')&&i+1<lines.length&&/^\s*\|?\s*:?-{3,}/.test(lines[i+1])&&cells(lines[i+1]).every(x=>/^:?-{3,}:?$/.test(x))){
      const wrap=document.createElement('div');wrap.className='table-scroll';const table=document.createElement('table');
      const head=table.createTHead().insertRow();for(const v of cells(line)){const th=document.createElement('th');inline(th,v);head.append(th);}
      i+=2;const body=table.createTBody();while(i<lines.length&&lines[i].includes('|')&&lines[i].trim()){const row=body.insertRow();for(const v of cells(lines[i++]))inline(row.insertCell(),v);}wrap.append(table);parent.append(wrap);continue;
    }
    if(listMark(line)){const list=parseList(lines,i);parent.append(list.node);i=list.end;continue;}
    if(/^>\s?/.test(line)){const quote=document.createElement('blockquote');while(i<lines.length&&/^>\s?/.test(lines[i])){if(quote.childNodes.length)quote.append(document.createElement('br'));inline(quote,lines[i++].replace(/^>\s?/,''));}parent.append(quote);continue;}
    const p=document.createElement('p');inline(p,line);parent.append(p);i++;
    }finally{
      const node=parent.lastElementChild;
      if(node&&node!==previous)blocks.push({start:offset+start,end:offset+i,node:node as HTMLElement});
    }
  }
  return blocks;
}
type MarkdownState={source:string;blocks:MarkdownBlock[]};
const liveMarkdown=new WeakMap<HTMLElement,MarkdownState>();
const markdownCache=new Map<string,HTMLElement>();
const MARKDOWN_CACHE_LIMIT=40, MARKDOWN_CACHE_CHARS=220000;
let markdownCacheChars=0;
function stableBlockCount(blockCount:number,appendOnly:boolean){
  // The last two blocks may change type (e.g. a table header or incomplete list).
  return appendOnly?Math.max(0,blockCount-2):0;
}
function rememberMarkdown(source:string,parent:HTMLElement){
  if(source.length>60000)return;
  if(markdownCache.has(source)){markdownCache.delete(source);markdownCacheChars-=source.length;}
  markdownCache.set(source,parent.cloneNode(true) as HTMLElement);markdownCacheChars+=source.length;
  while(markdownCache.size>MARKDOWN_CACHE_LIMIT||markdownCacheChars>MARKDOWN_CACHE_CHARS){
    const first=markdownCache.keys().next().value as string|undefined;if(first===undefined)break;
    markdownCache.delete(first);markdownCacheChars-=first.length;
  }
}
function markdown(parent:HTMLElement,raw:string,complete:boolean){
  const source=raw.replace(/\r\n/g,'\n');
  const previous=liveMarkdown.get(parent);
  if(previous?.source===source){
    if(complete){rememberMarkdown(source,parent);liveMarkdown.delete(parent);}
    return;
  }
  if(complete&&!previous){
    const cached=markdownCache.get(source);
    if(cached){
      markdownCache.delete(source);markdownCache.set(source,cached);
      parent.replaceChildren(...Array.from(cached.childNodes,n=>n.cloneNode(true)));return;
    }
  }
  const keep=stableBlockCount(previous?.blocks.length||0,!!previous&&source.startsWith(previous.source));
  const offset=keep?previous!.blocks[keep-1].end:0;
  const suffix=source.split('\n').slice(offset).join('\n');
  const temp=document.createElement('div');
  const parsed=parseMarkdown(temp,suffix,offset);
  const old=previous?.blocks.slice(keep)||[];
  const result=previous?.blocks.slice(0,keep)||[];
  // Keep identical DOM blocks, including the stable prefix; mutate the changing tail only.
  for(let i=0;i<parsed.length;i++){
    const block=parsed[i],existing=old[i]?.node;
    if(existing&&existing.isEqualNode(block.node)){
      block.node=existing;
    }else if(existing){
      existing.replaceWith(block.node);
    }else{
      parent.append(block.node);
    }
    result.push(block);
  }
  for(const block of old.slice(parsed.length))block.node.remove();
  // No previous state means the row may contain a plain-text placeholder.
  if(!previous){
    parent.replaceChildren(...result.map(b=>b.node));
  }
  if(complete){rememberMarkdown(source,parent);liveMarkdown.delete(parent);}
  else liveMarkdown.set(parent,{source,blocks:result});
}
const messageCache=new Map<number,Message>();
const messageNodes=new Map<number,HTMLElement>();
let oldest=0, loadingOlder=false, moreHistory=true, sending=false, stateBusy=false;
type Attachment={id:string;name:string;kind:string;size:number;truncated?:boolean};
let pending:{id:string;text:string;attachments?:string[];skill?:string;agent?:string}|null=null;
try{const raw=sessionStorage.getItem('tenamiyora-pending');if(raw){const item=JSON.parse(raw);if(typeof item.id==='string'&&typeof item.text==='string')pending=item;}}catch{}
function persistPending(){try{if(pending)sessionStorage.setItem('tenamiyora-pending',JSON.stringify(pending));else sessionStorage.removeItem('tenamiyora-pending');}catch{}}
let revision=-1,active=false,historyMode=false,needRetry=false,generating=false,stopping=false,uploading=false;
let attachments:Attachment[]=[];
const MAX_VISIBLE=160;
type Delta={revision:number;active:boolean;generating?:boolean;request_status:string;changed:boolean;reset?:boolean;messages?:Message[];configured?:boolean;counts?:{messages:number;memories:number}};
let updating=false,lastDraw=-1;
let pollTimer:ReturnType<typeof setTimeout>|undefined,polling=false,pollAgain=false,quietPolls=0,failedPolls=0;
const messages=el('messages');
type ScrollAnchor={node:Element|null;row:Element|null;blockIndex:number;offset:number;rowOffset:number;top:number;follow:boolean};
function firstVisible(children:HTMLCollection,top:number):Element|null{
  // Message rows and top-level Markdown blocks are vertically ordered.
  let lo=0,hi=children.length;
  while(lo<hi){const mid=(lo+hi)>>>1;if(children[mid].getBoundingClientRect().bottom>top+1)hi=mid;else lo=mid+1;}
  return children[lo]||null;
}
function captureScroll(followBottom=true):ScrollAnchor{
  const top=messages.scrollTop, rect=messages.getBoundingClientRect();
  const follow=followBottom&&!historyMode&&!smoothInProgress()&&nearBottom(messages.scrollHeight,top,messages.clientHeight);
  const row=firstVisible(messages.children,rect.top);
  const body=row?.firstElementChild;
  const node=body?firstVisible(body.children,rect.top)||row:row;
  return {node,row,blockIndex:body&&node?Array.from(body.children).indexOf(node):-1,offset:node?node.getBoundingClientRect().top-rect.top:0,rowOffset:row?row.getBoundingClientRect().top-rect.top:0,top,follow};
}
function restoreScroll(anchor:ScrollAnchor){
  if(smoothInProgress()){updateJump();return;}
  if(anchor.follow){messages.scrollTop=messages.scrollHeight;updateJump();return;}
  const rect=messages.getBoundingClientRect();
  if(anchor.node&&messages.contains(anchor.node))messages.scrollTop+=anchor.node.getBoundingClientRect().top-rect.top-anchor.offset;
  else if(anchor.row&&messages.contains(anchor.row)){
    const replacement=anchor.blockIndex>=0?anchor.row.firstElementChild?.children[anchor.blockIndex]:null;
    messages.scrollTop+=replacement?replacement.getBoundingClientRect().top-rect.top-anchor.offset:anchor.row.getBoundingClientRect().top-rect.top-anchor.rowOffset;
  }
  else messages.scrollTop=anchor.top;
  updateJump();
}
function pollDelay(hidden:boolean,fast:boolean,quiet:number,failed:number){
  if(hidden)return 20000;
  if(failed)return Math.min(12000,800*2**Math.min(failed,4));
  if(fast)return quiet>=4?750:300;
  return 5000;
}
function schedulePoll(delay:number){
  clearTimeout(pollTimer);
  if(polling){pollAgain=true;return;}
  pollTimer=setTimeout(()=>void poll(),delay);
}
async function poll(){
  if(polling){pollAgain=true;return;}
  if(document.hidden)return;
  polling=true;
  try{
    const changed=await refresh();
    quietPolls=changed?0:quietPolls+1;failedPolls=0;
  }catch{failedPolls++;}
  finally{
    polling=false;
    const fast=sending||!!pending||active;
    const delay=pollAgain?0:pollDelay(document.hidden,fast,quietPolls,failedPolls);
    pollAgain=false;
    if(!document.hidden)schedulePoll(delay);
  }
}
function renderMessage(m:Message){
  const old=messageCache.get(m.id);
  if(old&&old.content===m.content&&old.status===m.status&&old.error===m.error)return;
  messageCache.set(m.id,m);
  let row=messageNodes.get(m.id);
  if(!row){
    row=document.createElement('div');row.className='msg '+(m.role==='user'?'user':'assistant');
    row.setAttribute('aria-label',m.role==='user'?'Вы':'Tenamiyora');
    row.append(document.createElement('div'),document.createElement('small'));
    messageNodes.set(m.id,row);
    const next=[...messages.children].find(child=>Number((child as HTMLElement).dataset.id)>m.id);
    row.dataset.id=String(m.id);messages.insertBefore(row,next||null);
  }
  const body=row.firstElementChild!;
  if(m.role==='assistant'&&m.content.trim()&&!old?.content.trim()&&(m.status==='running'||old?.status==='running'))body.classList.add('text-emerge');
  if(!old||old.content!==m.content||old.status!==m.status){if(m.role==='assistant'){markdown(body as HTMLElement,m.content,m.status!=='running');}else body.textContent=m.content;}
  const error=row.lastElementChild!;
  error.textContent=m.error||'';
  row.classList.toggle('generating',m.status==='running');
}
function syncSend(){
  const send=el<HTMLButtonElement>('send');
  send.classList.toggle('is-stop',generating);
  send.title=generating?'Остановить генерацию':'Отправить сообщение в Cloud.ru';send.setAttribute('aria-label',generating?'Остановить':'Отправить');
  send.disabled=generating?stopping:updating||sending||!!pending||active||uploading;
  el('attach-toggle').toggleAttribute('disabled',uploading||sending||!!pending);
  el('retry-chat').hidden=!pending||!needRetry||sending||active||updating;
}
function clearHistory(){
  messageNodes.forEach(node=>node.remove());messageNodes.clear();messageCache.clear();oldest=0;moreHistory=true;
}
function trimHistory(keepOld:boolean){
  const ids=[...messageCache.keys()].sort((a,b)=>a-b);
  const drop=Math.max(0,ids.length-MAX_VISIBLE);
  for(const id of (keepOld?ids.slice(ids.length-drop):ids.slice(0,drop))){messageNodes.get(id)?.remove();messageNodes.delete(id);messageCache.delete(id);}
  const remaining=[...messageCache.keys()];oldest=remaining.length?Math.min(...remaining):0;
  if(drop&&!keepOld)moreHistory=true;
  el('older').hidden=!moreHistory||!oldest;
  el('latest').hidden=!historyMode;updateJump();
}
function showPending(){
  if(!pending||document.getElementById('optimistic'))return;
  const row=document.createElement('div');row.className='msg user';row.id='optimistic';row.classList.add('arriving');row.textContent=pending.text;messages.append(row);
}
async function refresh(force=false){
  if(stateBusy)return false;
  stateBusy=true;
  try{
    const delta=await api<Delta>('chat/sync',{since:force?-1:revision,request_id:pending?.id||''});
    active=delta.active;generating=!!delta.generating;if(!generating)stopping=false;
    const anchor=delta.changed||pending?captureScroll():null;
    if(delta.changed){
      el('open-cloud').classList.toggle('configured',!!delta.configured);
      const count=(delta.counts?.messages||0)+(delta.counts?.memories||0);
      if(count!==lastDraw){draw(count);lastDraw=count;}
      if(delta.reset&&!historyMode){clearHistory();moreHistory=(delta.messages?.length||0)>=40;}
      if(!historyMode)for(const m of delta.messages||[])renderMessage(m);
      revision=delta.revision;
      if(!historyMode)trimHistory(false);
    }
    if(pending&&delta.request_status&&delta.request_status!=='missing'){
      pending=null;needRetry=false;persistPending();document.getElementById('optimistic')?.remove();notice('');
    }else if(pending&&delta.request_status==='missing'&&!sending){needRetry=true;showPending();}
    syncSend();
    if(anchor)restoreScroll(anchor);else updateJump();
    return delta.changed;
  }finally{stateBusy=false;}
}
async function loadOlder(){
  if(loadingOlder||!moreHistory||!oldest)return;
  loadingOlder=true;historyMode=true;
  try{
    const page=await api<{messages:Message[]}>('history',{before:oldest});
    const anchor=captureScroll(false);
    for(const m of page.messages)renderMessage(m);
    moreHistory=page.messages.length>=40;
    trimHistory(true);restoreScroll(anchor);
  }catch(error){notice(error);}finally{loadingOlder=false;}
}
let jumping=false,scrollFrame=0,saveTimer:ReturnType<typeof setTimeout>|undefined;
let smoothUntil=0;
function nearBottom(height:number,top:number,viewport:number,threshold=80){return height-top-viewport<threshold;}
function smoothInProgress(){return performance.now()<smoothUntil;}
function updateJump(){
  el('jump-down').hidden=!historyMode&&nearBottom(messages.scrollHeight,messages.scrollTop,messages.clientHeight,110);
}
function scrollToEnd(smooth=false){
  const animate=smooth&&!matchMedia('(prefers-reduced-motion: reduce)').matches;
  smoothUntil=animate?performance.now()+1200:0;
  messages.scrollTo({top:messages.scrollHeight,behavior:animate?'smooth':'auto'});
  updateJump();
}
async function latest(smooth=false){
  if(jumping)return;
  jumping=true;
  try{
    // Do not lose a click when the background sync happens to be in progress.
    for(let i=0;i<60&&(stateBusy||loadingOlder);i++)await new Promise(r=>setTimeout(r,25));
    if(stateBusy||loadingOlder){notice('Обновляется история. Повторите переход.');return;}
    if(historyMode){
      historyMode=false;revision=-1;
      try{await refresh(true);}catch(e){historyMode=true;throw e;}
      // Reset history may remove the current anchor: snap to the fresh page.
      scrollToEnd(false);
    }else scrollToEnd(smooth);
  }catch(e){notice(e);}
  finally{jumping=false;updateJump();}
}
type ReadingPosition={id:number;offset:number};
function saveReading(){
  if(smoothInProgress())return;
  if(jumping||historyMode||nearBottom(messages.scrollHeight,messages.scrollTop,messages.clientHeight)){
    if(!historyMode&&!jumping)try{sessionStorage.removeItem('tenamiyora-reading');}catch{}
    return;
  }
  const a=captureScroll(false),id=Number((a.row as HTMLElement|null)?.dataset.id);
  if(id>0)try{sessionStorage.setItem('tenamiyora-reading',JSON.stringify({id,offset:a.rowOffset}));}catch{}
}
function restoreReading(){
  try{
    const p=JSON.parse(sessionStorage.getItem('tenamiyora-reading')||'null') as ReadingPosition|null;
    const row=p&&messageNodes.get(p.id);
    if(row&&Number.isFinite(p?.offset)){messages.scrollTop+=row.getBoundingClientRect().top-messages.getBoundingClientRect().top-p!.offset;updateJump();return;}
  }catch{}
  scrollToEnd();
}

type ChatLayout={split:number;width:number;position:number};
const DEFAULT_LAYOUT:ChatLayout={split:42,width:100,position:100};
function clampLayout(value:unknown,fallback:number,min:number,max:number){
  return typeof value==='number'&&Number.isFinite(value)?Math.min(max,Math.max(min,value)):fallback;
}
function normalizeLayout(raw:Partial<ChatLayout>|null):ChatLayout{
  return {split:clampLayout(raw?.split,42,25,60),width:clampLayout(raw?.width,100,55,100),position:clampLayout(raw?.position,100,0,100)};
}
function setupPrecision(){
  const chat=document.querySelector<HTMLElement>('.chat')!,main=document.querySelector<HTMLElement>('main')!;
  const width=el<HTMLInputElement>('chat-width'),position=el<HTMLInputElement>('chat-position');
  const divider=el('chat-divider'),panel=el('layout-panel'),toggle=el('layout-toggle'),grip=el('chat-move');
  let layout=DEFAULT_LAYOUT;
  try{layout=normalizeLayout(JSON.parse(localStorage.getItem('tenamiyora-layout')||'null'));}catch{}
  function apply(save=true){
    main.style.setProperty('--chat-split',layout.split+'%');
    chat.style.setProperty('--lane-percent',layout.width+'%');
    chat.style.setProperty('--lane-position',String(layout.position/100));
    width.value=String(layout.width);position.value=String(layout.position);
    divider.setAttribute('aria-valuenow',String(Math.round(layout.split)));
    grip.setAttribute('aria-valuenow',String(Math.round(layout.position)));
    if(save)try{localStorage.setItem('tenamiyora-layout',JSON.stringify(layout));}catch{}
  }
  function change(patch:Partial<ChatLayout>){
    const anchor=captureScroll();layout=normalizeLayout({...layout,...patch});apply();restoreScroll(anchor);
  }
  apply(false);
  let lastGutter=-1;
  const measure=()=>{const gutter=Math.max(0,messages.offsetWidth-messages.clientWidth);if(gutter!==lastGutter){lastGutter=gutter;chat.style.setProperty('--chat-gutter',gutter+'px');}};
  const observer=new ResizeObserver(measure);observer.observe(messages);measure();
  width.oninput=()=>change({width:Number(width.value)});
  position.oninput=()=>change({position:Number(position.value)});
  el('layout-reset').onclick=()=>change(DEFAULT_LAYOUT);
  function closePanel(){panel.hidden=true;toggle.setAttribute('aria-expanded','false');}
  toggle.onclick=()=>{panel.hidden=!panel.hidden;toggle.setAttribute('aria-expanded',String(!panel.hidden));};
  document.addEventListener('pointerdown',e=>{if(!(e.target as Element).closest('.layout-tools'))closePanel();});
  document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!panel.hidden){closePanel();toggle.focus();e.stopPropagation();}},true);
  function bindDrag(handle:HTMLElement,kind:'split'|'position'){
    let drag:{x:number;value:number;span:number;anchor:ScrollAnchor}|null=null,frame=0,lastX=0;
    function flush(){
      frame=0;if(!drag)return;
      const value=drag.value+(lastX-drag.x)/Math.max(1,drag.span)*100;
      layout=normalizeLayout({...layout,[kind]:value});apply(false);restoreScroll(drag.anchor);
    }
    handle.addEventListener('pointerdown',e=>{
      if(e.button!==0)return;
      const span=kind==='split'?main.clientWidth:Math.max(0,chat.clientWidth-el('messages').offsetWidth-parseFloat(getComputedStyle(chat).paddingLeft)-parseFloat(getComputedStyle(chat).paddingRight));
      if(kind==='position'&&span<2){panel.hidden=false;toggle.setAttribute('aria-expanded','true');width.focus();return;}
      e.preventDefault();handle.setPointerCapture(e.pointerId);
      drag={x:e.clientX,value:layout[kind],span,anchor:captureScroll()};lastX=e.clientX;
      document.body.classList.add('layout-dragging');
    });
    handle.addEventListener('pointermove',e=>{if(!drag)return;lastX=e.clientX;if(!frame)frame=requestAnimationFrame(flush);});
    function end(){
      if(!drag)return;if(frame)cancelAnimationFrame(frame);flush();drag=null;
      document.body.classList.remove('layout-dragging');apply();
      resizeComposer();measure();
    }
    handle.addEventListener('pointerup',end);handle.addEventListener('pointercancel',end);handle.addEventListener('lostpointercapture',end);
    handle.addEventListener('keydown',e=>{
      if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;e.preventDefault();
      const bounds=kind==='split'?[25,60]:[0,100];
      change({[kind]:e.key==='Home'?bounds[0]:e.key==='End'?bounds[1]:layout[kind]+(e.key==='ArrowRight'?2:-2)});
    });
    handle.addEventListener('dblclick',()=>change({[kind]:DEFAULT_LAYOUT[kind]}));
  }
  bindDrag(divider,'split');bindDrag(grip,'position');
}

function setupReading(){
  const focus=el<HTMLButtonElement>('focus-chat');
  const apply=(enabled:boolean,preserve=true)=>{
    const anchor=captureScroll();document.body.classList.toggle('chat-focus',enabled);
    focus.setAttribute('aria-pressed',String(enabled));focus.title=enabled?'Выйти из режима погружения':'Режим погружения';focus.setAttribute('aria-label',focus.title);
    try{localStorage.setItem('tenamiyora-focus',enabled?'1':'0');}catch{}
    if(preserve)requestAnimationFrame(()=>restoreScroll(anchor));
  };
  focus.onclick=()=>apply(!document.body.classList.contains('chat-focus'));
  document.addEventListener('keydown',e=>{if(e.key==='Escape'&&document.body.classList.contains('chat-focus')&&!document.querySelector('dialog[open]')&&!document.querySelector('.composer-pop:not([hidden])'))apply(false);});
  try{if(localStorage.getItem('tenamiyora-focus')==='1')apply(true,false);}catch{}
  el('jump-down').onclick=()=>void latest(true);
  messages.addEventListener('scroll',()=>{
    if(!scrollFrame)scrollFrame=requestAnimationFrame(()=>{scrollFrame=0;updateJump();if(!jumping&&!smoothInProgress()&&messages.scrollTop<40&&messages.scrollHeight>messages.clientHeight&&moreHistory)void loadOlder();});
    clearTimeout(saveTimer);saveTimer=setTimeout(saveReading,180);
  },{passive:true});
  messages.addEventListener('scrollend',()=>{if(smoothUntil){smoothUntil=0;updateJump();saveReading();}});
  for(const name of ['wheel','touchstart','pointerdown'])messages.addEventListener(name,()=>{smoothUntil=0;},{passive:true});
  window.addEventListener('pagehide',saveReading);
  restoreReading();
}
async function sendPending(){
  if(!pending||sending||active||updating)return;
  sending=true;needRetry=false;quietPolls=0;schedulePoll(0);syncSend();notice('');
  const attempt=pending;
  try{
    await api('chat/start',{request_id:attempt.id,content:attempt.text,allow_cloud:true,attachments:attempt.attachments||[],skill:attempt.skill||'',agent:attempt.agent||''});
    await refresh();
  }catch(error){
    // Even a rejection can race an earlier ambiguous attempt. Keep the same ID.
    notice(error instanceof ApiError?error.message:'Связь прервана. Проверяем состояние отправки; повтор возможен только с тем же ID.');
    try{await refresh();}catch{}
  }finally{sending=false;syncSend();}
}
async function submitChat(){
  if(generating){await stopAnswer();return;}
  if(sending||pending||active||updating||uploading)return;
  const input=el<HTMLTextAreaElement>('prompt'),text=input.value.trim()|| (attachments.length?'Проанализируй доступное содержимое вложений.':'');
  if(!text)return;
  if(historyMode)await latest();
  if(historyMode||pending||sending||active)return;
  pending={id:crypto.randomUUID().replaceAll('-',''),text,attachments:attachments.map(a=>a.id),skill:el<HTMLSelectElement>('skill-select').value,agent:el<HTMLSelectElement>('agent-select').value};persistPending();showPending();
  attachments=[];renderAttachments();input.value='';resizeComposer();input.focus({preventScroll:true});messages.scrollTop=messages.scrollHeight;
  await sendPending();
}


async function stopAnswer(){
  if(stopping||!generating)return;
  stopping=true;syncSend();
  try{await api('chat/stop',{});schedulePoll(0);}
  catch(e){notice(e);stopping=false;syncSend();}
}
const accepts:Record<string,string>={document:'.txt,.md,.csv,.json,.xml,.log,.py,.ts,.js,.css,.html,.yaml,.yml,.docx,.pdf,.xlsx,.pptx,.doc',image:'.png,.jpg,.jpeg,.webp',audio:'.mp3,.wav,.ogg,.m4a,.flac,.aac,.webm',video:'.mp4,.mov,.mkv,.avi,.m4v'};
let composerFrame=0;
function composerHeight(content:number,viewport:number,minimum=36,maximum=220){
  return Math.max(minimum,Math.min(content,maximum,Math.floor(viewport*.32)));
}
function resizeComposer(){
  if(composerFrame){cancelAnimationFrame(composerFrame);composerFrame=0;}
  const input=el<HTMLTextAreaElement>('prompt'),anchor=captureScroll(),previous=input.offsetHeight,scroll=input.scrollTop;
  const css=getComputedStyle(input),minimum=parseFloat(css.minHeight)||36;
  const viewport=window.visualViewport?.height||document.documentElement.clientHeight||window.innerHeight;
  input.style.height='0px';
  const content=input.scrollHeight, target=composerHeight(content,viewport,minimum);
  input.style.height=target+'px';
  input.scrollTop=scroll;
  if(previous!==input.offsetHeight)restoreScroll(anchor);
  else updateJump();
}
function scheduleComposerResize(){
  if(!composerFrame)composerFrame=requestAnimationFrame(()=>{composerFrame=0;resizeComposer();});
}
function renderAttachments(){
  const list=el('attachment-list'),anchor=captureScroll();list.replaceChildren();list.hidden=!attachments.length;
  for(const a of attachments){
    const chip=document.createElement('div');chip.className='attachment-chip';
    const name=document.createElement('span');name.textContent=a.name;name.title=a.name;
    const desc=document.createElement('small');desc.textContent=a.kind==='document'?(a.truncated?'Текст сокращён':'Текст извлечён'):a.kind==='image'?'Vision':'Локально · без анализа';
    const remove=document.createElement('button');remove.type='button';remove.textContent='×';remove.title='Удалить вложение';remove.setAttribute('aria-label','Удалить '+a.name);
    remove.onclick=async()=>{try{await api('composer/discard',{id:a.id});attachments=attachments.filter(x=>x.id!==a.id);renderAttachments();}catch(e){notice(e);}};
    chip.append(name,desc,remove);list.append(chip);
  }
  restoreScroll(anchor);
}
function fileBase64(file:File):Promise<string>{
  return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',',2)[1]||'');reader.onerror=()=>reject(new Error('Не удалось прочитать файл'));reader.readAsDataURL(file);});
}
async function addFiles(files:File[]){
  if(uploading||sending||pending)return;
  uploading=true;syncSend();
  try{
    for(const file of files){
      if(attachments.length>=4)throw new Error('Можно прикрепить до четырёх файлов');
      if(file.size>8*1024*1024||attachments.reduce((n,a)=>n+a.size,0)+file.size>16*1024*1024)throw new Error('Лимит: 8 МБ на файл, 16 МБ всего');
      const a=await api<Attachment>('composer/upload',{name:file.name,data:await fileBase64(file)});
      attachments.push(a);renderAttachments();
      if(a.kind==='audio'||a.kind==='video'||a.kind==='file')notice('Файл сохранён локально. Его содержимое пока не анализируется моделью.');
    }
  }catch(e){notice(e);}
  finally{uploading=false;syncSend();el<HTMLInputElement>('attach-input').value='';}
}
type QueenSnapshot={mood:string;intensity:number;turns:number;facts:Record<string,number>;open_tasks:unknown[]};
let queenLoading=false;
async function loadQueen(){
  if(queenLoading)return;
  queenLoading=true;
  const refresh=el<HTMLButtonElement>('queen-refresh');refresh.disabled=true;
  el('queen-status').textContent='Загрузка состояния…';
  el('queen-details').hidden=true;
  try{
    const result=await api<{name:string;version:string;queen:QueenSnapshot}>('personality/status',{});
    const q=result.queen;
    const moods:Record<string,string>={calm:'Спокойная',proud:'Гордая',joy:'Радостная',curious:'Любознательная',serious:'Сосредоточенная',playful:'Игривая',concern:'Внимательная'};
    el('queen-name').textContent=result.name;
    el('queen-mood').textContent=moods[q.mood]||'Не определено';
    el<HTMLProgressElement>('queen-intensity').value=Math.max(0,Math.min(100,q.intensity));
    el('queen-turns').textContent=String(q.turns);
    el('queen-memories').textContent=String(q.facts.active||0);
    el('queen-tasks').textContent=String(q.open_tasks.length);
    el('queen-details').hidden=false;
    el('queen-status').textContent='Личность '+result.version;
  }catch{el('queen-status').textContent='Не удалось загрузить состояние. Повторите попытку.';}
  finally{queenLoading=false;refresh.disabled=false;}
}
function setupComposer(){
  const prompt=el<HTMLTextAreaElement>('prompt');
  prompt.addEventListener('input',scheduleComposerResize);
  window.addEventListener('resize',scheduleComposerResize,{passive:true});
  window.visualViewport?.addEventListener('resize',scheduleComposerResize,{passive:true});
  let previousWidth=0;
  const editorObserver=new ResizeObserver(()=>{const w=prompt.clientWidth;if(w!==previousWidth){previousWidth=w;scheduleComposerResize();}});
  editorObserver.observe(prompt);resizeComposer();
  const updateMotion=()=>document.body.classList.toggle('page-idle',document.hidden);
  document.addEventListener('visibilitychange',updateMotion);updateMotion();
  const names=['attach','skill','agent','queen'];
  function closeMenus(except=''){for(const name of names){const open=name===except;el(name+'-menu').hidden=!open;el(name+'-toggle').setAttribute('aria-expanded',String(open));}}
  for(const name of names)el(name+'-toggle').onclick=()=>{const open=el(name+'-menu').hidden;closeMenus(open?name:'');if(open&&name==='queen')void loadQueen();};
  el('queen-refresh').onclick=()=>void loadQueen();
  document.addEventListener('click',event=>{if(!(event.target as Element).closest('.composer-menu-wrap'))closeMenus();});
  document.addEventListener('keydown',event=>{if(event.key==='Escape')closeMenus();});
  const file=el<HTMLInputElement>('attach-input');
  for(const button of el('attach-menu').querySelectorAll<HTMLButtonElement>('button[data-kind]'))button.onclick=()=>{file.accept=accepts[button.dataset.kind||'document'];closeMenus();file.click();};
  file.onchange=()=>void addFiles(Array.from(file.files||[]));
  for(const name of ['skill','agent'])el<HTMLSelectElement>(name+'-select').onchange=()=>{const selected=el<HTMLSelectElement>(name+'-select').value;el(name+'-toggle').classList.toggle('selected',!!selected);closeMenus();prompt.focus({preventScroll:true});};
  // Native browser speech recognition is optional; browser provider may process audio remotely.
  const w=window as unknown as {SpeechRecognition?:new()=>any;webkitSpeechRecognition?:new()=>any};
  const Speech=w.SpeechRecognition||w.webkitSpeechRecognition;
  let recognition:any=null,listening=false;
  el('voice').onclick=()=>{
    if(!Speech){notice('Голосовой ввод не поддерживается браузером. Используйте Win + H в Windows.');return;}
    if(listening){recognition?.stop();return;}
    if(!window.confirm('Распознавание речи выполняется браузером и может передавать аудио его поставщику. Продолжить?'))return;
    recognition=new Speech();recognition.lang='ru-RU';recognition.interimResults=false;recognition.continuous=false;
    recognition.onstart=()=>{listening=true;el('voice').classList.add('selected');};
    recognition.onresult=(event:any)=>{const text=Array.from(event.results as ArrayLike<any>).map((r:any)=>r[0].transcript).join(' ');prompt.value=(prompt.value+' '+text).trim().slice(0,16000);resizeComposer();};
    recognition.onerror=()=>notice('Не удалось распознать речь. Проверьте разрешение микрофона.');
    recognition.onend=()=>{listening=false;el('voice').classList.remove('selected');prompt.focus({preventScroll:true});};
    try{recognition.start();}catch(e){notice(e);}
  };
}

const dialog=el<HTMLDialogElement>('dialog'), key=el<HTMLInputElement>('key'), model=el<HTMLSelectElement>('model');
let cloudBusy=false;
let keyTimer:ReturnType<typeof setTimeout>|undefined;
let loadedModels:string[]=[];
let savedModel='';
const embedding=el<HTMLSelectElement>('embedding-model');
let savedEmbedding='';

type ModelCard={id:string;role:string;role_source:string;features:string[];context:number|null;developer:string;provider:string;docs_date:string;free_preview:boolean;free_snapshot_current:boolean;free_rank?:number|null};
type FreeStatus={enabled:boolean;analysis:boolean;checked:number;ok:boolean;error:string;ids:string[]};
let freeState:FreeStatus={enabled:false,analysis:false,checked:0,ok:false,error:'',ids:[]};let recommended='';
function renderFree(){
  el<HTMLInputElement>('free-first').checked=freeState.enabled;
  el<HTMLInputElement>('free-analysis').checked=freeState.analysis;
  el<HTMLInputElement>('free-analysis').disabled=!freeState.enabled||cloudBusy;
  el<HTMLInputElement>('free-first').disabled=cloudBusy;
  el('free-status').textContent=(freeState.ok?'Проверка тарифа: '+new Date(freeState.checked*1000).toLocaleTimeString('ru-RU')+' · '+freeState.ids.length+' Preview':freeState.error||'Бесплатность не подтверждена')+(recommended?' · Рекомендуется '+recommended:'');
  if(freeState.enabled){model.disabled=true;embedding.disabled=true;}
}
let cards:ModelCard[]=[],favoritesSet=new Set<string>(),catalogFilter='all',favoriteBusy=false,chatIds:string[]=[],embeddingIds:string[]=[];
const roles:Record<string,string>={llm:'Диалог',embedding:'Embeddings',rerank:'Rerank',ocr:'OCR',stt:'Распознавание речи',tts:'Синтез речи',guard:'Защита',image:'Изображения',video:'Видео',unknown:'Тип не определён'};
const features:Record<string,string>={reasoning:'Рассуждения',tools:'Function Calling',json:'JSON',vision:'Зрение',audio:'Аудио',video:'Видео',web:'Веб-поиск',image:'Генерация изображений'};
function node(tag:string,text:string,cls=''){const e=document.createElement(tag);e.textContent=text;if(cls)e.className=cls;return e;}
function renderCatalog(){
  const target=el('catalog-cards');target.replaceChildren();
  const search=el<HTMLInputElement>('catalog-search').value.trim().toLowerCase();
  const role=el<HTMLSelectElement>('catalog-role').value;
  const filtered=cards.filter(c=>(role==='all'||role===c.role)&&(!search||[c.id,c.developer,roles[c.role],...c.features.map(x=>features[x]||x)].join(' ').toLowerCase().includes(search))&&(catalogFilter!=='fav'||favoritesSet.has(c.id))&&(catalogFilter!=='free'||c.free_snapshot_current));
  filtered.sort((a,b)=>catalogFilter==='free'?((a.free_rank||999)-(b.free_rank||999)||a.id.localeCompare(b.id)):Number(favoritesSet.has(b.id))-Number(favoritesSet.has(a.id))||a.id.localeCompare(b.id));
  el('catalog-count').textContent=filtered.length+' / '+cards.length+' моделей';
  if(!filtered.length)target.append(node('p',catalogFilter==='free'?'Нет подтверждённых бесплатных моделей в доступном каталоге. Проверьте актуальные тарифы Cloud.ru.':'Модели не найдены','cloud-hint'));
  for(const card of filtered){
    const row=node('article','','model-card');
    const head=node('div','','model-card-head');
    const title=node('strong',card.id);
    const star=node('button',favoritesSet.has(card.id)?'★':'☆','model-star') as HTMLButtonElement;
    star.type='button';star.title=favoritesSet.has(card.id)?'Убрать из избранного':'В избранное';star.setAttribute('aria-label',star.title+' '+card.id);star.setAttribute('aria-pressed',String(favoritesSet.has(card.id)));star.disabled=favoriteBusy;
    star.onclick=async()=>{if(favoriteBusy)return;favoriteBusy=true;renderCatalog();try{const result=await api<{favorites:string[]}>('cloud/favorite',{model:card.id,enabled:!favoritesSet.has(card.id)});favoritesSet=new Set(result.favorites);}catch(e){notice(e,'settings-notice');}finally{favoriteBusy=false;renderCatalog();}};
    head.append(title,star);row.append(head);
    row.append(node('div',[roles[card.role]||card.role,card.developer,card.provider].filter(Boolean).join(' · '),'model-meta'));
    if(card.context)row.append(node('div','Контекст: '+card.context.toLocaleString('ru-RU')+' токенов','model-meta'));
    const tags=node('div','','model-tags');
    for(const feature of card.features)tags.append(node('span',features[feature]||feature));
    if(card.free_snapshot_current)tags.append(node('span','Бесплатно · Preview'+(card.free_rank?' · №'+card.free_rank:''),'free-tag'));
    else if(card.free_preview)tags.append(node('span','Preview: ранее бесплатно ('+card.docs_date+'), тариф уточнить'));
    if(tags.childNodes.length)row.append(tags);
    row.append(node('div',card.role_source==='api'?'Тип: метаданные API':card.role_source==='docs'?'Тип: документация '+card.docs_date:card.role_source==='name'?'Тип предположительный, по названию':'Назначение не подтверждено','model-meta'));
    const isChat=chatIds.includes(card.id),isEmb=embeddingIds.includes(card.id);
    if(isChat||isEmb){
      const selected=isChat?savedModel===card.id:savedEmbedding===card.id;
      const choose=node('button',selected?'Выбрана':isChat?'Выбрать для чата':'Выбрать для памяти','model-select') as HTMLButtonElement;
      choose.type='button';choose.disabled=selected||cloudBusy||freeState.enabled;
      choose.onclick=()=>{if(cloudBusy)return;const field=isChat?model:embedding;field.value=card.id;field.dispatchEvent(new Event('change'));};
      row.append(choose);
    }
    target.append(row);
  }
}
function selectCatalog(filter:string){
  catalogFilter=filter;
  for(const id of ['all','free','fav'])el('catalog-'+id).setAttribute('aria-pressed',String(id===filter));
  renderCatalog();
}

function renderEmbedding(ids:string[],selected:string){
  embedding.replaceChildren(new Option('Выключена · локальный поиск',''));
  for(const id of ids)embedding.append(new Option(id,id));
  if(selected&&![...embedding.options].some(o=>o.value===selected))embedding.append(new Option(selected,selected));
  embedding.value=selected;
  embedding.disabled=cloudBusy;
}
function renderModels(ids:string[],selected:string){
  loadedModels=ids;
  model.replaceChildren();
  const placeholder=document.createElement('option');
  placeholder.value='';placeholder.textContent=ids.length?'Выберите модель':'Нет доступных моделей';
  placeholder.disabled=true;model.append(placeholder);
  for(const id of ids){
    const option=document.createElement('option');option.value=id;option.textContent=id;model.append(option);
  }
  model.value=ids.includes(selected)?selected:'';
  model.disabled=cloudBusy||!ids.length;
}
async function loadCloud(newKey?:string,force=false){
  if(cloudBusy)return;
  cloudBusy=true;key.disabled=true;model.disabled=true;embedding.disabled=true;
  notice('Загрузка моделей…','settings-notice');el('api-latency').textContent='Измерение…';
  try{
    const result=await api<{models:string[];model:string;embedding_model:string;chat_models:string[];embedding_models:string[];cards:ModelCard[];latency_ms:number;favorites:string[];free:FreeStatus;recommended:string}>(force?'cloud/refresh':'cloud/connect',newKey===undefined?{}:{api_key:newKey});
    savedModel=result.model;savedEmbedding=result.embedding_model||'';
    renderEmbedding(result.embedding_models,savedEmbedding);
    if(newKey!==undefined)key.value='';
    key.placeholder='Ключ сохранён · вставьте новый для замены';
    el('open-cloud').classList.add('configured');
    renderModels(result.chat_models,savedModel);
    freeState=result.free;recommended=result.recommended;cards=result.cards;chatIds=result.chat_models;embeddingIds=result.embedding_models;favoritesSet=new Set(result.favorites);
    el('catalog-area').hidden=false;el('api-latency').textContent='API: '+result.latency_ms+' мс';renderCatalog();
    notice(result.models.length?'Доступно моделей: '+result.models.length:'Нет доступных моделей','settings-notice');
  }catch(error){
    notice(error,'settings-notice');el('api-latency').textContent='Ошибка проверки';
    if(newKey!==undefined)key.focus();
  }finally{
    cloudBusy=false;key.disabled=false;model.disabled=!loadedModels.length;embedding.disabled=false;renderFree();renderCatalog();
  }
}
function scheduleKey(){
  clearTimeout(keyTimer);
  const value=key.value.trim();
  if(!value)return;
  keyTimer=setTimeout(()=>void loadCloud(value),650);
}
async function openCloud(){
  clearTimeout(keyTimer);
  if(!cloudBusy){key.value='';key.placeholder='Вставьте API-ключ';}
  dialog.showModal();
  if(cloudBusy)return;
  notice('','settings-notice');
  try{
    const cfg=await api<{configured:boolean;model:string;free:FreeStatus}>('cloud/status',{});freeState=cfg.free;renderFree();
    savedModel=cfg.model;
    if(cfg.configured){
      key.placeholder='Ключ сохранён · вставьте новый для замены';
      if(!key.value.trim()&&!cloudBusy)await loadCloud();
    }else{
      renderModels([],'');renderEmbedding([],'');embedding.disabled=true;el('catalog-area').hidden=true;
      if(!key.value.trim())notice('Вставьте ключ для подключения','settings-notice');
    }
  }catch(error){notice(error,'settings-notice');}
}
async function guarded(button:HTMLButtonElement,action:()=>Promise<void>,target='notice'){
  button.disabled=true;notice('',target);
  try{await action();}catch(e){notice(e,target);}finally{button.disabled=false;}
}
async function start(){
  await session();
  current=await api<State>('state?compact=1');
  await refresh(true);showPending();
  el('older').onclick=()=>void loadOlder();el('latest').onclick=()=>void latest(true);el('retry-chat').onclick=()=>void sendPending();
  const menu=el('toggle-menu');
  function setMenu(collapsed:boolean){document.body.classList.toggle('menu-collapsed',collapsed);menu.setAttribute('aria-expanded',String(!collapsed));menu.title=collapsed?'Развернуть меню':'Свернуть меню';menu.setAttribute('aria-label',menu.title);}
  setMenu(localStorage.getItem('tenamiyora-menu')==='1');
  menu.onclick=()=>{const collapsed=!document.body.classList.contains('menu-collapsed');setMenu(collapsed);localStorage.setItem('tenamiyora-menu',collapsed?'1':'0');};
  setupPrecision();
  setupReading();
  document.addEventListener('visibilitychange',()=>{if(document.hidden){clearTimeout(pollTimer);}else{quietPolls=0;schedulePoll(0);}});
  window.addEventListener('online',()=>{failedPolls=0;schedulePoll(0);});
  window.addEventListener('focus',()=>schedulePoll(0));
  schedulePoll(active||pending?0:5000);
  let pendingCommit='';
  let busy=false;
  const checkButton=el<HTMLButtonElement>('check-update'), installButton=el<HTMLButtonElement>('install-update');
  const updateDialog=el<HTMLDialogElement>('update-dialog');
  el('open-cloud').onclick=()=>void openCloud();
  el('open-update').onclick=()=>updateDialog.showModal();
  el('close-update').onclick=()=>updateDialog.close();
  if(current.update_result)el('update-info').textContent=current.update_result;
  checkButton.onclick=()=>void guarded(checkButton,async()=>{
    pendingCommit='';installButton.disabled=true;
    notice('Проверка GitHub…','update-notice');
    const result=await api<{commit:string;message:string;available:boolean;changed:number}>('update/check',{});
    el('update-info').textContent=result.available?'Обновление '+result.commit.slice(0,8)+' · файлов: '+result.changed+' · '+result.message:'Проект актуален · '+result.commit.slice(0,8);
    pendingCommit=result.available?result.commit:'';
    installButton.disabled=!pendingCommit;
    notice('','update-notice');
  },'update-notice');
  installButton.onclick=async()=>{
    if(!pendingCommit||busy)return;
    busy=true;updating=true;installButton.disabled=true;checkButton.disabled=true;
    el<HTMLButtonElement>('send').disabled=true;
    notice('Скачивание и проверка файлов…','update-notice');
    const bar=el<HTMLProgressElement>('update-progress');bar.hidden=false;bar.removeAttribute('value');
    const timer=setInterval(async()=>{try{const p=await api<{phase:string;received:number;total:number}>('update/progress',{});if(p.phase)notice(p.phase+(p.total>0?' · '+Math.round(p.received/p.total*100)+'%':''),'update-notice');if(p.total>0)bar.value=Math.min(100,p.received/p.total*100);else bar.removeAttribute('value');}catch{}},350);
    try{
      const result=await api<{message:string}>('update/install',{commit:pendingCommit});
      notice(result.message+' Откроется новое окно браузера.','update-notice');
      pendingCommit='';bar.value=100;
    }catch(error){
      notice(error,'update-notice');
      busy=false;updating=false;checkButton.disabled=false;installButton.disabled=!pendingCommit;syncSend();bar.hidden=true;
    }finally{clearInterval(timer);}
  };
  el('close').onclick=()=>dialog.close();
  key.addEventListener('input',scheduleKey);
  key.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();clearTimeout(keyTimer);const value=key.value.trim();if(value)void loadCloud(value);}});
  key.addEventListener('blur',()=>{if(key.value.trim()&&!cloudBusy){clearTimeout(keyTimer);void loadCloud(key.value.trim());}});
  dialog.addEventListener('close',()=>{if(key.value.trim()&&!cloudBusy){clearTimeout(keyTimer);void loadCloud(key.value.trim());}});
  el('catalog-search').addEventListener('input',renderCatalog);
  el('catalog-role').addEventListener('change',renderCatalog);
  for(const id of ['all','free','fav'])el('catalog-'+id).onclick=()=>selectCatalog(id);
  el('catalog-refresh').onclick=()=>void loadCloud(undefined,true);
  async function changeFree(){
    if(cloudBusy)return;
    const enabled=el<HTMLInputElement>('free-first').checked,analysis=el<HTMLInputElement>('free-analysis').checked;
    cloudBusy=true;el<HTMLInputElement>('free-first').disabled=true;el<HTMLInputElement>('free-analysis').disabled=true;
    try{freeState=await api<FreeStatus>('cloud/free',{free_first:enabled,free_analysis:enabled&&analysis});}
    catch(e){notice(e,'settings-notice');}
    finally{cloudBusy=false;model.disabled=!loadedModels.length;embedding.disabled=false;renderFree();renderCatalog();}
    if(freeState.enabled)await loadCloud(undefined,true);
  }
  el('free-first').onchange=()=>void changeFree();el('free-analysis').onchange=()=>void changeFree();
  setInterval(()=>{if(dialog.open&&!cloudBusy&&!document.hidden)void loadCloud();},900000);
  model.onchange=async()=>{
    if(cloudBusy||freeState.enabled||!model.value)return;
    const selected=model.value;
    model.disabled=true;key.disabled=true;cloudBusy=true;
    try{
      await api('settings',{model:selected});
      savedModel=selected;
      notice('Модель выбрана','settings-notice');
    }catch(error){
      model.value=savedModel;
      notice(error,'settings-notice');
    }finally{cloudBusy=false;model.disabled=!loadedModels.length;key.disabled=false;renderCatalog();}
  };
  embedding.onchange=async()=>{
    if(cloudBusy||freeState.enabled)return;
    const selected=embedding.value;
    cloudBusy=true;embedding.disabled=true;key.disabled=true;model.disabled=true;
    try{await api('settings',{embedding_model:selected});savedEmbedding=selected;notice(selected?'Семантическая память включена':'Локальный поиск','settings-notice');}
    catch(error){embedding.value=savedEmbedding;notice(error,'settings-notice');}
    finally{cloudBusy=false;embedding.disabled=false;key.disabled=false;model.disabled=!loadedModels.length;renderCatalog();}
  };
  setupComposer();
  el<HTMLFormElement>('chat-form').onsubmit=e=>{e.preventDefault();if(!busy)void submitChat();};
  el('prompt').addEventListener('keydown',e=>{const event=e as KeyboardEvent;if(event.key==='Enter'&&!event.shiftKey&&!event.isComposing){event.preventDefault();if(!busy&&!generating)void submitChat();}});
}
start().catch(e=>notice(e));
