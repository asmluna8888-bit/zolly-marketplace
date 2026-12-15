
let records=[],view='business',loading=false;
const $=s=>document.querySelector(s);
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const labels={new:'New',awaiting_business:'Needs business response',offered:'Awaiting customer approval',confirmed:'Confirmed',in_progress:'In progress',completed:'Completed',cancelled:'Cancelled',declined:'Declined',unresponsive:'No response · Human review'};
const pretty=s=>labels[s]||s;
async function api(path,method='GET',body){
 const res=await fetch(path,{method,headers:{'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});
 const j=await res.json().catch(()=>({}));
 if(!res.ok)throw new Error(typeof j.detail==='string'?j.detail:'Request failed');
 return j;
}
function toast(t){const el=$('#toast');el.textContent=t;el.classList.add('visible');setTimeout(()=>el.classList.remove('visible'),3800)}
function switchView(which){view=which;for(const x of ['business','customer','activity']){$('#'+x).hidden=x!==which;$('#nav-'+x).classList.toggle('active',x===which)}
const titles={business:['Your business, without the busywork.','Your requests and exceptions, in one place.'],customer:['An easier way to request service.','Send a request and confirm changes without calling repeatedly.'],activity:['Every decision, on record.','See the event history and simulated outbound messages.']};
$('#screen-title').textContent=titles[which][0];$('#screen-subtitle').textContent=titles[which][1];render();
}
function render(){renderBusiness();renderCustomer();renderAudit()}
function renderBusiness(){
 const open=records.filter(x=>!['completed','declined','cancelled','unresponsive'].includes(x.status));
 const pending=records.filter(x=>x.status==='awaiting_business');
 const waiting=records.filter(x=>x.status==='offered');
 const active=records.filter(x=>['confirmed','in_progress'].includes(x.status));
 $('#stats').innerHTML=[['Total requests',records.length,'All test inquiries'],['Needs response',pending.length,'Business decision required'],['Awaiting customer',waiting.length,'Appointment offered'],['Scheduled / active',active.length,'Confirmed or started']].map(a=>'<article class="stat"><span class="quiet mini">'+a[0]+'</span><div class="num">'+a[1]+'</div><div class="sub">'+a[2]+'</div></article>').join('');
 $('#request-count').textContent=records.length+' requests';
 $('#queue').innerHTML=records.length?records.map(card).join(''):'<div class="empty"><h3>No requests yet</h3><p>Load the scenarios above or switch to Customer experience to submit a simulated request.</p></div>';
}
function card(r){
 const warning=r.urgency==='human_review'||['unresponsive','awaiting_business'].includes(r.status);
 const events=[...r.events].reverse().slice(-4).reverse();
 return '<article class="request" id="req-'+r.id+'"><div class="request-head"><div><div class="eyebrow">REQUEST #'+r.id+' · '+esc(r.category)+'</div><h3>'+esc(r.customer)+'</h3></div><span class="state '+(warning?'warning':'')+'">'+esc(pretty(r.status))+'</span></div><div class="meta"><span>⌖ '+esc(r.zip)+'</span><span>◷ '+esc(r.preferred||'No preferred time')+'</span><span>● '+esc(r.urgency.replace('_',' '))+'</span></div><p class="summary">'+esc(r.issue)+'</p>'+(r.proposed?'<div class="details"><strong>Offered time:</strong> '+esc(r.proposed)+'</div>':'')+(r.urgency==='human_review'?'<div class="details"><strong>Human review:</strong> Potential hazard keywords detected. Do not auto-book; urgent safety situations require appropriate emergency services.</div>':'')+'<div class="actions">'+buttons(r,'business')+'</div><details style="margin-top:14px"><summary class="quiet mini">History ('+r.events.length+') · Simulated messages ('+r.outbox.length+')</summary><div class="timeline">'+events.map(ev=>'<div class="evt"><strong>'+esc(ev.actor)+' · '+esc(ev.event.replaceAll('_',' '))+'</strong>'+esc(ev.details)+'<br><time>'+esc(ev.created)+'</time></div>').join('')+'</div></details></article>';
}
function buttons(r,side){
 let arr=[];
 const add=(label,action,solid=false)=>arr.push('<button class="'+(solid?'solid':'outline')+'" onclick="doAction('+r.id+',\''+action+'\',\''+side+'\')">'+label+'</button>');
 if(side==='business'){
 if(['awaiting_business','offered'].includes(r.status)&&r.urgency!=='human_review')add('Offer appointment','offer',true);
 if(r.status==='confirmed')add('Mark started','start',true);
 if(r.status==='in_progress')add('Mark completed','complete',true);
 if(['awaiting_business','offered','confirmed'].includes(r.status))add('Follow up','followup');
 if(['awaiting_business','offered','confirmed'].includes(r.status)&&r.followups>=2)add('Escalate no response','unresponsive');
 if(['awaiting_business','offered'].includes(r.status))add('Decline','decline');
 if(!['cancelled','completed','declined','unresponsive'].includes(r.status))add('Cancel','cancel');
 add('Add internal note','note');
 }else{
 if(r.status==='offered')add('Confirm appointment','accept',true);
 if(['offered','confirmed'].includes(r.status))add('Request new time','reschedule');
 if(['awaiting_business','offered','confirmed'].includes(r.status))add('Cancel request','cancel');
 }
 return arr.join('');
}
function renderCustomer(){
 $('#customer-list').innerHTML=records.length?records.map(r=>'<div class="customeritem"><div class="eyebrow">REQUEST #'+r.id+' · '+esc(r.category)+'</div><h3>'+esc(r.customer)+'</h3><span class="state">'+esc(pretty(r.status))+'</span><p>'+esc(r.issue)+'</p>'+(r.proposed?'<div class="details">Suggested appointment: <strong>'+esc(r.proposed)+'</strong></div>':'')+'<div class="actions">'+buttons(r,'customer')+'</div></div>').join(''):'<div class="empty">Submit a sample service request to see the customer journey.</div>';
}
function renderAudit(){
 const all=[];
 for(const r of records){
 for(const e of r.events)all.push({when:e.created,html:'<div class="auditrow"><b>Request #'+r.id+' · '+esc(e.actor)+' · '+esc(e.event.replaceAll('_',' '))+'</b>'+esc(e.details)+'<div class="fine">'+esc(e.created)+'</div></div>'});
 for(const m of r.outbox)all.push({when:m.created,html:'<div class="auditrow"><b>Request #'+r.id+' · '+esc(m.channel)+' draft to '+esc(m.recipient)+'</b>'+esc(m.message)+'<div class="fine">'+esc(m.created)+' · Not delivered</div></div>'});
 }
 all.sort((a,b)=>b.when.localeCompare(a.when));
 $('#audit').innerHTML=all.length?all.map(x=>x.html).join(''):'<div class="empty">No activity recorded.</div>';
}
function modal(content){$('#modal').innerHTML=content;$('#modal-backdrop').hidden=false;}
function closeModal(){$('#modal-backdrop').hidden=true;}
$('#modal-backdrop').addEventListener('click',e=>{if(e.target.id==='modal-backdrop')closeModal()});
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeModal()});
function doAction(id,action,side){
 const r=records.find(x=>x.id===id);
 const prompts={offer:['Propose an appointment','The business must actually be available for this time. The customer will have to confirm.','proposed','e.g. Tuesday at 10:00 AM'],reschedule:['Request a different time','No appointment changes until the business offers a new time and customer accepts.','proposed','e.g. Wednesday at 2:00 PM'],decline:['Decline this job','Provide a reason for the customer notification.','note','e.g. Outside availability'],cancel:['Cancel request','Record which party initiated the cancellation.','note','e.g. No longer needed'],note:['Internal contractor note','Adds to the audit trail; no external notification.','note','e.g. Needs replacement filter']};
 if(prompts[action]){
 const [heading,description,field,placeholder]=prompts[action];
 const defaultNote=action==='cancel'?(side==='business'?'Business: Cancelled by contractor':'Customer: Cancelled by customer'):'';
 modal('<h2>'+heading+'</h2><p>'+description+'</p><form id="step-form"><label>'+ (field==='proposed'?'Proposed time':'Notes') +'<input required minlength="5" maxlength="500" name="value" placeholder="'+esc(placeholder)+'" value="'+esc(defaultNote)+'"></label><div class="actions"><button class="solid">Confirm action</button><button class="outline" type="button" onclick="closeModal()">Go back</button></div></form>');
 $('#step-form').onsubmit=async e=>{e.preventDefault();const v=new FormData(e.target).get('value');await submit(id,action,{[field]:v});};
 }else{
 let detail='This records an explicit action and updates the request stage.';
 if(action==='followup')detail='Creates one simulated reminder in the outbox. Nothing is sent externally.';
 if(action==='unresponsive')detail='Marks this request as unresponsive after two follow-ups and escalates it.';
 modal('<h2>'+esc(action.replaceAll('_',' '))+'?</h2><p>'+detail+'</p><div class="actions"><button class="solid" id="confirm-step">Confirm</button><button class="outline" onclick="closeModal()">Go back</button></div>');
 $('#confirm-step').onclick=()=>submit(id,action,{});
 }
}
async function submit(id,action,extra){
 try{await api('/api/requests/'+id+'/action','POST',{action,...extra});closeModal();toast('Stage updated and logged');await refresh()}
 catch(e){toast(e.message)}
}
async function refresh(){try{const r=await api('/api/office');records=r.requests;render()}catch(e){toast('Unable to load demo: '+e.message)}}
$('#intake').addEventListener('submit',async e=>{
 e.preventDefault();
 const data=Object.fromEntries(new FormData(e.target));
 try{await api('/api/requests','POST',data);toast('Request received · business review pending');e.target.reset();await refresh();switchView('customer')}catch(x){toast(x.message)}
});
async function seed(){if(records.length&&!confirm('Replace all demo requests with three sample scenarios?'))return;try{await api('/api/demo/seed','POST');await refresh();toast('Three scenarios loaded');switchView('business')}catch(e){toast(e.message)}}
async function resetAll(){if(!confirm('Delete all simulated requests and audit history?'))return;try{await api('/api/demo/reset','POST');await refresh();toast('Simulation reset')}catch(e){toast(e.message)}}
refresh();

async function advance(){
 try{
  const result=await api('/api/demo/advance','POST');
  await refresh();
  toast(result.changes.length?result.changes.length+' automatic action(s) simulated and logged':'No pending requests to follow up');
 }catch(e){toast(e.message)}
}
