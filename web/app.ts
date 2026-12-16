type Message = {role:string;content:string};
type Memory = {id:number;content:string};
type State = {update_result:string;configured:boolean;model:string;messages:Message[];memories:Memory[];counts:{messages:number;memories:number}};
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
async function refresh(){
  current=await api<State>('state');
  el('open-cloud').classList.toggle('configured',current.configured);
  draw(current.counts.messages+current.counts.memories);
  const messages=el('messages');messages.replaceChildren();
  for(const m of current.messages){
    const row=document.createElement('div');row.className='msg '+(m.role==='user'?'user':'assistant');
    row.setAttribute('aria-label',m.role==='user'?'Вы':'Tenamiyora');
    const text=document.createElement('div');text.textContent=m.content;row.append(text);messages.append(row);
  }
  messages.scrollTop=messages.scrollHeight;
}
const dialog=el<HTMLDialogElement>('dialog'), key=el<HTMLInputElement>('key'), model=el<HTMLSelectElement>('model');
let cloudBusy=false;
let keyTimer:ReturnType<typeof setTimeout>|undefined;
let loadedModels:string[]=[];
let savedModel='';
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
  cloudBusy=true;key.disabled=true;model.disabled=true;
  notice('Загрузка моделей…','settings-notice');
  try{
    const result=await api<{models:string[];model:string}>('cloud/connect',newKey===undefined?{}:{api_key:newKey});
    savedModel=result.model;
    if(newKey!==undefined)key.value='';
    key.placeholder='Ключ сохранён · вставьте новый для замены';
    el('open-cloud').classList.add('configured');
    renderModels(result.models,savedModel);
    notice(result.models.length?'Доступно моделей: '+result.models.length:'Нет доступных моделей','settings-notice');
  }catch(error){
    notice(error,'settings-notice');
    if(newKey!==undefined)key.focus();
  }finally{
    cloudBusy=false;key.disabled=false;model.disabled=!loadedModels.length;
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
      renderModels([],'');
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
    busy=true;installButton.disabled=true;checkButton.disabled=true;
    el<HTMLButtonElement>('send').disabled=true;
    notice('Скачивание и проверка файлов…','update-notice');
    try{
      const result=await api<{message:string}>('update/install',{commit:pendingCommit});
      notice(result.message+' Откроется новое окно браузера.','update-notice');
      pendingCommit='';
    }catch(error){
      notice(error,'update-notice');
      busy=false;checkButton.disabled=false;installButton.disabled=!pendingCommit;el<HTMLButtonElement>('send').disabled=false;
    }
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
  el<HTMLFormElement>('chat-form').onsubmit=e=>{e.preventDefault();if(busy)return;const input=el<HTMLTextAreaElement>('prompt');void guarded(el('send'),async()=>{
    notice('Запрос к Cloud.ru…');
    await api('chat',{content:input.value,allow_cloud:true});input.value='';notice('');await refresh();
  });};
}
start().catch(e=>notice(e));
