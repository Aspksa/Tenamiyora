type Message = {skills?:Trace;id:number;user_id?:number;role:string;content:string;dialogue_mode?:string;initiative?:number;local_repair?:number;status?:string;error?:string;request_id?:string};
type Memory = {id:number;content:string};
type State = {skill_catalog:Record<string,Skill>;embedding_model:string;update_result:string;configured:boolean;model:string;messages:Message[];memories:Memory[];counts:{messages:number;memories:number}};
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
  const request=()=>fetch('/api/'+path,{method:body===undefined?'GET':'POST',headers:{'X-Session':token,'Content-Type':'application/json'},cache:'no-store',signal:AbortSignal.timeout(path==='update/install'?300000:path==='update/check'?180000:path==='composer/upload'?60000:(path==='cloud/connect'||path==='cloud/refresh')?120000:15000),...(body===undefined?{}:{body:JSON.stringify(body)})});
  let response=await request();
  if(response.status===403){await session();response=await request();}
  const data=await response.json();
  if(!response.ok)throw new ApiError(data.error||'Ошибка запроса',response.status);
  return data as T;
}
function notice(error:unknown,target='notice'){if(target==='queen-status')el(target).classList.add('queen-error');el(target).textContent=error instanceof Error?error.message:String(error);}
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
let pending:{id:string;text:string;files?:Attachment[];attachments?:string[];skill?:string;agent?:string}|null=null;
try{const raw=sessionStorage.getItem('tenamiyora-pending');if(raw){const item=JSON.parse(raw);if(typeof item.id==='string'&&typeof item.text==='string')pending=item;}}catch{}
function persistPending(){try{if(pending)sessionStorage.setItem('tenamiyora-pending',JSON.stringify(pending));else sessionStorage.removeItem('tenamiyora-pending');}catch{}}
let revision=-1,active=false,historyMode=false,needRetry=false,generating=false,stopping=false,uploading=false;
let attachments:Attachment[]=[];
const MAX_VISIBLE=160;
type Delta={reminder?:Reminder;revision:number;active:boolean;generating?:boolean;request_status:string;changed:boolean;reset?:boolean;messages?:Message[];configured?:boolean;counts?:{messages:number;memories:number}};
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
  const follow=followBottom&&!historyMode&&!smoothInProgress()&&nearBottom(messages.scrollHeight,top,messages.clientHeight,28);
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
function dialogueMode(value:unknown){
  return typeof value==='string'&&['royal','playful','intellectual','work','attentive','creative'].includes(value)?value:'royal';
}
function messageCrown(){
  const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('class','message-crown');svg.setAttribute('aria-hidden','true');svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.5');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');const p=document.createElementNS(ns,'path');p.setAttribute('d','m3 7 4 4 5-7 5 7 4-4-2.5 10h-13ZM6 20h12');svg.append(p);return svg;
}
function restoreFailedText(userId:number){
  const source=messageCache.get(userId),input=el<HTMLTextAreaElement>('prompt');
  if(!source||source.role!=='user'){notice('Загрузите исходное сообщение в истории.');return;}
  if(pending||sending||uploading||active||updating||input.value||attachments.length){
    notice('Сначала завершите текущую отправку или освободите поле ввода.');return;
  }
  input.value=source.content;resizeComposer();input.focus();
  notice('Восстановлен только текст. Проверьте модель и вложения перед отправкой.');
}
type Skill={title:string;group:string;hint:string};
type Trace={debut?:boolean;checks?:string[];actions:number[];cues:number[];applied:string[];phase:string};
type Reminder={id:number;label:string;due?:number};
const skillIcons:Record<string,string>={
  mind:'M12 2 3 8l9 14 9-14Z M3 8h18M8 8l4 14 4-14-4-6Z',
  heart:'M12 21C9 18 2 14 2 8a5 5 0 0 1 10-1 5 5 0 0 1 10 1c0 6-7 10-10 13Z',
  memory:'M12 6Q7 2 2 5v14q5-3 10 1 5-4 10-1V5q-5-3-10 1v14',
  voice:'M3 6l5 5 4-8 4 8 5-5-3 11H6ZM7 21h10',
  growth:'M5 19C1 7 11 5 21 3c0 10-3 19-16 16ZM3 22 15 10',
  initiative:'M12 2Q12 12 22 12 12 12 12 22 12 12 2 12 12 12 12 2Z'
};
const skillMarks:Record<number,string>={
  1:'M3 5h18v12H9l-5 4v-4H3ZM7 9h10M7 13h5',
  2:'M10 14a5 5 0 0 1 0-7l3-3a5 5 0 0 1 7 7l-2 2M14 10a5 5 0 0 1 0 7l-3 3a5 5 0 0 1-7-7l2-2',
  3:'M4 5h5v5H4zM15 14h5v5h-5zM9 7h8v7M15 17H6v-7',
  4:'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0ZM15 15l6 6M7 10h6',
  5:'M12 2 4 5v6q0 7 8 11 8-4 8-11V5ZM8 12l3 3 5-6',
  6:'M5 22V3h14l-4 5 4 5H5',
  7:'M12 21V10L5 3M5 9V3h6M12 10l7-7M13 3h6v6',
  8:'M9 6a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM21 18a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM9 6h9v6M15 9l3 3 3-3',
  11:'M7 8a5 5 0 1 1 8 4l-3 3v1M12 20v1',
  12:'M4 4h16v13H9l-5 4ZM8 9h8M8 13h4',
  14:'M3 4h4v4H3zM10 6h11M3 12h4v4H3zM10 14h11M10 19h8',
  15:'M3 6l2 2 4-5M12 6h9M3 16l2 2 4-5M12 16h9',
  16:'M2 12h4l3-7 5 14 4-7h4',
  21:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM8 9h1M15 9h1M8 14q4 6 8 0',
  24:'M2 6l6 5 4-8 4 8 6-5-3 12H5ZM7 21h10',
  30:'M8 3h8l5 5v8l-5 5H8l-5-5V8ZM8 12h8',
  31:'M4 5h16v16H4ZM8 3v5M16 3v5M4 10h16M8 15h3',
  33:'M12 2l3 7 7 1-5 5 1 7-6-4-6 4 1-7-5-5 7-1Z',
  34:'M6 3h12v18l-6-5-6 5ZM9 8l2 2 4-4',
  35:'M2 6h8l2 3h10v12H2ZM5 13h14',
  37:'M12 3a9 9 0 1 1 0 18 9 9 0 1 1 0-18ZM12 7v5l4 2',
  39:'M4 4l8 8v9M20 4l-8 8M9 18l3 3 3-3',
  43:'M4 11a8 8 0 1 1 2 7M4 5v6h6M12 8v5l4 2',
  44:'M4 4h10v4M20 14v6H4V4M13 12l8-9M15 3h6v6',
  50:'M3 12h2M8 7v10M12 3v18M16 7v10M20 12h1',
  53:'M3 10V7h16l-3-3M21 14v3H5l3 3',
  57:'M4 19 16 3l5 5L6 21H3ZM13 7l4 4',
  63:'M2 12Q12-3 22 12 12 27 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z',
  67:'M3 20h18M6 16v-4M12 16V8M18 16V4',
  79:'M5 3h14v18H5ZM8 12l3 3 5-6',
  86:'M5 10a7 7 0 1 1 14 0v5l2 3H3l2-3ZM10 21h4',
  88:'M19 16A9 9 0 0 1 8 4a9 9 0 1 0 11 12Z'
};

