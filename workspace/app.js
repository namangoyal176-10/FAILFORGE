"use strict";
const $=id=>document.getElementById(id);
let token="", data, tab="Overview", busy=false, expiry;
const enc=new TextEncoder(), subtle=crypto.subtle;
const hex=b=>Array.from(new Uint8Array(b),x=>x.toString(16).padStart(2,"0")).join("");
const bytes=s=>Uint8Array.from(s.match(/../g),v=>parseInt(v,16));
const date=t=>new Date(t*1000).toLocaleString();
function el(tag,text,cls){
  const node=document.createElement(tag);
  if(text!==undefined) node.textContent=text;
  if(cls) node.className=cls;
  return node;
}
function notice(error){$("notice").textContent=error.message||String(error);window.scrollTo(0,0)}
function button(text,fn){
  const b=el("button",text);
  b.type="button";
  b.onclick=async()=>{b.disabled=true;try{await fn()}catch(e){notice(e)}finally{b.disabled=false}};
  return b;
}
function clearSession(){
  token="";data=null;
  $("modal").close();
  $("desk").hidden=$("logout").hidden=true;$("auth").hidden=false;
  for(const id of ["detail","projects","stats","metrics","reports","sessions","devices","filter","bars","recent","who"])$(id).replaceChildren();
  $("new").reset();$("access").reset();
}
async function api(path,body){
  const headers={}, active=token;
  if(active)headers.Authorization="Bearer "+active;
  if(body)headers["Content-Type"]="application/json";
  const r=await fetch(path,{method:body?"POST":"GET",headers,body:JSON.stringify(body),credentials:"omit",redirect:"error"});
  const value=await r.json().catch(()=>({}));
  if(active!==token)throw Error("Session changed");
  if(r.status===401)clearSession();
  if(!r.ok)throw Error(value.detail||"Request unavailable");
  return value;
}
async function unlock(name,pass,register){
  const keyName="forge:workspace:v1:"+name;
  const local=localStorage.getItem(keyName);
  if(register&&local)throw Error("A local key already exists. Sign in.");
  if(!register&&!local)throw Error("Use the browser profile that registered this workspace.");
  const box=local?JSON.parse(local):{salt:hex(crypto.getRandomValues(new Uint8Array(16))),iv:hex(crypto.getRandomValues(new Uint8Array(12)))};
  const input=await subtle.importKey("raw",enc.encode(pass),"PBKDF2",false,["deriveKey"]);
  const wrap=await subtle.deriveKey({name:"PBKDF2",hash:"SHA-256",salt:bytes(box.salt),iterations:600000},input,{name:"AES-GCM",length:256},false,["encrypt","decrypt"]);
  const params={name:"AES-GCM",iv:bytes(box.iv),additionalData:enc.encode(name)};
  const curve={name:"ECDSA",namedCurve:"P-256"};
  let signing;
  if(register){
    const pair=await subtle.generateKey(curve,true,["sign","verify"]);
    signing=pair.privateKey;
    box.pub=hex(await subtle.exportKey("raw",pair.publicKey));
    box.sealed=hex(await subtle.encrypt(params,wrap,await subtle.exportKey("pkcs8",signing)));
  }else{
    try{
      const buf=await subtle.decrypt(params,wrap,bytes(box.sealed));
      signing=await subtle.importKey("pkcs8",buf,curve,false,["sign"]);
    }catch{throw Error("Invalid local passphrase or damaged key.")}
  }
  const {nonce}=await api("/auth/begin",{name,register});
  const proof=hex(await subtle.sign({name:"ECDSA",hash:"SHA-256"},signing,
    enc.encode("FAILFORGE/workspace/v1:"+name+":"+Number(register)+":"+nonce)));
  if(register)localStorage.setItem(keyName,JSON.stringify(box));
  try{
    const reply=await api("/auth/finish",{name,register,nonce,pub:box.pub,proof});
    token=reply.token;
  }catch(e){
    if(register&&e.message==="Account name or key already registered")localStorage.removeItem(keyName);
    throw e;
  }
}
$("access").onsubmit=async event=>{
  event.preventDefault();if(busy)return;
  busy=true;$("notice").textContent="";
  const register=event.submitter===$("register"), name=$("name").value, pass=$("pass").value;
  $("pass").value="";
  for(const b of $("access").querySelectorAll("button"))b.disabled=true;
  try{
    if(pass.trim().length<14)throw Error("Use at least 14 characters.");
    await unlock(name,pass,register);
    await refresh();show("Overview");
    $("auth").hidden=true;$("desk").hidden=$("logout").hidden=false;
  }catch(e){notice(e)}finally{
    busy=false;for(const b of $("access").querySelectorAll("button"))b.disabled=false;
  }
};
function show(next){
  tab=next;
  for(const b of document.querySelectorAll("[data-tab]")){
    const visible=b.dataset.tab===tab;
    b.setAttribute("aria-pressed",String(visible));$(b.dataset.tab).hidden=!visible;
  }
}
for(const b of document.querySelectorAll("[data-tab]"))b.onclick=()=>{show(b.dataset.tab);refresh().catch(notice)};
$("guideButton").onclick=()=>show("Projects");
$("refresh").onclick=()=>refresh().catch(notice);
$("close").onclick=()=>$("modal").close();
$("modal").onclose=()=>{clearTimeout(expiry);$("detail").replaceChildren()};
function modal(title,...content){
  $("detail").replaceChildren(el("h2",title),...content);$("modal").showModal();
}
function row(label,...items){
  const r=el("div",undefined,"row");r.append(el("span",label),...items);return r;
}
const project=id=>data.projects.find(p=>p.id===id);
function list(id,items,empty){$(id).replaceChildren(...(items.length?items:[el("p",empty)]))}
function report(r){
  const s=r.summary;
  return row(project(r.project).name+" · "+date(r.received),el("strong",s.score+"/100"),button("View report",()=>{
    modal(project(r.project).name,el("p","Received "+date(r.received)),
      row("Resilience score",el("strong",s.score+"/100")),row("Checks passed",el("strong",s.passed+" / "+s.checks)),
      row("Samples",el("strong",s.samples)),row("Errors",el("strong",s.errors)),
      row("P95 latency",el("strong",s.p95+" ms")),row("Recovery",el("strong",s.recovery===null?"Unconfirmed":s.recovery+" ms")),
      el("p","Agent-reported summary · "+r.ref.slice(0,12)));
  }));
}
function historyList(){
  list("reports",data.reports.filter(r=>!$("filter").value||r.project===$("filter").value).map(report),"No shared reports for this selection.");
}
$("filter").onchange=historyList;
async function update(p,changes){
  await api("/projects/"+p.id,{name:p.name,sharing:!!p.sharing,archived:!!p.archived,...changes});await refresh();
}
function projectCard(p){
  const box=el("article",undefined,"box");
  box.append(el("small",p.archived?"Archived":p.sharing?"Sharing enabled":"Sharing off"),el("h2",p.name));
  const actions=el("div",undefined,"line");
  if(!p.archived){
    actions.append(button("Rename",async()=>{
      const name=prompt("Project label",p.name);if(name)await update(p,{name});
    }),button(p.sharing?"Disable sharing":"Enable summary sharing",()=>update(p,{sharing:!p.sharing})));
    if(p.sharing)actions.append(button("Pair agent",async()=>{
      const {code}=await api("/tickets/"+p.id,{});
      modal("Pair with "+p.name,el("p","Private one-use code · expires in 2 minutes"),el("code",code),
        el("p","Paste into the hidden share.py prompt. Do not send this code to another person."));
      expiry=setTimeout(()=>$("modal").close(),120000);
    }));
  }
  actions.append(button(p.archived?"Restore":"Archive",()=>update(p,{archived:!p.archived,sharing:false})));
  box.append(actions);return box;
}
async function revoke(kind,id){
  await api("/revoke/"+kind+"/"+id,{});
  if(id===data.current)clearSession();else await refresh();
}
$("logout").onclick=()=>revoke("sessions",data.current).catch(notice);
$("new").onsubmit=async e=>{
  e.preventDefault();
  try{await api("/projects",{name:$("project").value});$("new").reset();await refresh()}catch(error){notice(error)}
};
function health(){
  list("devices",data.devices.map(d=>{
    const age=Math.max(0,data.now-d.seen);
    return row(project(d.project).name+" · "+d.id.slice(0,8)+" · "+(age<30?"Online":age<60?"Delayed":"Offline")+" · "+age+"s ago",
      button("Revoke device",()=>revoke("devices",d.id)));
  }),"No active devices.");
  list("sessions",data.sessions.map(s=>row((s.id===data.current?"This session":"Another session")+" · "+date(s.created),
    button(s.id===data.current?"End session":"Revoke session",()=>revoke("sessions",s.id)))),"No sessions.");
}
function draw(){
  const {projects,reports}=data;
  $("who").textContent="@"+data.owner+" / Private";
  $("guide").hidden=reports.length>0;
  const mean=rs=>rs.length?(rs.reduce((n,r)=>n+r.summary.score,0)/rs.length).toFixed(1):"—";
  $("metrics").replaceChildren(...[["Active projects",projects.filter(p=>!p.archived).length],["Recent reports",reports.length],
    ["Mean score",mean(reports)],["Online agents",data.devices.filter(d=>data.now-d.seen<30).length]].map(([label,n])=>{
      const item=el("div",undefined,"box");item.append(el("small",label),el("strong",n));return item;
    }));
  list("bars",reports.slice(0,12).reverse().map(r=>{
    const n=r.summary.score,bar=el("div",Math.round(n),"bar");
    bar.setAttribute("role","img");
    bar.setAttribute("aria-label",project(r.project).name+" score "+n);
    const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
    const rect=document.createElementNS(svg.namespaceURI,"rect");
    for(const [key,value] of Object.entries({width:"100%",height:n+"%",y:(100-n)+"%",rx:3}))rect.setAttribute(key,value);
    svg.append(rect);bar.append(svg);return bar;
  }),"Scores appear after your first approved upload.");
  list("stats",projects.map(p=>{
    const rs=reports.filter(r=>r.project===p.id);return row(p.name,el("strong",mean(rs)),el("small",rs.length+" runs"));
  }),"Create a project to start tracking.");
  list("recent",reports.slice(0,4).map(report),"No activity yet.");
  list("projects",projects.map(projectCard),"No projects yet.");
  const prev=$("filter").value;
  $("filter").replaceChildren(new Option("All projects",""),...projects.map(p=>new Option(p.name,p.id)));
  $("filter").value=prev;historyList();health();
}
let serial=0;
async function refresh(auto=false){
  const id=++serial, state=await api("/workspace");
  if(id!==serial||!token)return;
  data=state;
  if(auto&&tab==="Access")health();
  else if(!auto||tab==="Overview"||tab==="History")draw();
  $("notice").textContent="";
}
setInterval(()=>{if(token)refresh(true).catch(notice)},10000);
