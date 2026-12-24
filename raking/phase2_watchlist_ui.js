/* Staging-only watchlist: browser-local rules never send Telegram or orders. */
(() => {
  "use strict";
  const UI=window.RakingPhase2UI, watch=window.RakingPhase2Watchlist;
  if(!UI||!watch)return;
  const {el,card,list,action,input,select,fmt,download,localNotice}=UI.helpers;
  UI.custom.watchlist=(parent,data)=>{
    const records=Array.isArray(data.symbols)?data.symbols:[], bySymbol=new Map(records.map(r=>[r.symbol,r]));
    const box=card(parent,"Browser-local paper watchlist"), message=el("p",null,"p2-sub");
    message.setAttribute("role","status");let state={version:1,symbols:[],rules:[]},pendingImport=null;
    try{state=watch.load();}catch{message.textContent="Local watchlist unavailable or invalid. Export changes to keep them.";}
    box.append(localNotice(),message,el("p","Comparisons are paper-only, with recorded snapshot data. They never send alerts or place orders.","p2-sub"));
    function commit(candidate){
      try{state=watch.validate(candidate);}
      catch{message.textContent="Invalid watchlist or rule. Nothing changed.";return false;}
      try{watch.save(state);message.textContent="Saved in this browser.";}
      catch{message.textContent="Held in this page only. Export to keep your changes.";}
      return true;
    }
    const [knownLabel,known]=select("Recorded symbol",records.map(r=>[r.symbol,r.symbol+" · "+(r.groups||[]).join("/")]));
    const [typedLabel,typed]=input("Other symbol (optional)","text");typed.maxLength=32;
    const add=action("Add symbol",()=>{
      const symbol=typed.value.trim().toUpperCase()||known.value;
      if(state.symbols.includes(symbol)){message.textContent="Symbol already on your watchlist.";return;}
      if(commit({...state,symbols:[...state.symbols,symbol]})){typed.value="";draw();}
    });
    const [filterLabel,filter]=input("Filter watchlist","search");
    const [ruleSymbolLabel,ruleSymbol]=select("Rule symbol",[]);
    const [indicatorLabel,indicator]=select("Indicator",watch.INDICATORS.map(i=>[i,i.replaceAll("_"," ")]));
    const [operatorLabel,operator]=select("Comparison",watch.OPS.map(o=>[o,o]));
    const [thresholdLabel,threshold]=input("Threshold","number");threshold.min="0";threshold.max="1000000000";threshold.step="any";
    const addRule=action("Add paper comparison",()=>{
      if(!threshold.value.trim()){message.textContent="Enter a finite comparison threshold.";return;}
      const r={symbol:ruleSymbol.value,indicator:indicator.value,operator:operator.value,threshold:Number(threshold.value)};
      if(commit({...state,rules:[...state.rules,r]}))draw();
    });
    const importLabel=el("label","Import watchlist JSON"),file=el("input");file.type="file";file.accept=".json,application/json";importLabel.append(file);
    const confirmImport=action("Replace local watchlist with validated import",()=>{
      if(!pendingImport)return;if(commit(pendingImport)){pendingImport=null;confirmImport.disabled=true;file.value="";draw();}
    });
    confirmImport.disabled=true;
    file.addEventListener("change",async()=>{
      pendingImport=null;confirmImport.disabled=true;const chosen=file.files?.[0];if(!chosen)return;
      if(chosen.size>100000){message.textContent="Watchlist import exceeds 100 kB.";return;}
      try{const imported=watch.importJSON(await chosen.text());if(file.files?.[0]!==chosen)return;pendingImport=imported;confirmImport.disabled=false;message.textContent="Validated import; confirm replacement of local watchlist.";}
      catch{message.textContent="Invalid watchlist import. Existing list unchanged.";}
    });
    const tools=el("div",null,"p2-controls");
    tools.append(knownLabel,typedLabel,add,filterLabel,action("Export watchlist and rules JSON",()=>download("raking-watchlist.json",watch.exportJSON(state),"application/json")),importLabel,confirmImport);
    box.append(tools);
    const symbols=el("div",null,"p2-grid");box.append(symbols);
    const builder=card(parent,"Paper rule builder"),controls=el("div",null,"p2-controls");
    controls.append(ruleSymbolLabel,indicatorLabel,operatorLabel,thresholdLabel,addRule);builder.append(controls);
    const rules=el("div");builder.append(rules);
    function drawSymbols(){
      symbols.replaceChildren();const q=filter.value.trim().toUpperCase();
      for(const symbol of state.symbols.filter(s=>s.includes(q))){
        const row=bySymbol.get(symbol),item=card(symbols,symbol);
        item.append(action("Remove "+symbol,()=>{if(commit({...state,symbols:state.symbols.filter(s=>s!==symbol),rules:state.rules.filter(r=>r.symbol!==symbol)}))draw();}));
        if(!row){item.append(el("p","No recorded indicators or strategy conditions.","p2-sub"));continue;}
        const values={};
        for(const ind of watch.INDICATORS){
          const value=row.indicators?.[ind], status=row.availability?.[ind]||"unavailable";
          const stamp=Date.parse(row.observed_at),age=Date.now()-stamp;
          const display=status==="current"&&(!Number.isFinite(age)||age<0||age>900000)?"stale":status;
          values[ind]=fmt(value)+" · "+display;
        }
        list(item,{observed_at:row.observed_at,...values,rsi2_recorded_day:row.rsi2_recorded_day});
        const condAge=Date.now()-Date.parse(row.conditions_observed_at);
        const condFresh=row.conditions_freshness==="current"&&(!Number.isFinite(condAge)||condAge<0||condAge>900000)?"stale":row.conditions_freshness||"unavailable";
        item.append(el("p","Recorded conditions · "+condFresh+(row.conditions_observed_at?" · "+row.conditions_observed_at:""),"p2-sub"));
        if(row.conditions?.length){
          const ul=el("ul");for(const c of row.conditions)ul.append(el("li",c.side+" · "+c.name+" · "+(c.met===true?"Met":c.met===false?"Not met":"Unknown")+(c.measured_atr!==null?" · ATR "+fmt(c.measured_atr)+" / "+fmt(c.threshold_atr):"")));item.append(ul);
        }else item.append(el("p","Recorded condition evidence unavailable.","p2-sub"));
      }
      if(!symbols.children.length)symbols.append(el("p","No watchlist symbols match. Add recorded or other symbols.","p2-sub"));
    }
    function drawRules(){
      rules.replaceChildren();
      for(const [i,r] of state.rules.entries()){
        const line=el("div",null,"p2-card"), result=watch.evaluate(r,bySymbol.get(r.symbol));
        line.append(el("p",r.symbol+" · "+r.indicator+" "+r.operator+" "+r.threshold));
        line.append(el("p",result.status+" · "+result.reason+" · value: "+fmt(result.value),"p2-sub"));
        line.append(action("Remove rule "+(i+1),()=>{if(commit({...state,rules:state.rules.filter((_,j)=>j!==i)}))draw();}));rules.append(line);
      }
      if(!state.rules.length)rules.append(el("p","No saved comparisons.","p2-sub"));
    }
    function draw(){
      const old=ruleSymbol.value;ruleSymbol.replaceChildren();
      for(const symbol of state.symbols){const option=el("option",symbol);option.value=symbol;ruleSymbol.append(option);}
      if(state.symbols.includes(old))ruleSymbol.value=old;
      addRule.disabled=!state.symbols.length;drawSymbols();drawRules();
    }
    filter.addEventListener("input",drawSymbols);draw();
    // Re-evaluate freshness after a recorded value ages; never make a request.
    const timer=setInterval(()=>{if(!parent.isConnected){clearInterval(timer);return;}drawSymbols();drawRules();},15000);
    for(const note of data.notes||[])parent.append(el("p",note,"p2-sub"));
  };
})();