function skillBadge(id:number){
  const skill=current.skill_catalog[id];
  const badge=qNode('span','','skill-badge skill-'+skill.group);
  const icon=qSvg('svg',{viewBox:'0 0 24 24',fill:'none',stroke:'currentColor','stroke-width':1.7,'stroke-linejoin':'round','stroke-linecap':'round','aria-hidden':'true'});
  icon.append(qSvg('path',{d:skillMarks[id]||skillIcons[skill.group]}));
  badge.append(icon,qNode('span',skill.title));badge.title=skill.hint;
  return badge;
}
function drawSkills(row:HTMLElement,m:Message){
  const trace=m.skills;if(!trace||!current.skill_catalog)return;
  const previous=row.querySelector<HTMLDetailsElement>('.skill-strip');
  const phase=m.status==='running'?(m.content?'stream':trace.phase):m.status;
  const stamp=JSON.stringify([phase,trace]);
  if(previous?.dataset.stamp===stamp)return;
  const rail=document.createElement('details');rail.className='skill-strip';rail.dataset.stamp=stamp;rail.open=previous?.open||false;
  const top=qNode('summary'),active=m.status==='running';
  const actions=trace.actions.filter(i=>current.skill_catalog[i]),cues=trace.cues.filter(i=>current.skill_catalog[i]);
  if(active){
    const text=phase==='preparing'?'Подготовка контекста':phase==='stream'?'Получение ответа':'Ожидание модели';
    const face=qNode('span','','skill-face');
    qAura(face,{'Игривость':m.dialogue_mode==='playful'?75:20,'Сосредоточенность':m.dialogue_mode==='work'?85:50},'live-'+m.id);
    top.append(face,qNode('span',text,'skill-progress'));
  }
  const base=[1,16,28,49,50,59,80,2,36];
  const specific=actions.filter(i=>!base.includes(i));
  const main=[...cues,...specific,50,1].filter(i=>cues.includes(i)||actions.includes(i));
  const picks=[...new Set(main)].slice(0,2);
  for(const id of picks)top.append(skillBadge(id));
  top.append(qNode('span','Навыки','skill-expand'));
  rail.append(top);
  if(trace.applied.length)top.insertBefore(qNode('span',trace.debut?'Новое правило':'Адаптация','skill-adapt'),top.lastChild);
  const build=()=>{
    if(!rail.open||rail.childElementCount>1)return;
    for(const [name,ids] of [['Подсказки для модели',cues],['Локальная обработка',specific],['Базовые настройки',actions.filter(i=>base.includes(i))]] as [string,number[]][]){
      if(!ids.length)continue;
      const panel=qNode('div','','skill-list');panel.append(qNode('strong',name));
      for(const id of ids){
        const line=qNode('div','','skill-entry');line.append(skillBadge(id),qNode('span',current.skill_catalog[id].hint));panel.append(line);
      }
      if(name==='Базовые настройки'){
        const more=document.createElement('details');more.className='skill-base';
        more.append(qNode('summary',name));panel.firstChild?.remove();more.append(panel);rail.append(more);
      }else rail.append(panel);
    }
    if(trace.checks?.length){
      const checks=qNode('div','','skill-list');
      checks.append(qNode('strong','Проверка оформления'));
      for(const check of trace.checks)checks.append(qNode('div',check));
      rail.append(checks);
    }
    if(trace.applied.length){
      const panel=qNode('div','','skill-list skill-rules');panel.append(qNode('strong',trace.debut?'Первое применение правила в журнале':'Правила адаптации в контексте'));
      for(const rule of trace.applied)panel.append(qNode('div',rule));
      rail.append(panel);
    }
  };
  rail.addEventListener('toggle',build);build();
  if(previous)previous.replaceWith(rail);else row.insertBefore(rail,row.lastElementChild);
}
async function skillChange(body:unknown){
  await api('personality/skills',body);
  await loadQueen(true);
}
function displayReminder(item?:Reminder|null){
  const old=el('skill-reminder');
  if(!item){old.hidden=true;old.replaceChildren();delete old.dataset.id;return;}
  if(old.dataset.id===String(item.id))return;
  old.hidden=false;old.dataset.id=String(item.id);
  const done=qNode('button','Готово') as HTMLButtonElement;done.type='button';
  done.onclick=async()=>{
    try{await api('personality/skills',{op:'dismiss',id:item.id});displayReminder(null);}
    catch(e){notice(e);}
  };
  old.replaceChildren(skillBadge(86),qNode('span',item.label),done);
}
function skillReport(root:HTMLElement,report:any){
  qFold(root,'Личные навыки и развитие',body=>{
    const log=qSection(body,'Дневник развития');
    log.append(qNode('small','До 500 последних завершённых ответов. Отзывы относятся ко всему ответу, а не к отдельному навыку.'));
    if(report.goal)log.append(qNode('p',report.goal));
    if(!report.journal.length)log.append(qNode('p','Здесь появятся правила, использованные в новых ответах.'));
    for(const r of report.journal)qLine(log,r.day+' UTC',r.rules.join(' '));
    const library=qSection(body,'Личные навыки');
    const filter=document.createElement('input');filter.type='search';filter.placeholder='Название или номер навыка';filter.setAttribute('aria-label',filter.placeholder);
    const list=qNode('div','','skill-library');
    const stats=new Map<number,any>(report.stats.map((r:any)=>[r.id,r]));
    const render=()=>{
      list.replaceChildren();
      const query=filter.value.trim().toLowerCase();
      for(const [key,skill] of Object.entries(current.skill_catalog)){
        if(query&&key!==query&&!skill.title.toLowerCase().includes(query))continue;
        const item=document.createElement('details'),head=qNode('summary'),data=stats.get(Number(key));
        head.append(qNode('span',key),skillBadge(Number(key)),qNode('span',data?data.uses+' ×':'—'));
        item.append(head,qNode('p',skill.hint));
        if(data)item.append(qNode('small','Отзывы на ответы с этим навыком · за '+data.positive+' · против '+data.negative));
        list.append(item);
      }
      if(!list.children.length)list.append(qNode('p','Совпадений нет'));
    };
    filter.oninput=render;render();library.append(filter,list);
  });
}
function skillMemory(root:HTMLElement,data:QueenData){
  const card=qSection(root,'Напоминания и тишина');card.classList.add('queen-wide','skill-settings');
  const prefs=data.preferences;
  const form=document.createElement('form'),label=document.createElement('input'),date=document.createElement('input');
  label.required=true;label.maxLength=180;label.placeholder='О чём напомнить?';label.setAttribute('aria-label',label.placeholder);
  date.type='datetime-local';date.required=true;date.setAttribute('aria-label','Время напоминания на этом устройстве');
  const submit=document.createElement('button');submit.textContent='Добавить';
  form.append(label,date,submit);
  form.onsubmit=async e=>{
    e.preventDefault();submit.disabled=true;
    try{await skillChange({op:'remind',label:label.value,due:Math.floor(new Date(date.value).getTime()/1000)});}
    catch(error){notice(error,'queen-status');}finally{submit.disabled=false;}
  };
  card.append(qNode('small','По местному времени. Появятся в открытом чате, когда вы не печатаете. Текст остаётся на устройстве.'),form);
  for(const item of data.reminders||[]){
    const row=qNode('div','','queen-note'),remove=document.createElement('button');remove.type='button';remove.textContent='Удалить';
    remove.onclick=()=>skillChange({op:'dismiss',id:item.id}).catch(e=>notice(e,'queen-status'));
    row.append(qNode('span',new Date(item.due!*1000).toLocaleString('ru-RU')+' · '+item.label),remove);card.append(row);
  }
  const quiet=qNode('div','','skill-quiet');
  quiet.append(qNode('span',prefs.quiet_until*1000>Date.now()?'Тишина до '+new Date(prefs.quiet_until*1000).toLocaleString('ru-RU'):'Приостановить инициативу и напоминания'));
  for(const min of [60,480,1440,0]){
    const b=document.createElement('button');b.type='button';b.textContent=min?min/60+' ч':'Снять паузу';
    b.onclick=()=>skillChange({op:'quiet',minutes:min}).catch(e=>notice(e,'queen-status'));quiet.append(b);
  }
  card.append(quiet);
  const history=qSection(root,'Хронология бесед');history.classList.add('queen-wide','skill-settings');
  const ttl=document.createElement('select');ttl.setAttribute('aria-label','Срок подбора записей');
  for(const d of [0,7,30,90])ttl.add(new Option(d?'За '+d+' дней':'Без ограничения по дате',String(d)));
  ttl.value=String(prefs.ttl);ttl.onchange=()=>skillChange({op:'ttl',days:Number(ttl.value)}).catch(e=>{ttl.value=String(prefs.ttl);notice(e,'queen-status');});
  history.append(ttl,qNode('small','Фильтр для подборки из 30 записей, включая подсказки для модели и инициативу. История чата и общая память сохраняются.'));
  if(!data.timeline?.length)history.append(qNode('p','Напишите «Запомни проект …», «Запомни переживание …» или «Обсудим позже …».'));
  for(const n of data.timeline||[]){
    const row=qNode('div','','queen-note'),source=document.createElement('button');source.type='button';source.textContent='Источник №'+n.source_id;
    source.onclick=async()=>{
      try{
        el<HTMLDialogElement>('queen-dialog').close();
        await showSource(n.source_id);
      }catch(e){notice(e);}
    };
    row.append(qNode('small',new Date(n.created*1000).toLocaleDateString('ru-RU')+' · '+n.kind),qNode('span',n.content),source);history.append(row);
  }
}
async function showSource(id:number){
  if(!messageNodes.has(id)){
    const page=await api<{messages:Message[]}>('history',{before:id+1});
    if(!page.messages.some(m=>m.id===id)){notice('Источник больше не доступен.');return;}
    clearHistory();historyMode=true;moreHistory=page.messages.length===40;
    for(const m of page.messages)renderMessage(m);
    trimHistory(true);
  }
  const node=messageNodes.get(id)!;
  node.scrollIntoView({block:'center'});node.classList.add('skill-origin');setTimeout(()=>node.classList.remove('skill-origin'),2500);
}

