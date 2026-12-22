(() => {
'use strict';
const $ = id => document.getElementById(id);
const dialog = document.querySelector('dialog'), form = dialog.querySelector('form');
const field = key => form.elements.namedItem(key);
let showAll=false;
const more=$('schedule-more');
more.onclick=()=>{showAll=!showAll;draw();$('schedule').scrollTop=0;};
function schedulePage(future){
  if(future.length<=5)showAll=false;
  more.hidden=future.length<=5;
  more.setAttribute('aria-expanded',String(showAll));
  more.textContent=showAll?'Show less':`Show all (${future.length})`;
  return showAll?future:future.slice(0,5);
}
let editing, filter='All', state, version=0, busy=false;
function displayText(text){return String(text).replace(/[\u2013\u2014]/g,'-');}
function el(tag, text='', cls='') {
  const node=document.createElement(tag); node.textContent=displayText(text); node.className=cls; return node;
}
const stamp = t => new Date(t+28800000).toISOString().slice(0,10);
const fmt = t => new Date(t).toLocaleDateString('en-GB',{timeZone:'Asia/Singapore',weekday:'short',day:'numeric',month:'short',year:'numeric'});
const sgtTime=new Intl.DateTimeFormat('en-US',{timeZone:'Asia/Singapore',hour:'numeric',minute:'2-digit',hour12:true});
function updateClock(){
  const now=Date.now();
  const text=fmt(now)+' · '+sgtTime.format(now).replace(/\s+/g,' ')+' SGT';
  if($('today').textContent!==text)$('today').textContent=text;
}
updateClock();
setInterval(updateClock,1000);
document.addEventListener('visibilitychange',updateClock);
const start = r => Date.parse(`${r.session_date}T${r.start_time}:00+08:00`);
const finish = r => Date.parse(`${r.session_date}T${r.end_time}:00+08:00`);
function countdown(t, now) {
  const minutes=Math.ceil(Math.abs(t-now)/60000), h=Math.floor(minutes/60), d=Math.floor(h/24);
  const span=d ? `${d}d ${h%24}h` : h ? `${h}h ${minutes%60}m` : `${minutes}m`;
  if(t<=now) return 'Overdue by '+span;
  if(stamp(t)===stamp(now+86400000))return 'Due tomorrow '+new Date(t+28800000).toISOString().slice(11,16);
  return 'Due in '+span;
}
async function api(kind,method='GET',id=null,data) {
  const response=await fetch('/api/'+kind+(id===null?'':'/'+id),{method,headers:{'Content-Type':'application/json','X-AcadNode':'planner'},body:JSON.stringify(data),cache:'no-store'});
  const result=await response.json().catch(()=>null);
  if(!response.ok||!result)throw Error(result?.error||'Could not reach the planner. Check your connection.');
  return result;
}
function notice(msg='') { $('alert').hidden=!msg; $('alert').textContent=displayText(msg); }
function seminarLabel(r){
  const group=r.title.match(/\bT\d+\b/i), session=r.title.match(/\bSeminar\s+\d+\b/i);
  if(!session)return {title:r.title,course:''};
  const title=[group?.[0],session[0]].filter(Boolean).join(' ');
  const course=r.module_code.toUpperCase()==='GSP110'?'Personal Financial Planning':
    r.title.replace(/\bT\d+\b|\bSeminar\s+\d+\b|\(Learnova\)/gi,'').replace(/^[\s·:\u2013\u2014-]+|[\s·:\u2013\u2014-]+$/g,'');
  return {title,course};
}
function eventBody(r,task,summary,now) {
  const box=el('div'), meta=el('div','','actions');
  meta.append(el('b',r.module_code,'code'),el('span',task?r.category:r.mode.toUpperCase(),r.mode==='campus'?'badge green':'badge'));
  const compact=!task&&!summary;
  const label=task?null:seminarLabel(r);
  if(!task){
    meta.className='session-top';
    const title=el('h3');
    title.append(meta.firstElementChild, ' · '+displayText(label.title));
    meta.prepend(title);box.append(meta);
    if(summary && label.course){
      const full=r.module_code.toUpperCase()==='GSP110'?'Introduction to Personal Financial Planning':label.course;
      const platform=/Learnova/i.test(r.title)?' · Learnova':'';
      box.append(el('p',full+platform,'course-sub'));
    }
  }else box.append(meta,el('h3',r.title));
  if(task){
    const due=Date.parse(r.due_at);
    box.append(el('p',`${fmt(due)} · ${r.due_at.slice(11,16)}${r.weight_pct==null?'':' · '+r.weight_pct+'%'}`));
    if(r.status==='pending'){
      box.className=due<=now?'late':due-now<=72*3600000?'soon':'';
      box.append(el('span',countdown(due,now),'badge count'));
    } else box.append(el('span','Completed','badge green'));
    if(!summary&&r.notes)box.append(el('p',r.notes,'notes'));
  } else {
    const when=el('p',`${compact&&label.course?label.course+' · ':''}${fmt(start(r))} · ${r.start_time} - ${r.end_time}`);
    const actions=el('div','',compact?'session-bottom':'actions');
    if(compact)actions.append(when);else box.append(when);
    if(r.mode==='campus')actions.append(el('span','Room · '+r.location_or_url,'badge green'));
    else if(!r.location_or_url){if(summary)actions.append(el('span','Zoom link pending','badge'));}
    else {
      const link=el('a','Join Zoom',summary?'primary':'badge');link.href=r.location_or_url;link.target='_blank';link.rel='noopener noreferrer';actions.append(link);
      if(r.passcode){const copy=el('button','Copy passcode');copy.onclick=async()=>{try{await navigator.clipboard.writeText(r.passcode);copy.textContent='Copied';}catch{copy.textContent='Passcode: '+r.passcode;}};actions.append(copy);}
    }
    box.append(actions);
  }
  return box;
}
function row(r,task,now){
  const body=eventBody(r,task,false,now), line=el('article','','row '+body.className);
  if(task){body.classList.remove('soon');const check=el('input');check.type='checkbox';check.checked=r.status==='done';check.setAttribute('aria-label','Completed: '+displayText(r.title));
    check.onchange=async()=>{check.disabled=true;try{await api('deadlines','PATCH',r.id,{status:check.checked?'done':'pending'});await refresh();}catch(e){check.checked=!check.checked;notice(e.message);}finally{check.disabled=false;}};line.append(check);}
  const edit=el('button','Edit');edit.setAttribute('aria-label','Edit '+displayText(r.title));edit.onclick=()=>openEditor(task?'deadlines':'classes',r);
  if(task)line.append(body,edit);
  else {body.firstElementChild.append(edit);line.append(body);}
  return line;
}
function emptyTasks(){
  const box=el('div','','task-empty');
  const message={Completed:'No completed items yet.',Assignments:'No upcoming assignments.',Quizzes:'No upcoming quizzes.'};
  const add=el('button','+ Add Deadline');
  add.onclick=()=>openEditor('deadlines');
  box.append(el('p',message[filter]||'All caught up. No upcoming TMAs or quizzes.'),add);
  return box;
}
function draw(){
  if(!state)return;
  const [tasks,classes]=state, now=Date.now();
  const pending=tasks.filter(r=>r.status==='pending');
  const future=classes.filter(r=>finish(r)>now), next=future[0];
  $('next').replaceChildren(next?eventBody(next,false,true,now):el('p','No upcoming classes added.'));
  const selected=filter==='Completed'?tasks.filter(r=>r.status==='done'):pending.filter(r=>filter==='All'||(filter==='Quizzes')===(r.category==='QUIZ'));
  $('tasks').replaceChildren(...(selected.length?selected.map(r=>row(r,true,now)):[emptyTasks()]));
  const shown=schedulePage(future);
  $('schedule').replaceChildren(...(shown.length?shown.map(r=>row(r,false,now)):[el('p','Add your next class to see it here.')]));
}
async function refresh(){
  const token=++version;
  try{const rows=await Promise.all(['deadlines','classes'].map(k=>api(k)));if(token!==version)return;
    state=rows;notice();draw();
  }catch(e){if(token!==version)return;notice('Planner could not refresh. '+e.message);if(!state)for(const k of ['next','tasks','schedule'])$(k).textContent='Unavailable';}
}
$('filters').onclick=e=>{if(!e.target.matches('button'))return;filter=e.target.textContent;
  for(const btn of $('filters').children)btn.setAttribute('aria-pressed',String(btn===e.target));draw();};
function configure(){
  const task=$('kind').value==='deadlines', zoom=field('mode').value==='zoom';
  $('classes').disabled=$('classes').hidden=task;$('deadlines').disabled=$('deadlines').hidden=!task;
  $('pin').hidden=field('passcode').disabled=!zoom;$('where').textContent=zoom?'Zoom link (https)':'Campus room';
  field('location_or_url').required=!zoom;
  field('location_or_url').type=zoom?'url':'text';
  $('heading').textContent=(editing?'Edit ':'Add ')+(task?'deadline':'class');
}
function openEditor(kind,r=null){
  form.reset();editing=r;$('kind').value=kind;$('kind').disabled=!!r;$('delete').hidden=!r;$('problem').textContent='';
  if(r)for(const [key,v] of Object.entries(r))if(key!=='id'&&field(key))field(key).value=key==='due_at'?v.slice(0,19):v??'';
  configure();dialog.showModal();
}
$('kind').onchange=configure;field('mode').onchange=()=>{field('location_or_url').value='';field('passcode').value='';configure();};
$('add').onclick=()=>openEditor('deadlines');$('close').onclick=()=>dialog.close();dialog.oncancel=e=>{if(busy)e.preventDefault();};
dialog.onclose=()=>{form.reset();editing=null;};
async function save(remove){
  if(busy)return;
  const data=Object.fromEntries(new FormData(form));
  if('weight_pct' in data)data.weight_pct=data.weight_pct===''?null:Number(data.weight_pct);
  busy=$('close').disabled=$('delete').disabled=$('save').disabled=true;
  try{await api($('kind').value,remove?'DELETE':editing?'PATCH':'POST',editing?.id??null,remove?undefined:data);
    dialog.close();filter='All';$('filters').firstElementChild.click();await refresh();
  }catch(e){$('problem').textContent=displayText(e.message);}finally{busy=$('close').disabled=$('delete').disabled=$('save').disabled=false;}
}
form.onsubmit=e=>{e.preventDefault();save(false);};$('delete').onclick=()=>{if(confirm('Delete this item?'))save(true);};
refresh();setInterval(()=>{if(!dialog.open&&!document.hidden)refresh();},30000);
window.addEventListener('focus',()=>{if(!dialog.open)refresh();});
})();
