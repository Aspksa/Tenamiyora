type Message = {id:number;role:string;content:string;status?:string;error?:string;request_id?:string};
type Memory = {id:number;content:string};
type State = {embedding_model:string;update_result:string;configured:boolean;model:string;messages:Message[];memories:Memory[];counts:{messages:number;memories:number}};
const el = <T extends HTMLElement = HTMLElement>(id:string):T => document.getElementById(id) as T;
let token = '';
let current:State;
async function api<T>(path:string, body?:unknown):Promise<T>{
  const response = await fetch('/api/'+path, {method:body===undefined?'GET':'POST',headers:{'X-Session':token,'Content-Type':'application/json'},...(body===undefined?{}:{body:JSON.stringify(body)})});
  const data = await response.json();
  if(!response.ok) throw new Error(data.error||'Ошибка запроса');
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
const messageCache=new Map<number,Message>();
const messageNodes=new Map<number,HTMLElement>();
let oldest=0, loadingOlder=false, moreHistory=true, sending=false, stateBusy=false;
let pending:{id:string;text:string}|null=null;
let updating=false,lastDraw=-1,lastPoll=0;
const messages=el('messages');
function renderMessage(m:Message){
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
  if(body.textContent!==m.content)body.textContent=m.content;
  const error=row.lastElementChild!;
  error.textContent=m.error||'';
  row.classList.toggle('generating',m.status==='running');
}
function syncSend(){
  el<HTMLButtonElement>('send').disabled=updating||sending||!!pending||[...messageCache.values()].some(m=>m.status==='running');
}
async function refresh(){
  if(stateBusy)return;
  stateBusy=true;
  try{
    current=await api<State>('state?compact=1');
    el('open-cloud').classList.toggle('configured',current.configured);
    const count=current.counts.messages+current.counts.memories;
    if(count!==lastDraw){draw(count);lastDraw=count;}
    const follow=messages.scrollHeight-messages.scrollTop-messages.clientHeight<100;
    for(const m of current.messages)renderMessage(m);
    if(!oldest&&current.messages.length){oldest=current.messages[0].id;moreHistory=current.messages.length>=40;}
    if(pending&&current.messages.some(m=>m.request_id===pending!.id)){pending=null;document.getElementById('optimistic')?.remove();}
    syncSend();
    if(follow)messages.scrollTop=messages.scrollHeight;
  }finally{stateBusy=false;}
}
async function loadOlder(){
  if(loadingOlder||!moreHistory||!oldest)return;
  loadingOlder=true;
  const height=messages.scrollHeight;
  try{
    const page=await api<{messages:Message[]}>('history',{before:oldest});
    for(const m of page.messages)renderMessage(m);
    if(page.messages.length)oldest=page.messages[0].id;
    moreHistory=page.messages.length>=40;
    messages.scrollTop+=messages.scrollHeight-height;
  }catch(error){notice(error);}finally{loadingOlder=false;}
}
async function submitChat(){
  if(sending||pending||[...messageCache.values()].some(m=>m.status==='running'))return;
  const input=el<HTMLTextAreaElement>('prompt'),text=input.value.trim();
  if(!text)return;
  const id=crypto.randomUUID().replaceAll('-','');
  pending={id,text};sending=true;syncSend();notice('');
  const row=document.createElement('div');row.className='msg user';row.id='optimistic';row.textContent=text;messages.append(row);
  input.value='';messages.scrollTop=messages.scrollHeight;
  try{
    await api('chat/start',{request_id:id,content:text,allow_cloud:true});
    await refresh();
  }catch(error){
    // Reconcile an ambiguous transport failure without replaying a paid request.
    try{await refresh();}catch{}
    if(pending){pending=null;row.remove();if(!input.value)input.value=text;notice(error);}
  }finally{sending=false;syncSend();}
}
const dialog=el<HTMLDialogElement>('dialog'), key=el<HTMLInputElement>('key'), model=el<HTMLSelectElement>('model');
let cloudBusy=false;
let keyTimer:ReturnType<typeof setTimeout>|undefined;
let loadedModels:string[]=[];
let savedModel='';
const embedding=el<HTMLSelectElement>('embedding-model');
let savedEmbedding='';
function renderEmbedding(ids:string[],selected:string){
  embedding.replaceChildren(new Option('Выключена · локальный поиск',''));
  for(const id of ids.filter(id=>/embed|bge|e5-/i.test(id)&&!/rerank|vl-embedding/i.test(id)))embedding.append(new Option(id,id));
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
async function loadCloud(newKey?:string){
  if(cloudBusy)return;
  cloudBusy=true;key.disabled=true;model.disabled=true;embedding.disabled=true;
  notice('Загрузка моделей…','settings-notice');
  try{
    const result=await api<{models:string[];model:string;embedding_model:string}>('cloud/connect',newKey===undefined?{}:{api_key:newKey});
    savedModel=result.model;savedEmbedding=result.embedding_model||'';
    renderEmbedding(result.models,savedEmbedding);
    if(newKey!==undefined)key.value='';
    key.placeholder='Ключ сохранён · вставьте новый для замены';
    el('open-cloud').classList.add('configured');
    renderModels(result.models.filter(id=>!/embed|rerank/i.test(id)),savedModel);
    notice(result.models.length?'Доступно моделей: '+result.models.length:'Нет доступных моделей','settings-notice');
  }catch(error){
    notice(error,'settings-notice');
    if(newKey!==undefined)key.focus();
  }finally{
    cloudBusy=false;key.disabled=false;model.disabled=!loadedModels.length;embedding.disabled=!loadedModels.length;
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
    const cfg=await api<{configured:boolean;model:string}>('cloud/status',{});
    savedModel=cfg.model;
    if(cfg.configured){
      key.placeholder='Ключ сохранён · вставьте новый для замены';
      if(!key.value.trim()&&!cloudBusy)await loadCloud();
    }else{
      renderModels([],'');renderEmbedding([],'');embedding.disabled=true;
      if(!key.value.trim())notice('Вставьте ключ для подключения','settings-notice');
    }
  }catch(error){notice(error,'settings-notice');}
}
async function guarded(button:HTMLButtonElement,action:()=>Promise<void>,target='notice'){
  button.disabled=true;notice('',target);
  try{await action();}catch(e){notice(e,target);}finally{button.disabled=false;}
}
async function start(){
  token=(await api<{token:string}>('session')).token;
  await refresh();
  const menu=el('toggle-menu');
  function setMenu(collapsed:boolean){document.body.classList.toggle('menu-collapsed',collapsed);menu.setAttribute('aria-expanded',String(!collapsed));menu.title=collapsed?'Развернуть меню':'Свернуть меню';menu.setAttribute('aria-label',menu.title);}
  setMenu(localStorage.getItem('tenamiyora-menu')==='1');
  menu.onclick=()=>{const collapsed=!document.body.classList.contains('menu-collapsed');setMenu(collapsed);localStorage.setItem('tenamiyora-menu',collapsed?'1':'0');};
  messages.addEventListener('scroll',()=>{if(messages.scrollTop<80)void loadOlder();});
  let disconnected=false;
  setInterval(async()=>{if(document.hidden)return;const now=Date.now();const active=sending||!!pending||[...messageCache.values()].some(m=>m.status==='running');if(!active&&!disconnected&&now-lastPoll<4000)return;lastPoll=now;try{await refresh();disconnected=false;}catch{disconnected=true;}},700);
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
  model.onchange=async()=>{
    if(cloudBusy||!model.value)return;
    const selected=model.value;
    model.disabled=true;key.disabled=true;cloudBusy=true;
    try{
      await api('settings',{model:selected});
      savedModel=selected;
      notice('Модель выбрана','settings-notice');
    }catch(error){
      model.value=savedModel;
      notice(error,'settings-notice');
    }finally{cloudBusy=false;model.disabled=!loadedModels.length;key.disabled=false;}
  };
  embedding.onchange=async()=>{
    if(cloudBusy)return;
    const selected=embedding.value;
    cloudBusy=true;embedding.disabled=true;key.disabled=true;model.disabled=true;
    try{await api('settings',{embedding_model:selected});savedEmbedding=selected;notice(selected?'Семантическая память включена':'Локальный поиск','settings-notice');}
    catch(error){embedding.value=savedEmbedding;notice(error,'settings-notice');}
    finally{cloudBusy=false;embedding.disabled=false;key.disabled=false;model.disabled=!loadedModels.length;}
  };
  el<HTMLFormElement>('chat-form').onsubmit=e=>{e.preventDefault();if(!busy)void submitChat();};
  el('prompt').addEventListener('keydown',e=>{const event=e as KeyboardEvent;if(event.key==='Enter'&&!event.shiftKey&&!event.isComposing){event.preventDefault();if(!busy)void submitChat();}});
}
start().catch(e=>notice(e));
