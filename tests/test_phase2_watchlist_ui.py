"""Offline handler interaction smoke test with a minimal DOM double."""
from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.mark.skipif(not shutil.which("node"), reason="node unavailable")
def test_watchlist_handler_local_add_rule_remove():
    directory = Path(__file__).parents[1] / "raking"
    script = r"""
    const assert=require('node:assert/strict'),dir=process.argv[1];
    class N{constructor(tag,text){this.tag=tag;this.textContent=text||'';this.children=[];this.handlers={};this.value='';}append(...nodes){this.children.push(...nodes);if(this.tag==='select'&&!this.value&&nodes[0])this.value=nodes[0].value;}replaceChildren(...n){this.children=n;this.value='';}setAttribute(){}addEventListener(k,f){this.handlers[k]=f;}click(){this.handlers.click();}}
    const el=(t,x)=>new N(t,x),card=(p,x)=>{const n=el('card',x);p.append(n);return n;},action=(x,f)=>{const n=el('button',x);n.addEventListener('click',f);return n;},select=(x,values)=>{const l=el('label',x),s=el('select');s.value=values[0]?.[0]||'';l.append(s);return[l,s];},input=(x,t)=>{const l=el('label',x),i=el('input');i.type=t;l.append(i);return[l,i];},list=(p,x)=>p.append(el('data',JSON.stringify(x)));
    const all=n=>[n,...n.children.flatMap(all)],find=(root,p)=>all(root).find(p);
    global.window=global;global.setInterval=()=>1;global.localStorage={map:new Map(),getItem(k){return this.map.get(k)??null},setItem(k,v){this.map.set(k,v)}};
    global.RakingPhase2Watchlist=require(dir+'/phase2_watchlist.js');
    global.RakingPhase2UI={custom:{},helpers:{el,card,list,action,input,select,fmt:String,download:()=>{},localNotice:()=>el('p','local')}};
    require(dir+'/phase2_watchlist_ui.js');
    const root=el('div'),today=new Date(Date.now()-60000).toISOString();
    RakingPhase2UI.custom.watchlist(root,{symbols:[{symbol:'NIFTY',groups:['INDEX'],observed_at:today,indicators:{price:100},availability:{price:'current'},conditions:[]}]});
    find(root,n=>n.textContent==='Add symbol').click();assert.deepEqual(RakingPhase2Watchlist.load().symbols,['NIFTY']);
    find(root,n=>n.textContent==='Threshold').children[0].value='99';
    find(root,n=>n.textContent==='Add paper comparison').click();
    assert(find(root,n=>n.textContent==='matched · paper rule comparison only · value: 100'));
    find(root,n=>n.textContent==='Remove NIFTY').click();assert.deepEqual(RakingPhase2Watchlist.load(),{version:1,symbols:[],rules:[]});
    """
    subprocess.run(["node", "-e", script, str(directory)], check=True)
