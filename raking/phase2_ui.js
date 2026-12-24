(() => {
  "use strict";
  const model=window.RakingPhase2Data;
  if(!model || !model.packages) return;
  const P=model.packages, panels=[...document.querySelectorAll("[data-p2]")];
  const el=(tag,text,cls)=>{const node=document.createElement(tag);if(text!==undefined&&text!==null) node.textContent=String(text);if(cls)node.className=cls;return node;};
  const isObj=v=>v!==null&&typeof v==="object"&&!Array.isArray(v);
  const label=k=>String(k).replaceAll("_"," ").replace(/^./,c=>c.toUpperCase());
  const fmt=v=>v===null||v===undefined?"Unavailable":typeof v==="boolean"?(v?"Yes":"No"):typeof v==="number"?(Number.isInteger(v)?String(v):String(Number(v.toFixed(4)))):typeof v==="object"?JSON.stringify(v):String(v);
  const card=(parent,title)=>{const x=el("article",null,"p2-card");x.append(el("h3",title));parent.append(x);x.dataset.p2Widget="";const section=parent.closest?.("[data-p2]"),key=section?.dataset.p2; if(key){x.dataset.p2Source="Phase 2 "+label(key)+" projection (capture, not execution)";x.dataset.p2Observed=model.source_observed_at||"";x.dataset.p2Threshold="900";x.dataset.p2Status=model.source_observed_at?"recorded":"unavailable";} return x};
  const list=(parent,obj)=>{const d=el("dl",null,"p2-kv");Object.entries(obj||{}).forEach(([k,v])=>{d.append(el("dt",label(k)),el("dd",fmt(v)));});parent.append(d)};
  const action=(text,fn)=>{const b=el("button",text);b.type="button";b.addEventListener("click",fn);return b};
  const input=(name,type,value="")=>{const l=el("label",name);const i=document.createElement("input");i.type=type;i.value=value;l.append(i);return [l,i]};
  const select=(name,values)=>{const l=el("label",name),s=el("select");values.forEach(([value,title])=>{const o=el("option",title);o.value=value;s.append(o)});l.append(s);return [l,s]};
  const csvCell=v=>{if(typeof v==="number"&&Number.isFinite(v)) return String(v);let s=v===null||v===undefined?"":fmt(v);if(/^[\s\u0000-\u001f\ufeff]*[=+@＝＋－＠-]/.test(s)||/^[\t\r\n]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"';};
  function download(name,data,mime){const b=new Blob([data],{type:mime}),u=URL.createObjectURL(b),a=el("a");a.href=u;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);}
  const printers=[];
  function table(parent,title,rows,keys){
    const box=card(parent,title);box.classList.add("p2-table");
    const records=(Array.isArray(rows)?rows:[]).filter(isObj);
    const fields=keys?.length?keys:[...new Set(records.flatMap(r=>Object.keys(r)))];
    if(!records.length||!fields.length){box.append(el("p","No recorded rows available.","p2-sub"));return box;}
    const slug=title.toLowerCase().replace(/[^a-z0-9]+/g,"-").slice(0,80)||"data";
    box.dataset.p2Export=slug;
    const tools=el("div",null,"p2-controls"),[sl,s]=input("Search "+title,"search"),count=el("span",null,"p2-sub");
    count.setAttribute("aria-live","polite");let offset=0;const pageSize=25;
    const wrap=el("div",null,"tablewrap");wrap.tabIndex=0;wrap.setAttribute("role","region");wrap.setAttribute("aria-label",title);
    const t=el("table");const thead=el("thead"),hr=el("tr");fields.forEach(k=>{const h=el("th",label(k));h.scope="col";hr.append(h)});thead.append(hr);
    const body=el("tbody");t.append(thead,body);wrap.append(t);
    const matches=()=>{const q=s.value.trim().toLowerCase();return records.filter(r=>!q||fields.some(k=>fmt(r[k]).toLowerCase().includes(q)));};
    const previous=action("Previous",()=>{offset=Math.max(0,offset-pageSize);draw()}),next=action("Next",()=>{offset+=pageSize;draw()});
    function draw(all=false){const filtered=matches();if(offset>=filtered.length)offset=Math.max(0,Math.floor((filtered.length-1)/pageSize)*pageSize);
      body.replaceChildren();(all?records:filtered.slice(offset,offset+pageSize)).forEach(r=>{const tr=el("tr");tr.dataset.row="";if(r.insufficient_data===true||String(r.status||"").toLowerCase().includes("insufficient")||String(r.evidence||"").toLowerCase().includes("insufficient"))tr.dataset.insufficient="true";fields.forEach(k=>tr.append(el("td",fmt(r[k]))));body.append(tr)});
      count.textContent=filtered.length?String(offset+1)+"–"+Math.min(offset+pageSize,filtered.length)+" of "+filtered.length:"0 matching records";
      previous.disabled=offset===0;next.disabled=offset+pageSize>=filtered.length;
    }
    s.addEventListener("input",()=>{offset=0;draw()});tools.append(sl,previous,next,count,
      action("Export CSV",()=>download(slug+".csv",[fields.map(csvCell).join(","),...matches().map(r=>fields.map(k=>csvCell(r[k])).join(","))].join("\r\n"),"text/csv;charset=utf-8")),
      action("Export JSON",()=>download(slug+".json",JSON.stringify(matches(),null,2),"application/json")));
    box.append(tools,wrap);draw();printers.push(draw);return box;
  }
  function fieldGroup(parent,title,value){
    if(Array.isArray(value)){if(value.length&&value.every(isObj))return table(parent,title,value);const b=card(parent,title);if(value.length){const u=el("ul");value.forEach(v=>u.append(el("li",fmt(v))));b.append(u)}else b.append(el("p","No observed records.","p2-sub"));return b;}
    if(isObj(value)){const b=card(parent,title),scalars={};Object.entries(value).forEach(([k,v])=>{if(!isObj(v)&&!Array.isArray(v))scalars[k]=v;});if(Object.keys(scalars).length)list(b,scalars);Object.entries(value).filter(([,v])=>isObj(v)||Array.isArray(v)).forEach(([k,v])=>fieldGroup(b,label(k),v));return b;}
    const b=card(parent,title);b.append(el("p",fmt(value)));return b;
  }
  function generic(parent,data,omit=[]){const flat={};Object.entries(data||{}).forEach(([k,v])=>{if(omit.includes(k))return;if(!isObj(v)&&!Array.isArray(v))flat[k]=v;else fieldGroup(parent,label(k),v)});if(Object.keys(flat).length)list(card(parent,"Evidence and limits"),flat);}
  function market(parent,d){
    const grid=el("div",null,"p2-grid");parent.append(grid);
    (d.indices||[]).forEach(row=>{const b=card(grid,row.symbol||"Index");b.append(el("p",fmt(row.price),"p2-value"));const badge=el("p",null,"p2-sub p2-source-row");badge.dataset.recorded=row.freshness||"unavailable";badge.dataset.observed=row.observed_at||"";b.dataset.p2Source=row.source||"Recorded index";b.dataset.p2Observed=row.observed_at||"";b.dataset.p2Threshold="900";b.dataset.p2Status=row.freshness||"unavailable";b.append(badge);list(b,Object.fromEntries(Object.entries(row).filter(([k])=>!["symbol","price","freshness","age_seconds"].includes(k))));});
    generic(parent,d,["indices"]);
  }
  const locals=(function(){try{const k="raking.phase2.test";localStorage.setItem(k,"1");localStorage.removeItem(k);return localStorage;}catch{return null}})();
  const getLocal=(key,initial)=>{try{return locals?JSON.parse(locals.getItem("raking.phase2."+key)||"null")??initial:initial}catch{return initial}};
  const setLocal=(key,value)=>{try{if(locals)locals.setItem("raking.phase2."+key,JSON.stringify(value));return !!locals}catch{return false}};
  const localNotice=()=>el("p",locals?"Saved only in this browser. Nothing is sent to the server.":"Browser storage unavailable; export to keep your changes.","p2-sub");
  const custom={market};
  // Workbench, sizing, journal, watchlist and visual exploration add their
  // own reviewed handlers as their packages land.
  const helpers={el,card,list,action,input,select,table,generic,fieldGroup,fmt,label,download,getLocal,setLocal,localNotice,isObj};
  window.RakingPhase2UI={custom,helpers};
  function freshRows(panel){
    panel.querySelectorAll(".p2-source-row").forEach(b=>{
      const a=Date.now()-Date.parse(b.dataset.observed), prior=b.dataset.recorded;
      const state=prior==="current"?(!Number.isFinite(a)||a<0?"unknown":a>900000?"stale":"current"):prior;
      b.textContent="Index source: "+state+(Number.isFinite(a)&&a>=0?" · "+Math.floor(a/60000)+" min old":"");
    });
  }
  function fresh(panel){freshRows(panel);
    const badge=panel.querySelector(".p2-fresh"), ts=model.source_observed_at, age=Date.now()-Date.parse(ts);
    const status=!ts||!Number.isFinite(age)||age<0?"Unknown":age>900000?"Stale":"Current";
    badge.textContent="Source: "+status+" · "+(ts||"Observation unavailable")+(Number.isFinite(age)&&age>=0?" · "+Math.floor(age/60000)+" min old":"")+" · source window 15 min";
  }
  function drawPanel(panel){fresh(panel);if(panel.dataset.p2Rendered)return;panel.dataset.p2Rendered="yes";const parent=panel.querySelector(".p2-content"),key=panel.dataset.p2;
    (custom[key]||generic)(parent,P[key]);freshRows(panel);
    parent.append(action("Export "+label(key)+" JSON",()=>download("raking-"+key+".json",JSON.stringify(P[key],null,2),"application/json")));
    window.dispatchEvent(new Event("rakingPhase2Rendered"));
  }
  function active(){panels.filter(p=>!p.hidden).forEach(drawPanel);}
  // Deferred so optional package helpers can register in the same script.
  setTimeout(active,0);window.addEventListener("hashchange",()=>setTimeout(active,0));setInterval(()=>panels.forEach(fresh),15000);
  window.addEventListener("beforeprint",()=>{panels.forEach(drawPanel);printers.forEach(fn=>fn(true));});
  window.addEventListener("afterprint",()=>printers.forEach(fn=>fn(false)));
})();