function renderMessage(m:Message){
  const old=messageCache.get(m.id);
  if(old&&old.content===m.content&&old.status===m.status&&old.error===m.error&&old.dialogue_mode===m.dialogue_mode&&old.initiative===m.initiative&&old.local_repair===m.local_repair&&JSON.stringify(old.skills)===JSON.stringify(m.skills))return;
  messageCache.set(m.id,m);
  let row=messageNodes.get(m.id);
  if(!row){
    row=document.createElement('div');row.className='msg '+(m.role==='user'?'user':'assistant');
    row.setAttribute('aria-label',m.role==='user'?'Вы':'Тэна (Тэнамийора)');
    row.append(document.createElement('div'));if(m.role==='assistant')row.append(messageCrown());row.append(document.createElement('small'));
    messageNodes.set(m.id,row);
    const next=[...messages.children].find(child=>Number((child as HTMLElement).dataset.id)>m.id);
    row.dataset.id=String(m.id);messages.insertBefore(row,next||null);
  }
  const body=row.firstElementChild!;
  if(m.role==='assistant'&&m.content.trim()&&!old?.content.trim()&&(m.status==='running'||old?.status==='running'))body.classList.add('text-emerge');
  if(!old||old.content!==m.content||old.status!==m.status){if(m.role==='assistant'){markdown(body as HTMLElement,m.content,m.status!=='running');}else body.textContent=m.content;}
  drawSkills(row,m);
  const error=row.lastElementChild!;
  error.textContent=m.error||(m.local_repair?'Локальная художественная ремарка':m.initiative?'Начала разговор сама':'');
  if(m.status==='error'&&m.role==='assistant'&&m.user_id){
    if(m.error==='Cloud.ru: HTTP 500 · Ошибка API. Автоматического повтора нет.'){
      error.textContent='Cloud.ru: HTTP 500 · Внутренняя ошибка сервера. Попробуйте позже или выберите другую модель. Автоматического повтора нет.';
    }
    const restore=document.createElement('button');
    restore.type='button';restore.className='restore-text';restore.textContent='Вернуть текст в черновик';
    restore.onclick=()=>restoreFailedText(m.user_id!);
    error.append(restore);
  }
  row.classList.toggle('initiative-message',!!m.initiative||!!m.local_repair);
  row.classList.toggle('generating',m.status==='running');
  if(m.role==='assistant'){row.dataset.dialogueMode=dialogueMode(m.dialogue_mode);row.dataset.answerStatus=m.status||'done';}
}
function syncSend(){
  const send=el<HTMLButtonElement>('send');
  send.classList.toggle('is-stop',generating);
  document.body.classList.toggle('chat-generating',generating);
  send.title=generating?'Остановить генерацию':'Отправить сообщение в Cloud.ru';send.setAttribute('aria-label',generating?'Остановить':'Отправить');
  send.disabled=generating?stopping:updating||sending||!!pending||active||uploading;
  el('attach-toggle').toggleAttribute('disabled',uploading||sending||!!pending);
  el('edit-pending').hidden=el('retry-chat').hidden=!pending||!needRetry||sending||active||updating;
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
    const present=!document.hidden&&document.hasFocus()&&!historyMode&&!sending&&!pending&&!active&&!updating&&!uploading&&!attachments.length&&!el<HTMLTextAreaElement>('prompt').value.trim()&&!document.querySelector('dialog[open]')&&nearBottom(messages.scrollHeight,messages.scrollTop,messages.clientHeight);
    const requestId=pending?.id||'';
    const delta=await api<Delta>('chat/sync',{since:force?-1:revision,request_id:requestId,present});
    if(present)displayReminder(delta.reminder);
    active=delta.active;generating=!!delta.generating;if(!generating)stopping=false;
    const anchor=delta.changed||pending?captureScroll():null;
    if(delta.changed){
      el('open-cloud').classList.toggle('configured',!!delta.configured);
      const count=(delta.counts?.messages||0)+(delta.counts?.memories||0);
      if(count!==lastDraw){draw(count);lastDraw=count;}
      if(delta.reset&&!historyMode){clearHistory();moreHistory=(delta.messages?.length||0)>=40;}
      if(anchor&&!anchor.follow&&!delta.reset&&delta.messages?.some(m=>m.role==='assistant'&&m.content.trim()&&m.content!==messageCache.get(m.id)?.content))hasUnreadAnswer=true;
      if(!historyMode)for(const m of delta.messages||[])renderMessage(m);
      revision=delta.revision;
      if(!historyMode)trimHistory(false);
    }
    if(pending&&pending.id===requestId&&delta.request_status&&delta.request_status!=='missing'){
      pending=null;needRetry=false;persistPending();document.getElementById('optimistic')?.remove();notice('');
    }else if(pending&&pending.id===requestId&&delta.request_status==='missing'&&!sending){needRetry=true;showPending();}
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
let hasUnreadAnswer=false,jumping=false,scrollFrame=0,saveTimer:ReturnType<typeof setTimeout>|undefined;
let smoothUntil=0;
function nearBottom(height:number,top:number,viewport:number,threshold=80){return height-top-viewport<threshold;}
function smoothInProgress(){return performance.now()<smoothUntil;}
function updateJump(){
  const near=nearBottom(messages.scrollHeight,messages.scrollTop,messages.clientHeight,hasUnreadAnswer?28:110);
  if(!historyMode&&near)hasUnreadAnswer=false;
  const jump=el('jump-down');
  jump.hidden=!historyMode&&near;
  jump.classList.toggle('has-unread',hasUnreadAnswer);
  const title=hasUnreadAnswer?'К новому ответу':'К последнему сообщению';
  jump.setAttribute('aria-label',title);jump.title=title;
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
async function editPending(){
  if(!pending||sending||active||updating)return;
  const draft=pending;
  sending=true;syncSend();
  try{
    const state=await api<Delta>('chat/sync',{since:revision,request_id:draft.id});
    if(state.active||state.request_status!=='missing'||pending!==draft){
      schedulePoll(0);return;
    }
    const input=el<HTMLTextAreaElement>('prompt');
    input.value=draft.text+(input.value?'\n'+input.value:'');
    attachments=draft.files??(draft.attachments||[]).map(id=>({id,name:'Вложение',size:0,kind:'file'}));
    el<HTMLSelectElement>('skill-select').value=draft.skill||'';
    el<HTMLSelectElement>('agent-select').value=draft.agent||'';
    for(const name of ['skill','agent'])el(name+'-toggle').classList.toggle('selected',!!el<HTMLSelectElement>(name+'-select').value);
    pending=null;needRetry=false;persistPending();
    document.getElementById('optimistic')?.remove();
    renderAttachments();resizeComposer();input.focus();
    notice('Сообщение возвращено в черновик. Перед отправкой проверьте историю.');
  }catch(error){notice(error);}
  finally{sending=false;syncSend();}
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
  pending={id:crypto.randomUUID().replaceAll('-',''),text,files:[...attachments],attachments:attachments.map(a=>a.id),skill:el<HTMLSelectElement>('skill-select').value,agent:el<HTMLSelectElement>('agent-select').value};persistPending();showPending();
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

type QueenData={skill_report?:any;preferences?:any;reminders?:Reminder[];timeline?:any[];revision?:string;unchanged?:boolean;name:string;version:string;state:Record<string,any>;traits?:Record<string,number>;dialogue?:any;facts?:any[];counts?:Record<string,number>;memory_count?:number;memories?:any[];roles?:Record<string,string>;selected?:string;usage?:Record<string,number>;reflection?:Record<string,number>;events?:any[];versions?:any[];daily?:any[];strategies?:any[];analytics?:any;bond?:any;dashboard?:any;growth?:any;outcomes?:any[];voice_quality?:any;initiative?:any;intelligence?:any;soul?:any;companion?:any;memory_health?:any;role_period?:any[];goals?:any[];agent_data?:any;skill_data?:any;graph?:{nodes:any[];links:{a:number;b:number}[]}};
const queenMood:Record<string,string>={calm:'Спокойная',proud:'Гордая',joy:'Радостная',curious:'Любознательная',serious:'Сосредоточенная',playful:'Игривая',concern:'Внимательная'};
const queenTraits:Record<string,string>={dignity:'Достоинство',curiosity:'Любознательность',strategy:'Стратегическое мышление',wit:'Остроумие',loyalty:'Преданность',independence:'Самостоятельность',patience:'Терпение'};
const queenRole:Record<string,string>={'':'Основной',planner:'Планировщик',reviewer:'Критик',writer:'Редактор',developer:'Разработчик',research:'Исследование',code:'Код',writing:'Писатель',analysis:'Анализ',summary:'Обобщение'};
const queenCategory:Record<string,string>={preference:'Предпочтение',owner:'О хозяине',project:'Проект',goal:'Цель',task:'Задача',active:'Активно',completed:'Завершено',conflict:'Противоречие',done:'Ответ завершён',error:'Ошибка',stopped:'Остановлено'};
const toneOptions=[['low','Сдержанно'],['balanced','Умеренно'],['high','Выразительно']];
const queenFields:Record<string,{label:string;options:string[][]}>={pride:{label:'Проявление гордости',options:toneOptions},wit:{label:'Хитрость и находчивость',options:toneOptions},humor:{label:'Юмор',options:[['off','Без шуток'],['balanced','Умеренно'],['playful','Больше юмора']]},playfulness:{label:'Игривость',options:toneOptions},warmth:{label:'Теплота',options:[['reserved','Сдержанно'],['balanced','Умеренно'],['warm','Теплее']]},strictness:{label:'Строгость',options:toneOptions},expression:{label:'Выразительность',options:toneOptions},length:{label:'Длина ответа',options:[['auto','Автоматически'],['short','Кратко'],['detailed','Подробно']]},complexity:{label:'Сложность',options:[['auto','Автоматически'],['simple','Проще'],['technical','Технически']]},address:{label:'Обращение',options:[['ты','На ты'],['вы','На вы']]},adaptation:{label:'Адаптация',options:[['auto','Автоматически'],['fixed','Сдержанная адаптация']]}};
function qNode(tag:string,text='',cls=''){const n=document.createElement(tag);if(cls)n.className=cls;if(text)n.textContent=text;return n;}
function qSection(root:HTMLElement,title:string){const s=qNode('section','','queen-section');s.append(qNode('h3',title));root.append(s);return s;}
function qLine(root:HTMLElement,title:string,value:string|number){const r=qNode('div','','queen-line');r.append(qNode('span',title),qNode('strong',String(value)));root.append(r);}
function qMeter(root:HTMLElement,title:string,value:number){qLine(root,title,value+'/100');const p=document.createElement('progress');p.max=100;p.value=Math.min(100,Math.max(0,value));p.setAttribute('aria-label',title);root.append(p);}
function qFact(root:HTMLElement,r:any){const item=qNode('article','','queen-fact');item.append(qNode('small',(queenCategory[r.category]||r.category)+' · '+(queenCategory[r.status]||r.status)),qNode('strong',r.key),qNode('p',r.value),qNode('small',r.created||''));root.append(item);}
function qAura(root:HTMLElement,scores:Record<string,number>,gradientId='tail-gold'){
  const lively=scores['Игривость']>=50, focused=scores['Сосредоточенность']>=72;
  const svg=qSvg('svg',{viewBox:'0 0 220 220',class:'queen-portrait'+(lively?' lively':''),'aria-hidden':'true'});
  const path=(parent:SVGElement,d:string,fill:string,stroke='none')=>parent.append(qSvg('path',{d,fill,stroke,'stroke-width':1.4,'stroke-linejoin':'round'}));
  const defs=qSvg('defs'),gradient=qSvg('linearGradient',{id:gradientId,x1:0,x2:0,y1:1,y2:0});
  for(const [offset,color] of [['0%','#362412'],['54%','#b18a4d'],['82%','#fff4d8'],['100%','#de9d38']])
    gradient.append(qSvg('stop',{offset,'stop-color':color}));
  defs.append(gradient);svg.append(defs);
  for(let i=0;i<20;i++){
    const g=qSvg('g',{transform:'rotate('+(i*18+9)+' 110 110)'});
    const plume=qSvg('g',{class:'queen-plume'});
    path(plume,'M110 100Q84 47 110 5Q109 20 119 35Q132 54 110 100','url(#'+gradientId+')','#51371c');
    path(plume,'M110 87Q119 58 110 32Q124 55 110 87','#fff5dc');
    g.append(plume);svg.append(g);
  }
  svg.append(qSvg('circle',{cx:110,cy:110,r:66,fill:'#221924',stroke:'#ffda86','stroke-width':2}));
  const face=qSvg('g',{class:'queen-face'});svg.append(face);
  path(face,'M63 150Q50 42 110 57Q170 42 157 150L110 169Z','#e7c384','#fff2c7');
  for(const mirror of [false,true]){
    const ear=qSvg('g',{transform:mirror?'translate(220 0) scale(-1 1)':''});
    path(ear,'M66 98Q50 67 63 31Q92 51 98 72Z','#fff2d4','#c28b40');
    path(ear,'M68 85Q60 64 66 44L87 72Z','#d58e83');
    face.append(ear);
  }
  path(face,'M66 157Q110 121 154 157Q110 195 66 157','#130f17','#e9c174');
  path(face,'M80 146L110 166L140 146L110 174Z','#fff2dc','#e5b865');
  path(face,'M76 104Q75 65 110 65Q145 65 144 104Q144 135 110 147Q76 135 76 104','#ffe1c9');
  for(const mirror of [false,true]){
    const side=qSvg('g',{transform:mirror?'translate(220 0) scale(-1 1)':''});
    path(side,'M110 64Q99 85 76 97Q82 127 61 149Q70 120 65 100Q66 57 110 57Z','#fff4d6','#dab071');
    path(side,'M74 90Q81 69 102 65Q80 78 74 90','#e8be80');
    path(side,focused?'M82 97Q90 96 101 101':'M82 98Q90 93 101 98','none','#854529');
    const eye=qSvg('g',{class:'queen-blink'});
    path(eye,'M82 104Q95 99 102 108Q91 117 82 104','#fffdf3');
    eye.append(qSvg('circle',{cx:93,cy:107,r:5,fill:'#c37612'}),qSvg('circle',{cx:93,cy:106,r:2.8,fill:'#35202a'}),qSvg('circle',{cx:91,cy:105,r:1.4,fill:'#fff'}));
    path(eye,'M78 100Q82 104 89 102Q99 101 102 108Q96 103 85 106Z','#391c21');
    side.append(eye,qSvg('ellipse',{cx:86,cy:117,rx:6,ry:2,fill:'#ec9a82',opacity:.45}));
    path(side,'M73 122L77 133L73 143L69 133Z','#ffc957','#fff0bc');
    face.append(side);
  }
  path(face,lively?'M100 126Q110 137 120 125Q111 143 100 126':focused?'M104 129L116 129':'M102 128Q110 133 119 126',lively?'#ba5653':'none','#ae5547');
  path(face,'M86 46L99 55L110 34L121 55L134 46L128 68Q110 63 92 68Z','#ae7427','#fff2ac');
  path(face,'M110 46L116 57L110 65L104 57Z','#ffdc78','#fff9d6');
  root.append(svg);
}
function qCompanion(root:HTMLElement,d:any){
  qFold(root,'Характер и память бесед',body=>{
    const grid=qNode('div','','queen-feelings');
    for(const [name,value] of Object.entries(d.scores)){
      const item=qNode('div');qMeter(item,name,Number(value));grid.append(item);
    }
    body.append(grid);
    const notes=qSection(body,'Записи бесед');
    notes.append(qNode('small','Скажите «Обсудим позже …» или «Запомни событие …». Удаление из этого списка сохраняет историю чата и общую память.'));
    for(const n of d.notes){
      const row=qNode('div','','queen-note'),remove=qNode('button','Убрать');
      remove.type='button';remove.setAttribute('aria-label','Убрать запись '+n.content);
      remove.onclick=async()=>{
        remove.disabled=true;
        try{await api('personality/forget-note',{source_id:n.source_id});await loadQueen(true);}
        catch(error){remove.disabled=false;notice(error,'queen-status');}
      };
      row.append(qNode('small',n.kind),qNode('span',n.content),remove);notes.append(row);
    }
    const scene=qSection(body,'Сцена');
    const summary=[d.scene.setting,d.scene.pose,d.scene.gesture].filter(Boolean).join(' · ');
    scene.append(qNode('p',summary||'Задайте место и предметы фразой «Сцена: сад у озера, на столе чай».'));
    if(summary)scene.append(qNode('small','До семи дней можно сказать «Продолжи сцену» или «Заверши сцену».'));
    const lessons=qSection(body,'Замечания к ответам');
    lessons.append(qNode('small','При автоматической адаптации два похожих замечания за 30 дней влияют на ответы в том же режиме.'));
    for(const item of d.lessons)qLine(lessons,item.text,item.count+' ×');
  });
}
function queenPreview(settings:Record<string,string>){
  const you=settings.address==='ты'?'твой':'ваш';
  if(settings.humor==='off'||settings.playfulness==='low')return 'Хозяин, я готова разобрать '+you+' вопрос и предложить решение.';
  if(settings.humor==='playful'||settings.playfulness==='high')return 'Хозяин, двадцать хвостов и ни одного свободного — займёмся '+(you==='твой'?'твоим':'вашим')+' проектом?';
  return 'Хозяин, предлагаю начать с главного. Королевский порядок ещё никому не мешал.';
}

function qSvg(tag:string,attrs:Record<string,string|number>={}){
  const n=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));return n;
}
function qTitle(node:SVGElement,text:string){const title=qSvg('title');title.textContent=text;node.append(title);}
function qLegend(root:HTMLElement,items:{name:string;cls:string;value?:number}[]){
  const legend=qNode('div','','queen-legend');
  for(const item of items){const row=qNode('span','','queen-legend-item');row.append(qNode('i','',item.cls),qNode('span',item.name+(item.value===undefined?'':' · '+item.value)));legend.append(row);}
  root.append(legend);
}
function qDay(day:string){
  return new Date(day+'T00:00:00Z').toLocaleDateString('ru-RU',{day:'numeric',month:'short',timeZone:'UTC'}).replace('.','');
}
function qDuration(ms:number){
  return ms<1000?ms+' мс':(ms/1000).toLocaleString('ru-RU',{maximumFractionDigits:2})+' с';
}
function qCurve(points:number[][]){
  if(!points.length)return '';
  let path='M'+points[0].join(' ');
  for(let i=1;i<points.length;i++){
    const [x0,y0]=points[i-1],[x1,y1]=points[i],mid=(x0+x1)/2;
    path+=' C'+mid+' '+y0+' '+mid+' '+y1+' '+x1+' '+y1;
  }
  return path;
}
function qArea(svg:SVGElement,plot:HTMLElement,values:(number|null)[],id:string,color:string){
  const defs=qSvg('defs'),gradient=qSvg('linearGradient',{id,x1:0,x2:0,y1:0,y2:1,gradientUnits:'objectBoundingBox'});
  for(const [offset,opacity] of [[0,.42],[1,.025]])gradient.append(qSvg('stop',{offset,'stop-color':color,'stop-opacity':opacity}));
  defs.append(gradient);svg.append(defs);
  let points:number[][]=[];
  function flush(){
    if(points.length>1){
      const line=qCurve(points);
      svg.append(qSvg('path',{d:line+' L'+points[points.length-1][0]+' 144 L'+points[0][0]+' 144 Z',fill:'url(#'+id+')'}),
        qSvg('path',{d:line,fill:'none',stroke:color,'stroke-width':2.4,'vector-effect':'non-scaling-stroke'}));
    }
    for(const [x,y] of points){
      if(points.length>1&&values.length>30)continue;
      const dot=qNode('i','','crown-time-dot');dot.style.left=x/7.2+'%';dot.style.top=y/1.44+'%';dot.style.background=color;plot.append(dot);
    }
    points=[];
  }
  values.forEach((v,i)=>{if(v===null)flush();else points.push([(i+.5)*720/values.length,v]);});
  flush();
}
function qRadar(root:HTMLElement,scores:Record<string,number>){
  const section=qSection(root,'Характер Королевы');section.classList.add('queen-radar');
  const axes=Object.entries(scores);
  const svg=qSvg('svg',{viewBox:'0 0 390 302',role:'img','aria-label':axes.map(([k,v])=>k+' '+v+' из 100').join(', ')});
  const xy=(i:number,r:number)=>[195+.93*r*Math.sin(2*Math.PI*i/axes.length),155-.93*r*Math.cos(2*Math.PI*i/axes.length)];
  const polygon=(values:number[])=>values.map((r,i)=>xy(i,r).join(',')).join(' ');
  const gradient=qSvg('linearGradient',{id:'trait-light',x1:0,x2:0,y1:0,y2:1});
  gradient.append(qSvg('stop',{offset:0,'stop-color':'#ffe19b','stop-opacity':.6}),qSvg('stop',{offset:1,'stop-color':'#ed8862','stop-opacity':.18}));
  const defs=qSvg('defs');defs.append(gradient);svg.append(defs);
  for(const r of [20,40,60,80,100])svg.append(qSvg('polygon',{points:polygon(axes.map(()=>r)),fill:'none',stroke:r===100?'#826749':'#50404a'}));
  axes.forEach((_,i)=>{const [x,y]=xy(i,100);svg.append(qSvg('line',{x1:195,y1:155,x2:x,y2:y,stroke:'#554452'}));});
  svg.append(qSvg('polygon',{points:polygon(axes.map(([,v])=>v)),fill:'url(#trait-light)',stroke:'#f9c67f','stroke-width':2}));
  axes.forEach(([key,value],i)=>{
    const [cx,cy]=xy(i,value),[x,y]=xy(i,144);
    const dot=qSvg('circle',{cx,cy,r:4,fill:'#fff2cd',stroke:'#c88a44'});
    qTitle(dot,key+' · '+value+'/100');
    const label=qSvg('text',{x,y:y-3,'text-anchor':'middle',fill:'#e5dce7','font-size':14});
    label.textContent=key==='Сосредоточенность'?'Фокус':key;
    const number=qSvg('text',{x,y:y+15,'text-anchor':'middle',fill:'#ffda96','font-size':16,'font-weight':600});
    number.textContent=String(value);svg.append(dot,label,number);
  });
  section.append(svg,qNode('small','Текущее состояние · шкала от 0 до 100'));
}
function qDevelopment(root:HTMLElement,rows:any[]){
  const section=qSection(root,'Развитие личности');section.classList.add('queen-development');
  const total=rows.reduce((n,r)=>n+r.total,0);
  section.append(qNode('small','Завершённые ответы с правилами адаптации'));
  const summary=qNode('div','','growth-total');
  summary.append(qNode('strong',total.toLocaleString('ru-RU')),qNode('span','за '+rows.length+' дней'));
  section.append(summary);
  if(total)qTrend(section,rows,false,true);
  else section.append(qNode('p','За выбранный период в журнале нет завершённых ответов с правилами адаптации.','queen-blank'));
  section.append(qNode('small','Один ответ учитывается один раз, даже если применялось несколько правил. Данные из локального журнала.'));
}
function qTrend(root:HTMLElement,rows:any[],timing=false,growth=false,bars=false){
  const valid=(r:any)=>timing?r.ms!=null:r.total>0;
  if(!growth&&!rows.some(valid)){
    root.append(qNode('p',timing?'За этот период нет замеров времени.':'За этот период нет попыток. Выберите более длинный период или начните беседу.','queen-blank'));return;
  }
  const metrics=[['completed','Завершено','done'],['errors','Ошибки','error'],['stopped','Остановлено','stop'],['other','Другое','other']];
  const count=(r:any,k:string)=>k==='other'?Math.max(0,r.total-r.completed-r.errors-r.stopped):r[k];
  const visible=growth?[]:metrics.filter(([k])=>rows.some(r=>count(r,k)>0));
  const maximum=Math.max(1,...rows.map(r=>timing?r.ms||0:r.total));
  const unit=timing&&maximum>=1000?100:1;
  const step=Math.max(1,Math.ceil(maximum/(4*unit)))*unit,scale=4*step;
  const chart=qNode('div','','crown-chart'),axis=qNode('div','','crown-scale'),plot=qNode('div','','crown-plot');
  const svg=qSvg('svg',{viewBox:'0 0 720 144',preserveAspectRatio:'none',class:'queen-trend','aria-hidden':'true'});
  const spacing=720/rows.length,x=(i:number)=>(i+.5)*spacing,y=(n:number)=>144*(1-n/scale);
  for(let i=4;i>=0;i--){
    axis.append(qNode('span',timing?qDuration(step*i):String(step*i)));
    svg.append(qSvg('line',{x1:0,x2:720,y1:y(step*i),y2:y(step*i),class:'queen-gridline'}));
  }
  if(!bars){
    const values=rows.map(r=>timing?(valid(r)?y(r.ms):null):y(r.total));
    qArea(svg,plot,values,growth?'growth-light':'answers-light',timing?'#95dbcf':growth?'#ffb37b':'#f3ca80');
  }else{
    const bw=Math.min(48,spacing*.7);
    rows.forEach((r,i)=>{
      let sum=0;
      for(const [key,,name] of visible){
        const n=count(r,key);if(!n)continue;
        sum+=n;
        svg.append(qSvg('rect',{x:x(i)-bw/2,y:y(sum),width:bw,height:144*n/scale,rx:Math.min(bw*.2,3,36*n/scale),class:'queen-series-'+name}));
      }
    });
  }
  const dates=qNode('div','','crown-dates');
  for(const i of rows.length===7?[0,1,2,3,4,5,6]:[0,Math.floor(rows.length/4),Math.floor(rows.length/2),Math.floor(rows.length*.75),rows.length-1]){
    const label=qNode('span',qDay(rows[i].day),i===0||i===rows.length-1||i===Math.floor(rows.length/2)?'':'extra-date');label.style.left=x(i)/7.2+'%';dates.append(label);
  }
  const cursor=qNode('i','','crown-marker'),readout=qNode('div','','crown-readout');
  const slider=document.createElement('input');slider.type='range';slider.min='0';slider.max=String(rows.length-1);
  slider.setAttribute('aria-label',growth?'Ответы с адаптацией по дням':timing?'Время ответа по дням':'Результаты по дням');
  function select(index:number){
    const row=rows[index];
    cursor.style.left=x(index)/7.2+'%';slider.value=String(index);
    readout.replaceChildren(qNode('strong',qDay(row.day)+' · UTC'));
    const summary=growth?'Ответов '+row.total:timing?(valid(row)?qDuration(row.ms)+' · ответов '+row.samples:'Нет замеров'):'Всего '+row.total;
    readout.append(qNode('span',summary));
    if(!timing&&!growth)qLegend(readout,visible.map(([k,name,cls])=>({name,cls:'queen-series-'+cls,value:count(row,k)})));
    slider.setAttribute('aria-valuetext',Array.from(readout.querySelectorAll('strong,span:not(.queen-legend-item)')).map(n=>n.textContent).join(', '));
  }
  slider.oninput=()=>select(Number(slider.value));
  slider.onpointermove=e=>{
    if(e.pointerType!=='mouse'||e.buttons)return;
    const rect=slider.getBoundingClientRect();
    select(Math.min(rows.length-1,Math.max(0,Math.floor((e.clientX-rect.left)*rows.length/rect.width))));
  };
  select(growth?rows.length-1:rows.map(valid).lastIndexOf(true));
  plot.append(svg,cursor,slider);chart.append(axis,plot,dates);root.append(chart,readout);
  const details=qNode('details','','queen-chart-details');details.append(qNode('summary','Данные по дням · UTC'));
  for(const r of rows)qLine(details,r.day,growth?r.total:timing?(valid(r)?qDuration(r.ms)+' · ответов '+r.samples:'Нет замеров'):visible.map(([k,name])=>name+' '+count(r,k)).join(' · '));
  root.append(details);
}
function qDonut(root:HTMLElement,rows:any[],label:(r:any)=>string){
  const total=rows.reduce((n,r)=>n+Math.max(0,Number(r.total)||0),0);
  if(!total){root.append(qNode('p','Пока нет событий.'));return;}
  const svg=qSvg('svg',{viewBox:'0 0 150 150',class:'queen-donut',role:'img','aria-label':rows.map(r=>label(r)+': '+r.total).join(', ')});
  svg.append(qSvg('circle',{cx:75,cy:75,r:55,class:'queen-ring-base'}));
  const palette=['queen-ring-0','queen-ring-1','queen-ring-2','queen-ring-3','queen-ring-4','queen-ring-5','queen-ring-6'];
  let offset=0;const items=[];
  rows.forEach((r,i)=>{const share=r.total/total*100,cls=r.tone||palette[i%palette.length],circle=qSvg('circle',{cx:75,cy:75,r:55,pathLength:100,'stroke-dasharray':share+' '+(100-share),'stroke-dashoffset':-offset,transform:'rotate(-90 75 75)',class:'queen-ring '+cls});qTitle(circle,label(r)+': '+r.total);svg.append(circle);offset+=share;items.push({name:label(r)+' · '+Math.round(share)+'%',cls,value:r.total});});
  const number=qSvg('text',{x:75,y:80,'text-anchor':'middle',class:'queen-ring-number'});number.textContent=String(total);svg.append(number);const layout=qNode('div','','crown-breakdown');layout.append(svg);qLegend(layout,items);root.append(layout);
}

function qSymbol(name:string){
  const paths:Record<string,string>={chat:'M4 4h16v13H9l-5 4Z M8 8h8m-8 4h6',memory:'M5 5h14v14H5Z M8 9h8m-8 4h8',check:'m5 12 4 4L19 6',clock:'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18m0 4v5l3 2',crown:'m3 7 4 4 5-7 5 7 4-4-2.5 10h-13ZM6 20h12'};
  const svg=qSvg('svg',{viewBox:'0 0 24 24',fill:'none',stroke:'currentColor','stroke-width':1.5,'stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':'true',class:'queen-metric-icon'});svg.append(qSvg('path',{d:paths[name]||paths.crown}));return svg;
}
function qSpark(root:HTMLElement,values:number[]){
  const svg=qSvg('svg',{viewBox:'0 0 120 30',class:'queen-spark','aria-hidden':'true'}),max=Math.max(1,...values);
  if(values.length){const points=values.map((v,i)=>(2+i*116/Math.max(1,values.length-1))+','+(28-26*v/max));svg.append(qSvg('polygon',{points:'2,28 '+points.join(' ')+' 118,28',class:'queen-spark-area'}),qSvg('polyline',{points:points.join(' '),class:'queen-spark-line'}));}root.append(svg);
}
let queenChart=0;
function qDashboard(root:HTMLElement,d:any,scores?:Record<string,number>){
  if(!d)return;
  const grid=qNode('div','','queen-vitals queen-wide');
  const times=d.timing.filter((r:any)=>r.ms!==null&&r.samples>0);
  const samples=times.reduce((n:number,r:any)=>n+r.samples,0);
  const mean=samples?times.reduce((n:number,r:any)=>n+r.ms*r.samples,0)/samples/1000:null;
  const facts=Object.values(d.memory||{}).reduce((n:number,v)=>n+Number(v||0),0);
  for(const item of [{name:'Сообщения',value:d.message_count,icon:'chat'},{name:'Записи памяти',value:d.memory_count,icon:'memory'},{name:'Завершено',value:d.totals.completed,icon:'check'},{name:'Время ответа',value:mean===null?'—':qDuration(Math.round(mean*1000)),icon:'clock'}]){
    const card=qNode('div','','queen-vital');const label=qNode('div','','queen-vital-label');label.append(qSymbol(item.icon),qNode('span',item.name));card.append(label,qNode('strong',typeof item.value==='number'?item.value.toLocaleString('ru-RU'):String(item.value)));card.title=['clock','check'].includes(item.icon)?'За выбранный период':'За всё время';grid.append(card);
  }
  root.append(grid);
  if(scores)qRadar(root,scores);
  if(d.development)qDevelopment(root,d.development);
  const activity=qSection(root,'Динамика ответов');activity.classList.add('queen-wide','queen-main-chart');
  const switcher=qNode('div','','crown-switch'),body=qNode('div','','crown-graph');
  activity.append(switcher,body);
  for(const [i,name] of ['Количество','Время','По статусам'].entries()){
    const button=qNode('button',name) as HTMLButtonElement;button.type='button';
    button.onclick=()=>{
      queenChart=i;
      for(const b of switcher.children)b.setAttribute('aria-pressed',String(b===button));
      body.replaceChildren();qTrend(body,i===1?d.timing:d.series,i===1,false,i===2);
    };
    switcher.append(button);
  }
  (switcher.children[queenChart] as HTMLButtonElement).click();
  activity.append(qNode('small',qDay(d.start)+' — '+qDay(d.end)+' · UTC. Среднее время учитывает только завершённые ответы.'));
  const status=qSection(root,'Результаты ответов');qDonut(status,[{name:'Завершено',tone:'queen-series-done',total:d.totals.completed},{name:'Ошибки',tone:'queen-series-error',total:d.totals.errors},{name:'Остановлено',tone:'queen-series-stop',total:d.totals.stopped},{name:'Другое',tone:'queen-series-other',total:Math.max(0,d.totals.total-d.totals.completed-d.totals.errors-d.totals.stopped)}].filter(r=>r.total>0),r=>r.name);
  const memory=qSection(root,'Память · структура');qDonut(memory,Object.entries(d.memory).map(([name,total])=>({name,total})),r=>queenCategory[r.name]||r.name);if(facts)memory.append(qNode('small','Структурированные сведения, не дубликат счётчика долговременной памяти.'));
  qFold(root,'Дополнительная аналитика',body=>{
    qDonut(qSection(body,'Моделируемые состояния'),d.moods,r=>queenMood[r.name]||r.name);
    qDonut(qSection(body,'Отзывы хозяина'),d.feedback,r=>({positive:'Положительный',negative:'Отрицательный',style:'Стиль'} as Record<string,string>)[r.name]||r.name);
    body.append(qNode('small','UTC: '+d.start+' — '+d.end+'. Данные ограничены объёмом локальных журналов.'));});
}
function qBars(root:HTMLElement,rows:any[],label:(r:any)=>string){
  const max=Math.max(1,...rows.map(r=>Number(r.total)||0));
  if(!rows.length)root.append(qNode('p','Пока нет событий.'));
  for(const r of rows){qLine(root,label(r),r.total);const bar=qNode('div','','queen-chart-track');const fill=qNode('div','','queen-chart-fill');fill.style.width=(100*r.total/max)+'%';bar.append(fill);root.append(bar);if(r.completed!==undefined)root.append(qNode('small','Завершено: '+r.completed+' · ошибок: '+r.errors+' · остановлено: '+r.stopped));}
}
function qMemoryGraph(root:HTMLElement,graph:{nodes:any[];links:{a:number;b:number}[]}){
  if(!graph.nodes.length){root.append(qNode('p','Связи появятся по мере сохранения сведений.'));return;}
  const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 360 260');svg.setAttribute('class','queen-memory-graph');svg.setAttribute('role','img');svg.setAttribute('aria-label','Связи между последними структурированными сведениями');
  const positions=new Map<number,{x:number;y:number}>();
  graph.nodes.forEach((n,i)=>{const a=i*2.399963,r=18+Math.sqrt(i)*18;positions.set(n.id,{x:180+Math.cos(a)*r,y:130+Math.sin(a)*r});});
  for(const edge of graph.links){const a=positions.get(edge.a),b=positions.get(edge.b);if(!a||!b)continue;const line=document.createElementNS(ns,'line');for(const [k,v] of Object.entries({x1:a.x,y1:a.y,x2:b.x,y2:b.y}))line.setAttribute(k,String(v));line.setAttribute('class','queen-memory-link');svg.append(line);}
  for(const n of graph.nodes){const pos=positions.get(n.id)!;const node=document.createElementNS(ns,'circle');node.setAttribute('cx',String(pos.x));node.setAttribute('cy',String(pos.y));node.setAttribute('r',n.status==='conflict'?'5':'4');node.setAttribute('class',n.status==='conflict'?'queen-memory-conflict':'queen-memory-node');const title=document.createElementNS(ns,'title');title.textContent=n.key;node.append(title);svg.append(node);}
  root.append(svg,qNode('small',graph.nodes.length+' сведений · '+graph.links.length+' связей. Наведи курсор на узел для названия.'));
}
function qBond(root:HTMLElement,data:any,searchable=false){
  if(!data)return;
  const s=qSection(root,'Совместная история');
  qLine(s,'Первое сохранённое сообщение',data.first_message||'Пока нет');
  qLine(s,'Сообщений в локальной истории',data.messages);qLine(s,'Связей эпизодов',data.links);
  const names:Record<string,string>={decision:'Решение',important:'Важный разговор',correction:'Исправленная ошибка',outcome:'Итог'};
  for(const ep of data.episodes){const row=qNode('article','','queen-fact');row.append(qNode('small',(names[ep.kind]||ep.kind)+' · '+ep.created+' · #'+ep.id),qNode('p',ep.text));s.append(row);}
  if(!data.episodes.length)s.append(qNode('p','Отметьте важное сообщение: «решение: …», «важный разговор: …», «исправленная ошибка: …» или «итог: …».'));
  const words=qSection(root,'Совместный словарь');for(const item of data.terms)qLine(words,item.alias,item.meaning);
  if(!data.terms.length)words.append(qNode('p','Команда: запомни выражение: слово = значение'));
  if(searchable){
    const find=qSection(root,'Поиск по всей истории'),input=document.createElement('input'),button=qNode('button','Найти') as HTMLButtonElement,results=qNode('div');
    input.type='search';input.maxLength=500;input.placeholder='Тема или ключевые слова';input.setAttribute('aria-label','Поиск по истории');button.type='button';
    let searchId=0;
    async function run(){const query=input.value.trim();if(!query)return;const id=++searchId;button.disabled=true;results.replaceChildren(qNode('p','Поиск…'));try{const data=await api<{results:any[]}>('personality/search',{query});if(id!==searchId||!results.isConnected)return;results.replaceChildren();if(!data.results.length)results.append(qNode('p','Совпадений нет.'));for(const r of data.results){const item=qNode('article','','queen-fact');item.append(qNode('small',(r.role==='user'?'Хозяин':'Королева')+' · '+r.created+' · #'+r.id),qNode('p',r.text));results.append(item);}}catch(e){if(id===searchId)results.replaceChildren(qNode('p',e instanceof Error?e.message:String(e)));}finally{if(id===searchId)button.disabled=false;}}
    button.onclick=()=>void run();input.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();void run();}};const controls=qNode('div','','queen-search');controls.append(input,button);find.append(controls,results);
  }
}
function qEvolution(root:HTMLElement,data:any){
  if(!data)return;
  
  const models=qSection(root,'Использование моделей');qBars(models,data.models,r=>r.name||'Не указана');
  const agents=qSection(root,'Опыт агентных ролей');qBars(agents,data.agents,r=>queenRole[r.name]||r.name);
  const skills=qSection(root,'Опыт навыков');qBars(skills,data.skills,r=>queenRole[r.name]||r.name);
  const intents=qSection(root,'Намерения · локальная оценка');qBars(intents,data.intents,r=>r.name);
  const feedback=qSection(root,'Замечания к предыдущим ответам');for(const r of data.feedback)qLine(feedback,r.created+' · #'+r.target_id,({positive:'Положительное',negative:'Отрицательное',style:'Стиль'} as Record<string,string>)[r.kind]||r.kind);if(!data.feedback.length)feedback.append(qNode('p','Нет явных отзывов.'));
  const style=qSection(root,'История изменения стиля');for(const r of data.settings_history)qLine(style,queenFields[r.key]?.label||r.key,r.value+' · '+r.created);
  const strategies=qSection(root,'Текущие стратегии');for(const r of data.strategies)qLine(strategies,r.code,r.status+' · '+r.created);
  const history=qSection(root,'Хронология опыта');for(const r of data.history)history.append(qNode('p',r.created+' · '+(queenCategory[r.status]||r.status)+' · '+r.intent+' · '+(r.model||'Модель не указана')));
  history.append(qNode('small','Статистика отражает наблюдаемые события, а не качество решений или IQ.'));
}
let queenTab='overview',queenRequest=0,queenSaving=false,queenData:QueenData|null=null;
let queenRenderKey='',queenRevision='';

