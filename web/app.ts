type Message = {role:string;content:string};
type Memory = {id:number;content:string};
type State = {configured:boolean;model:string;messages:Message[];memories:Memory[];counts:{messages:number;memories:number}};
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
  el('status').textContent=current.configured?'Cloud.ru · ключ сохранён':'Локальный режим';
  el('counts').textContent='Сообщений: '+current.counts.messages+' · Записей: '+current.counts.memories;
  draw(current.counts.messages+current.counts.memories);
  const messages=el('messages');messages.replaceChildren();
  for(const m of current.messages){
    const row=document.createElement('div');row.className='msg '+(m.role==='user'?'user':'assistant');
    const label=document.createElement('small');label.textContent=m.role==='user'?'Вы':'Tenamiyora';
    const text=document.createElement('div');text.textContent=m.content;row.append(label,text);messages.append(row);
  }
  messages.scrollTop=messages.scrollHeight;
  const notes=el('memories');notes.replaceChildren();
  for(const m of current.memories){const row=document.createElement('div');row.className='note';row.textContent=m.content;notes.append(row);}
}
const dialog=el<HTMLDialogElement>('dialog'), key=el<HTMLInputElement>('key'), model=el<HTMLInputElement>('model');
async function settings(load:boolean){
  const body:Record<string,string>={model:model.value};
  if(key.value.trim())body.api_key=key.value;
  await api('settings',body);key.value='';await refresh();
  if(load){
    const result=await api<{models:string[]}>('models',{});
    const list=el('models');list.replaceChildren();
    for(const id of result.models){const option=document.createElement('option');option.value=id;list.append(option);}
    notice('Моделей: '+result.models.length,'settings-notice');
  }else dialog.close();
}
async function guarded(button:HTMLButtonElement,action:()=>Promise<void>,target='notice'){
  button.disabled=true;notice('',target);
  try{await action();}catch(e){notice(e,target);}finally{button.disabled=false;}
}
async function start(){
  token=(await api<{token:string}>('session')).token;
  await refresh();
  el('settings').onclick=()=>{model.value=current.model;key.value='';notice('','settings-notice');dialog.showModal();};
  el('close').onclick=()=>dialog.close();
  el<HTMLButtonElement>('load').onclick=()=>void guarded(el('load'),()=>settings(true),'settings-notice');
  el<HTMLButtonElement>('clear-key').onclick=()=>void guarded(el('clear-key'),async()=>{await api('settings',{api_key:''});key.value='';await refresh();notice('Ключ удалён','settings-notice');},'settings-notice');
  el<HTMLFormElement>('settings-form').onsubmit=e=>{e.preventDefault();void guarded((e.submitter as HTMLButtonElement),()=>settings(false),'settings-notice');};
  el<HTMLFormElement>('memory-form').onsubmit=e=>{e.preventDefault();const input=el<HTMLTextAreaElement>('memory');void guarded(e.submitter as HTMLButtonElement,async()=>{await api('memory',{content:input.value});input.value='';await refresh();});};
  el<HTMLFormElement>('chat-form').onsubmit=e=>{e.preventDefault();const input=el<HTMLTextAreaElement>('prompt');void guarded(el('send'),async()=>{
    if(!el<HTMLInputElement>('allow').checked)throw new Error('Разрешите облачный запрос.');
    notice('Запрос к Cloud.ru…');
    await api('chat',{content:input.value,allow_cloud:true});input.value='';notice('');await refresh();
  });};
}
start().catch(e=>notice(e));
