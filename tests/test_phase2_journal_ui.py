"""Offline handler interaction smoke test with a minimal DOM double."""
from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.mark.skipif(not shutil.which("node"), reason="node unavailable")
def test_journal_handler_local_save_and_replay():
    directory = Path(__file__).parents[1] / "raking"
    script = r"""
    const assert=require('node:assert/strict'),dir=process.argv[1];
    class N{constructor(tag,text){this.tag=tag;this.textContent=text||'';this.children=[];this.handlers={};this.value='';this.checked=false;}append(...nodes){this.children.push(...nodes);}replaceChildren(...n){this.children=n;}setAttribute(){}addEventListener(k,f){this.handlers[k]=f;}click(){this.handlers.click();}}
    const el=(t,x)=>new N(t,x),card=(p,x)=>{const n=el('card',x);p.append(n);return n;},action=(x,f)=>{const n=el('button',x);n.addEventListener('click',f);return n;},select=(x,values)=>{const l=el('label',x),s=el('select');s.value=values[0]?.[0]||'';l.append(s);return[l,s];},list=(p,x)=>p.append(el('data',JSON.stringify(x)));
    const all=n=>[n,...n.children.flatMap(all)],find=(root,p)=>all(root).find(p);
    global.window=global;global.localStorage={map:new Map(),getItem(k){return this.map.get(k)??null},setItem(k,v){this.map.set(k,v)}};
    global.RakingPhase2Journal=require(dir+'/phase2_journal.js');
    global.RakingPhase2UI={custom:{},helpers:{el,card,list,action,select,table:()=>{},fmt:String,download:()=>{},localNotice:()=>el('p','local')}};
    require(dir+'/phase2_journal_ui.js');
    const root=el('div'),r={id:'2026-12-21|M&M|10:00',day:'2026-12-21',symbol:'M&M',cohort:'unblocked-recorded',status:'CLOSED',mistakes:[]};
    RakingPhase2UI.custom.journal(root,{trades:[r],review:{requested_day:r.day,source_days:[r.day],rows:[{id:r.id,symbol:r.symbol,day:r.day,basis:'underlying',bars:[{close:100},{close:101}]}]}});
    find(root,n=>n.tag==='textarea').value='<script>';
    find(root,n=>n.textContent==='trend').children[0].checked=true;
    find(root,n=>n.textContent==='Save local note and tags').click();
    assert.deepEqual(RakingPhase2Journal.load().entries,[{id:r.id,note:'<script>',tags:['trend']}]);
    find(root,n=>n.textContent==='Next bar').click();assert(find(root,n=>n.textContent==='Recorded bar 2 of 2'));
    """
    subprocess.run(["node", "-e", script, str(directory)], check=True)