function qFold(root:HTMLElement,title:string,build:(body:HTMLElement)=>void){
  const fold=qNode('details','','queen-fold queen-wide'),summary=qNode('summary',title),body=qNode('div','','queen-fold-body');fold.append(summary,body);root.append(fold);
  let built=false;fold.addEventListener('toggle',()=>{if(fold.open&&!built){build(body);built=true;}});return fold;
}
function qRoles(root:HTMLElement,data:any,name:'agent'|'skill'){
  const title=name==='agent'?'Агенты':'Навыки',s=qSection(root,title);s.append(qNode('small','Профили одной модели'));
  const icons:Record<string,string>={planner:'M4 5h16M4 12h16M4 19h16',reviewer:'m5 12 4 4L19 6',writer:'M4 20l5-1L20 8l-4-4L5 15Z',developer:'m8 6-6 6 6 6m8-12 6 6-6 6',research:'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14m5 12 5 5',code:'m8 6-6 6 6 6m8-12 6 6-6 6',analysis:'M4 20V4m0 16h16M9 16v-6m5 6V7m5 9V4',summary:'M5 5h14v14H5Z M8 9h8m-8 4h6'};
  const grid=qNode('div','','queen-role-grid');
  for(const [key,value] of Object.entries(data.roles||{})){
    const card=qNode('button','','queen-role-card') as HTMLButtonElement;card.type='button';card.setAttribute('aria-pressed',String(data.selected===key));card.title=String(value||'Без специального профиля');
    const svg=qSvg('svg',{viewBox:'0 0 24 24',fill:'none',stroke:'currentColor','stroke-width':1.5,'stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':'true'});svg.append(qSvg('path',{d:icons[key]||'M12 3l3 6 6 3-6 3-3 6-3-6-6-3 6-3Z'}));
    card.append(svg,qNode('strong',queenRole[key]||key),qNode('small',data.selected===key?'Выбрано':String(data.usage?.[key]||0)+' событий'));
    card.onclick=()=>{const select=el<HTMLSelectElement>(name+'-select');select.value=key;el(name+'-toggle').classList.toggle('selected',!!key);void loadQueen(true);};grid.append(card);
  }
  s.append(grid);
  qFold(root,'Статистика: '+title.toLowerCase(),body=>qBars(body,data.role_period||[],r=>queenRole[r.name]||r.name));
}
function renderQueen(data:QueenData){
  const root=el('queen-content'),scroll=root.scrollTop;
  const openFolds=new Set(Array.from(root.querySelectorAll<HTMLDetailsElement>('.queen-fold[open]')).map(d=>d.querySelector('summary')?.textContent));
  root.replaceChildren();const state=data.state;
  if(queenTab==='overview'){
    const hero=qSection(root,'Королева');hero.classList.add('queen-hero','queen-wide');
    const image=qNode('div','','queen-hero-aura');qAura(image,data.companion?.scores||{});
    const info=qNode('div','','queen-hero-info');info.append(qNode('small','Настроение Королевы'),qNode('h3',queenMood[state.mood]||'Состояние не определено'));qMeter(info,'Интенсивность',state.intensity);hero.append(image,info);
    if(data.companion){
      const highlights=qNode('div','','crown-highlights');
      for(const k of ['Спокойствие','Любопытство','Игривость'])qMeter(highlights,k,data.companion.scores[k]);
      hero.append(highlights);qCompanion(root,data.companion);
    }
    if(data.skill_report)skillReport(root,data.skill_report);
    qDashboard(root,data.dashboard,data.companion?.scores);
    if(data.growth){
      const g=data.growth,sec=qSection(root,'Саморазвитие · Free Only');sec.classList.add('queen-wide','queen-growth');
      const labels:Record<string,string>={waiting:'Ожидание опыта',collecting:'Накопление наблюдений',running:'Анализ',applied:'Улучшение применено',no_free:'Нет подтверждённой бесплатной модели',no_change:'Без изменений',error:'Анализ остановлен',deferred:'Отложено',paused:'Пауза',interrupted:'Прервано',rejected:'Отклонено'};
      qLine(sec,g.enabled?labels[g.status]||g.status:'Пауза',g.active+' активных правил');
      if(g.domains){qLine(sec,'Общение',g.domains.dialogue);qLine(sec,'Логика и память',g.domains.reasoning);}
      if(data.voice_quality){const q=data.voice_quality;qLine(sec,'Лишние технические пояснения (эвристика)',q.drift+' / '+q.total);qLine(sec,'Локально исправлено сцен',q.repaired||0);}
      if(data.memory_health){const h=data.memory_health;qLine(sec,'Связи памяти',h.links);qLine(sec,'Неразрешённые противоречия',h.conflicts);}
      const line=qNode('div','','queen-growth-flow');for(const name of ['Опыт','Анализ','Проверка','Адаптация'])line.append(qNode('span',name));sec.append(line);
      const detail=qNode('details','','queen-chart-details');detail.append(qNode('summary','История и управление'));
      const label=qNode('label','','queen-live-label'),check=document.createElement('input');check.type='checkbox';check.checked=!!g.enabled;
      check.onchange=async()=>{check.disabled=true;try{await api('personality/growth',{enabled:check.checked});await loadQueen(true);}catch(e){check.checked=!check.checked;notice(e,'queen-status');}finally{check.disabled=false;}};
      label.append(check,qNode('span','Автоматическое развитие'));detail.append(label);
      if(data.initiative){const l=qNode('label','','queen-live-label'),i=document.createElement('input');i.type='checkbox';i.checked=!!data.initiative.enabled;i.onchange=async()=>{i.disabled=true;try{await api('personality/initiative',{enabled:i.checked});await loadQueen(true);}catch(e){i.checked=!i.checked;notice(e,'queen-status');}finally{i.disabled=false;}};l.append(i,qNode('span','Иногда начинать разговор первой'));detail.append(l);}
      for(const row of g.runs||[])qLine(detail,new Date(row.started*1000).toLocaleString('ru-RU'),(labels[row.status]||row.status)+(row.code?' · '+row.code:''));
      detail.append(qNode('small','Только подтверждённые бесплатные модели. Без изменения кода, личности или разрешений.'));sec.append(detail);
    }
    if(data.outcomes){
      const section=qSection(root,'Уроки из результатов');section.classList.add('queen-wide');
      if(!data.outcomes.length)section.append(qNode('small','После совета напиши, сработал ли он. Один ответ модели сам по себе уроком не считается.'));
      for(const row of data.outcomes){
        const fold=qNode('details','','queen-fold');
        const status=row.revoked?'Отменён':row.verdict==='helped'?'Помогло':'Не сработало';
        fold.append(qNode('summary',status+' · '+row.task));
        qLine(fold,'Совет № '+row.advice_id,row.advice);
        qLine(fold,'Твой отзыв № '+row.feedback_id,row.feedback);
        if(!row.revoked){
          const undo=qNode('button','Отменить урок') as HTMLButtonElement;undo.type='button';
          undo.onclick=async()=>{undo.disabled=true;try{await api('personality/outcomes/revoke',{feedback_id:row.feedback_id});await loadQueen(true);}catch(e){notice(e,'queen-status');undo.disabled=false;}};
          fold.append(undo);
        }
        section.append(fold);
      }
    }
    if(data.intelligence){
      const d=data.intelligence,sec=qSection(root,'Развитие разума');sec.classList.add('queen-wide');
      const cards=qNode('div','','queen-vitals');
      const checks=(d.checks||[]).filter((r:any)=>r.status==='done'),last=checks[checks.length-1];
      for(const [name,value] of [['Одобрено решений',d.cases.approved||0],['Замечания к решениям',d.cases.rejected||0],['Контрольные задачи',last?last.score+'/'+last.total:'—'],['Наблюдений по дням',d.daily.length]]){
        const item=qNode('div','','queen-vital');item.append(qNode('span',String(name),'queen-vital-label'),qNode('strong',String(value)));cards.append(item);
      }sec.append(cards);
      const chart=qSection(sec,'Динамика памяти');
      if(d.daily.length){
        for(const [name,key] of [['Записи','memories'],['Связи','links'],['Противоречия','conflicts']]){
          qLine(chart,name,d.daily[d.daily.length-1][key]);qSpark(chart,d.daily.map((r:any)=>r[key]));
        }
      }else chart.append(qNode('small','Ожидание первого локального снимка.'));
      if(last){const group=checks.filter((r:any)=>r.model===last.model&&r.suite===last.suite&&r.variant===last.variant&&r.signature===last.signature);const perf=qSection(sec,'Контрольные результаты одной модели');qLine(perf,last.model,last.score+'/'+last.total);qSpark(perf,group.map((r:any)=>r.score));perf.append(qNode('small',(last.variant==='adapted'?'С адаптивными правилами':'Базовая проверка')+' · '+group.length+' наблюдений'));}
      qFold(sec,'Контрольные задачи и опыт',body=>{
        for(const r of d.checks||[])qLine(body,new Date(r.started*1000).toLocaleDateString('ru-RU'),r.model+' · '+(r.variant==='adapted'?'адаптация':'база')+' · '+(r.status==='done'?r.score+'/'+r.total:r.status));
        body.append(qNode('small','Синтетические задания проверяют конкретную бесплатную модель, не измеряют IQ и не доказывают рост личности. Одобрение решений — обратная связь пользователя.'));
      });
    }
    if(data.soul){
      const d=data.soul,sec=qSection(root,'Royal Soul · Характер и сцена');sec.classList.add('queen-wide');
      const labels:Record<string,string>={joy:'Радость',playful:'Игривость',composed:'Достоинство',calm:'Спокойствие',thoughtful:'Задумчивость',curious:'Любопытство',serious:'Серьёзность',attentive:'Внимательность',fiction:'Художественная сцена',creative:'Творчество',work:'Работа',dialogue:'Беседа'};
      qLine(sec,'Состояние персонажа',labels[d.scene.mood]||d.scene.mood);qLine(sec,'Воображаемая сцена',d.scene.active?(d.scene.pose||'Продолжается'):'Не активна');
      if(d.scene.active&&d.scene.gesture)qLine(sec,'Последний жест',d.scene.gesture);
      for(const [key,value] of Object.entries(d.domains||{}))qLine(sec,labels[key]||key,value);
      if(d.daily.length){const chart=qSection(sec,'Динамика наблюдений');qSpark(chart,d.daily.map((r:any)=>r.total));qLine(chart,'Подтверждённые жесты',d.daily.reduce((n:number,r:any)=>n+r.gestures,0));qSpark(chart,d.daily.map((r:any)=>r.gestures));}
      qFold(sec,'История реакций и канон',body=>{for(const r of d.moods||[])qLine(body,labels[r.name]||r.name,r.total);qLine(body,'Отпечаток канона',d.identity);for(const r of d.model_quality||[])qLine(body,r.model||'Без модели',r.drift+' сбоев / '+r.total+' наблюдений');body.append(qNode('small','Состояния художественного персонажа и счётчики наблюдений; не измерение сознания.'));});
    }
    qFold(root,'Характер и ядро',body=>{for(const [k,v] of Object.entries(data.traits||{}))qMeter(body,queenTraits[k]||k,v);body.append(qNode('small','Заданные параметры образа, не психологические измерения.'));});
    qFold(root,'Подробности развития',body=>qEvolution(body,data.analytics));
    qFold(root,'История развития',body=>{qBond(body,data.bond);const s=qSection(body,'Версии ядра');for(const v of data.versions||[])qLine(s,v.version,v.created);const r=qSection(body,'Рефлексия выбранной роли');for(const [k,v] of Object.entries(data.reflection||{}))qLine(r,({observed:'Событий',completed:'Ответов',errors:'Ошибок',stopped:'Остановлено',address_present:'С обращением',mean_elapsed_ms:'Среднее время (мс)'} as Record<string,string>)[k]||k,v);});
  }else if(queenTab==='dialogue'){
    const config=data.dialogue.settings as Record<string,string>,s=qSection(root,'Манера общения');s.classList.add('queen-wide');
    s.append(qNode('p','Королева учитывает ситуацию, историю и ваши предпочтения. Ядро личности остаётся постоянным.'));
    const presets=[['Автоматически',{adaptation:'auto',length:'auto',complexity:'auto',humor:'balanced',warmth:'balanced'}],['Рабочая',{adaptation:'auto',length:'short',complexity:'technical',humor:'off',warmth:'reserved'}],['Дружеская',{adaptation:'auto',length:'auto',complexity:'auto',humor:'playful',warmth:'warm'}]] as [string,Record<string,string>][];
    const grid=qNode('div','','queen-presets');for(const [label,settings] of presets){const b=qNode('button',label) as HTMLButtonElement;b.type='button';b.setAttribute('aria-pressed',String(Object.entries(settings).every(([k,v])=>config[k]===v)));b.onclick=()=>void saveQueenStyle({settings});grid.append(b);}s.append(grid,qNode('p',queenPreview(config),'queen-preview'),qNode('small','Локальный пример, не ответ модели.'));
    qFold(root,'Точные настройки',body=>{for(const [key,field] of Object.entries(queenFields)){const label=qNode('label','','queen-setting');const select=document.createElement('select');select.setAttribute('aria-label',field.label);for(const [value,name] of field.options){const op=document.createElement('option');op.value=value;op.textContent=name;select.append(op);}select.value=config[key];select.onchange=()=>void saveQueenStyle({settings:{[key]:select.value}});label.append(qNode('span',field.label),select);body.append(label);}const reset=qNode('button','Восстановить стиль') as HTMLButtonElement;reset.type='button';reset.onclick=()=>void saveQueenStyle({reset:true});body.append(reset);});
    qFold(root,'Речевые привычки',d=>{qLine(d,'Повторяющиеся вступления',data.dialogue.stats.repeated_openings);qLine(d,'Сохранённые шутки',data.dialogue.stats.remembered_jokes);for(const phrase of data.dialogue.stats.repeated_phrases)d.append(qNode('p',phrase));});
  }else if(queenTab==='memory'){
    if(data.preferences)skillMemory(root,data);
    const s=qSection(root,'Память');qLine(s,'Записей долговременной памяти',data.memory_count||0);qLine(s,'Активные структурированные сведения',data.counts?.active||0);if(data.graph)qMemoryGraph(s,data.graph);
    qBond(root,data.bond,true);
    qFold(root,'Цели, проекты и задачи',body=>{if(!data.goals?.length)body.append(qNode('p','Пока нет сохранённых целей.'));for(const r of data.goals||[])qFact(body,r);});
    qFold(root,'Структурированные сведения',body=>{if(!data.facts?.length)body.append(qNode('p','Пока нет сведений.'));for(const r of data.facts||[])qFact(body,r);});
    qFold(root,'Недавние записи памяти',body=>{for(const r of data.memories||[])body.append(qNode('p',r.content,'queen-fact'),qNode('small',r.created));});
  }else if(queenTab==='tools'){
    qRoles(root,data.agent_data||{},'agent');qRoles(root,data.skill_data||{},'skill');
  }
  for(const fold of root.querySelectorAll<HTMLDetailsElement>('.queen-fold'))if(openFolds.has(fold.querySelector('summary')?.textContent))fold.open=true;
  root.scrollTop=scroll;
}
let queenPending=0;
async function loadQueen(force=false,silent=false){
  const dialog=el<HTMLDialogElement>('queen-dialog');if(!dialog.open)return;
  const id=++queenRequest,tab=queenTab;queenPending++;if(!silent)el('queen-status').textContent='Загрузка…';
  try{
    const data=await api<QueenData>('personality/panel',{tab,agent:el<HTMLSelectElement>('agent-select').value,skill:el<HTMLSelectElement>('skill-select').value,days:Number(el<HTMLSelectElement>('queen-period').value),known:force?'':queenRevision});
    if(id!==queenRequest||!dialog.open)return;
    el('queen-status').classList.remove('queen-error');
    if(data.unchanged){el('queen-status').textContent=el<HTMLInputElement>('queen-auto').checked?'Автообновление':'Вручную';return;}
    queenRevision=data.revision||'';
    const key=tab+queenRevision;queenData=data;el('queen-name').textContent=data.name;
    if(force||key!==queenRenderKey||!el('queen-content').childElementCount){renderQueen(data);queenRenderKey=key;}
    el('queen-status').textContent=el<HTMLInputElement>('queen-auto').checked?'Автообновление':'Вручную';
    el('queen-period-caption').textContent=data.dashboard?data.dashboard.days+' дней':'';
    dialog.dataset.mood=data.state.mood;el('queen-toggle').dataset.mood=data.state.mood;
  }catch(e){if(id===queenRequest&&dialog.open)notice(e,'queen-status');}finally{queenPending--;}
}
async function saveQueenStyle(body:unknown){
  if(queenSaving)return;queenSaving=true;
  const dialog=el<HTMLDialogElement>('queen-dialog');
  for(const control of el('queen-content').querySelectorAll<HTMLButtonElement|HTMLSelectElement>('button,select'))control.disabled=true;
  el('queen-status').textContent='Сохранение…';
  try{await api('personality/style',body);if(dialog.open)await loadQueen(true);}
  catch(e){if(dialog.open){if(queenData)renderQueen(queenData);notice(e,'queen-status');}}
  finally{queenSaving=false;if(dialog.open)for(const control of el('queen-content').querySelectorAll<HTMLButtonElement|HTMLSelectElement>('button,select'))control.disabled=false;}
}
function setupQueen(){
  const dialog=el<HTMLDialogElement>('queen-dialog'),toggle=el('queen-toggle'),full=el('queen-full');
  const auto=el<HTMLInputElement>('queen-auto'),period=el<HTMLSelectElement>('queen-period');
  try{auto.checked=localStorage.getItem('tenamiyora-queen-auto')!=='0';const saved=localStorage.getItem('tenamiyora-queen-period');if(saved&&['0','7','30','90'].includes(saved))period.value=saved;}catch{}
  const periodBar=qNode('div','','crown-switch crown-periods');
  el('queen-period-caption').before(periodBar);
  const syncPeriod=()=>{for(const b of periodBar.children)b.setAttribute('aria-pressed',String(b.getAttribute('data-days')===period.value));};
  for(const days of ['0','7','30','90']){
    const b=qNode('button',days==='0'?'Авто':days+' дн.') as HTMLButtonElement;
    b.type='button';b.dataset.days=days;
    b.onclick=()=>{if(period.disabled||queenSaving)return;period.value=days;period.dispatchEvent(new Event('change'));};
    periodBar.append(b);
  }
  syncPeriod();
  let liveTimer=0;
  function stopLive(){clearTimeout(liveTimer);liveTimer=0;}
  function scheduleLive(){stopLive();if(!dialog.open||document.hidden||!auto.checked)return;liveTimer=window.setTimeout(async()=>{if(dialog.open&&!document.hidden&&auto.checked&&!queenSaving&&!queenPending&&['overview','tools'].includes(queenTab)&&!el('queen-content').contains(document.activeElement)&&!el('queen-content').querySelector('details[open]'))await loadQueen(false,true);scheduleLive();},6000);}
  auto.onchange=()=>{el('queen-status').textContent=auto.checked?'Автообновление':'Вручную';try{localStorage.setItem('tenamiyora-queen-auto',auto.checked?'1':'0');}catch{}scheduleLive();};
  period.onchange=()=>{syncPeriod();try{localStorage.setItem('tenamiyora-queen-period',period.value);}catch{}if(!queenSaving){queenRevision='';void loadQueen();}};
  document.addEventListener('visibilitychange',scheduleLive);
  let geometry={w:980,h:810,x:0,y:0},maximized=false;
  try{const saved=JSON.parse(localStorage.getItem('tenamiyora-queen-window')||'null');if(saved&&['w','h','x','y'].every(k=>typeof saved[k]==='number'&&Number.isFinite(saved[k])))geometry=saved;}catch{}
  function apply(save=false){
    const vw=window.innerWidth,vh=window.innerHeight;
    const w=maximized?vw-20:Math.min(vw-20,Math.max(320,geometry.w)),h=maximized?vh-20:Math.min(vh-20,Math.max(300,geometry.h));
    const x=maximized?0:Math.min(Math.max(0,(vw-w)/2-10),Math.max(-Math.max(0,(vw-w)/2-10),geometry.x));
    const y=maximized?0:Math.min(Math.max(0,(vh-h)/2-10),Math.max(-Math.max(0,(vh-h)/2-10),geometry.y));
    dialog.style.width=w+'px';dialog.style.height=h+'px';dialog.style.setProperty('--queen-x',x+'px');dialog.style.setProperty('--queen-y',y+'px');
    if(save)try{localStorage.setItem('tenamiyora-queen-window',JSON.stringify(geometry));}catch{}
  }
  toggle.onclick=()=>{if(dialog.open)return;dialog.showModal();toggle.setAttribute('aria-expanded','true');queenRenderKey='';queenRevision='';queenData=null;el('queen-content').replaceChildren();apply();void loadQueen();scheduleLive();};
  el('queen-close').onclick=()=>dialog.close();
  dialog.addEventListener('close',()=>{stopLive();queenRequest++;toggle.setAttribute('aria-expanded','false');el('chat-tools-toggle').focus({preventScroll:true});});
  dialog.addEventListener('click',e=>{if(e.target===dialog){const r=dialog.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)dialog.close();}});
  el('queen-center').onclick=()=>{geometry.x=0;geometry.y=0;apply(true);};
  full.onclick=()=>{maximized=!maximized;full.setAttribute('aria-pressed',String(maximized));apply();};
  el('queen-refresh').onclick=()=>{if(!queenSaving)void loadQueen();};
  for(const button of dialog.querySelectorAll<HTMLButtonElement>('[data-queen-tab]'))button.onclick=()=>{
    if(queenSaving)return;queenTab=button.dataset.queenTab!;queenRevision='';period.disabled=!['overview','tools'].includes(queenTab);periodBar.hidden=period.disabled;for(const b of dialog.querySelectorAll('[data-queen-tab]'))b.setAttribute('aria-pressed',String(b===button));el('queen-content').replaceChildren();el('queen-content').scrollTop=0;queenData=null;void loadQueen();
  };
  window.addEventListener('resize',()=>{if(dialog.open)apply();},{passive:true});
  for(const [id,kind] of [['queen-drag','move'],['queen-resize','resize']]){
    const handle=el(id);let drag:{x:number;y:number;g:typeof geometry}|null=null,frame=0,lastX=0,lastY=0;
    function flush(){frame=0;if(!drag)return;const dx=lastX-drag.x,dy=lastY-drag.y;geometry=kind==='move'?{...drag.g,x:drag.g.x+dx,y:drag.g.y+dy}:{...drag.g,w:Math.min(innerWidth-20,Math.max(320,drag.g.w+dx)),h:Math.min(innerHeight-20,Math.max(300,drag.g.h+dy))};apply();}
    handle.addEventListener('pointerdown',e=>{if(maximized||e.button!==0||(e.target as Element).closest('button'))return;const r=dialog.getBoundingClientRect();geometry={w:r.width,h:r.height,x:r.left+r.width/2-innerWidth/2,y:r.top+r.height/2-innerHeight/2};e.preventDefault();handle.setPointerCapture(e.pointerId);drag={x:e.clientX,y:e.clientY,g:{...geometry}};lastX=e.clientX;lastY=e.clientY;});
    handle.addEventListener('pointermove',e=>{if(!drag)return;lastX=e.clientX;lastY=e.clientY;if(!frame)frame=requestAnimationFrame(flush);});
    function end(){if(!drag)return;if(frame)cancelAnimationFrame(frame);flush();drag=null;apply(true);}
    for(const name of ['pointerup','pointercancel','lostpointercapture'])handle.addEventListener(name,end);
  }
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
  const names=['attach','skill','agent'];
  const tools=el('chat-tools'),toolsToggle=el('chat-tools-toggle'),soulToggle=el('soul-toggle');
  function closeMenus(except=''){for(const name of names){const open=name===except;el(name+'-menu').hidden=!open;el(name+'-toggle').setAttribute('aria-expanded',String(open));}}
  function setTools(open:boolean,restore=false){
    tools.hidden=!open;toolsToggle.setAttribute('aria-expanded',String(open));
    if(!open){closeMenus();if(restore)toolsToggle.focus({preventScroll:true});}
  }
  toolsToggle.onclick=()=>setTools(tools.hidden);
  function setSoul(open:boolean){
    document.body.classList.toggle('soul-expanded',open);
    soulToggle.setAttribute('aria-expanded',String(open));
    soulToggle.setAttribute('aria-label',open?'Свернуть ядро':'Показать ядро');
  }
  soulToggle.onclick=()=>setSoul(!document.body.classList.contains('soul-expanded'));
  for(const name of names)el(name+'-toggle').onclick=()=>closeMenus(el(name+'-menu').hidden?name:'');
  setupQueen();
  el('queen-toggle').addEventListener('click',()=>setTools(false));
  el('chat-cloud').onclick=()=>{setTools(false,true);el('open-cloud').click();};
  el('chat-update').onclick=()=>{setTools(false,true);el('open-update').click();};
  el('voice').addEventListener('click',()=>setTools(false,true));
  document.addEventListener('click',event=>{if(!(event.target as Element).closest('.composer-tools'))setTools(false);});
  document.addEventListener('keydown',event=>{
    if(event.key==='Escape'&&!tools.hidden){setTools(false,true);event.preventDefault();}
  });
  const file=el<HTMLInputElement>('attach-input');
  el('cleanup-files').onclick=async()=>{
    setTools(false,true);
    if(uploading||sending||pending||active)return;
    if(!confirm('Удалить из локальной базы отправленные вложения и файлы черновиков старше суток, включая другие вкладки? Файлы текущего черновика и текст переписки сохранятся.'))return;
    uploading=true;syncSend();
    try{
      const data=await api<{removed:number}>('composer/cleanup',{confirm:true,attachments:attachments.map(a=>a.id)});
      notice('Удалено файлов: '+data.removed);
    }catch(error){notice(error);}
    finally{uploading=false;syncSend();}
  };
  for(const button of el('attach-menu').querySelectorAll<HTMLButtonElement>('button[data-kind]'))button.onclick=()=>{file.accept=accepts[button.dataset.kind||'document'];setTools(false,true);file.click();};
  file.onchange=()=>void addFiles(Array.from(file.files||[]));
  for(const name of ['skill','agent'])el<HTMLSelectElement>(name+'-select').onchange=()=>{const selected=el<HTMLSelectElement>(name+'-select').value;el(name+'-toggle').classList.toggle('selected',!!selected);setTools(false);prompt.focus({preventScroll:true});};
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
  const reminder=qNode('aside');reminder.id='skill-reminder';reminder.hidden=true;reminder.setAttribute('role','status');el('chat-form').before(reminder);
  await refresh(true);showPending();
  el('edit-pending').onclick=()=>void editPending();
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
    el('update-info').textContent='Проверка актуальной версии…';
    notice('Проверка GitHub…','update-notice');
    try{
    const result=await api<{commit:string;message:string;available:boolean;changed:number}>('update/check',{});
    el('update-info').textContent=result.available?'Обновление '+result.commit.slice(0,8)+' · файлов: '+result.changed+' · '+result.message:'Проект актуален · '+result.commit.slice(0,8);
    pendingCommit=result.available?result.commit:'';
    installButton.disabled=!pendingCommit;
    notice('','update-notice');
    }catch(error){el('update-info').textContent='Не удалось проверить актуальность проекта';throw error;}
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
