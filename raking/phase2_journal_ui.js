/* Staging-only journal UI; notes remain in local browser storage. */
(() => {
  "use strict";
  const UI=window.RakingPhase2UI, journal=window.RakingPhase2Journal;
  if(!UI||!journal)return;
  const {el,card,list,action,select,table,fmt,download,localNotice}=UI.helpers;
  UI.custom.journal=(parent,data)=>{
    const trades=Array.isArray(data.trades)?data.trades:[], review=data.review||{};
    let state={version:1,entries:[]}, pendingImport=null;
    const local=card(parent,"Personal paper journal"), message=el("p",null,"p2-sub");
    message.setAttribute("role","status");
    try{state=journal.load();}catch{message.textContent="Local journal unavailable or invalid. Export new notes to keep a copy.";}
    local.append(localNotice(),message);
    const [tradeLabel,tradeSelect]=select("Paper trade",trades.map(t=>[t.id,[t.day,t.symbol,t.cohort,t.status].map(fmt).join(" · ")]));
    const details=el("div"), noteLabel=el("label","Private note"),note=el("textarea");
    note.maxLength=2000;note.rows=4;noteLabel.append(note);
    const tags=el("fieldset"),legend=el("legend","Descriptive review tags");tags.append(legend);
    const tagInputs=journal.TAGS.map(tag=>{
      const label=el("label",tag),box=el("input");box.type="checkbox";label.append(box);tags.append(label);return [tag,box];
    });
    const save=action("Save local note and tags",()=>{
      const id=tradeSelect.value;if(!trades.some(t=>t.id===id))return;
      try{
        const entry={id,note:note.value,tags:tagInputs.filter(([,b])=>b.checked).map(([t])=>t)};
        const entries=state.entries.filter(r=>r.id!==id);
        if(entry.note||entry.tags.length)entries.push(entry);
        state=journal.validate({version:1,entries});
        try{journal.save(state);message.textContent="Saved in this browser.";}
        catch{message.textContent="Held in this page only; browser storage unavailable. Export the journal to keep it.";}
      }catch{message.textContent="Invalid or oversized journal note. Changes not saved.";}
    });
    function showTrade(){
      const row=trades.find(t=>t.id===tradeSelect.value);
      details.replaceChildren();
      const previous=row&&state.entries.find(r=>r.id===row.id);
      note.value=previous?.note||"";tagInputs.forEach(([tag,b])=>{b.checked=previous?.tags.includes(tag)||false;});
      [note,save,...tagInputs.map(([,b])=>b)].forEach(n=>{n.disabled=!row;});
      if(!row){details.append(el("p","No recorded paper trade selected.","p2-sub"));return;}
      const fields=["group","cohort","status","entry_day","signal_time","exit_day","exit_time","exit_reason","entry","exit","stop","mfe","mae","time_in_trade_minutes","fees","slippage","net_pnl","net_r","cost_coverage","missing_reason","model","grade","rules_version","mistake_assessment"];
      list(details,Object.fromEntries(fields.map(k=>[k,row[k]])));
      details.append(el("p","Recorded diagnostics: "+(row.mistakes?.length?row.mistakes.join(", "):"No flagged discrepancy; absence is not proof of compliance."),"p2-sub"));
    }
    tradeSelect.addEventListener("change",showTrade);
    const tools=el("div",null,"p2-controls"),importLabel=el("label","Import journal JSON"),file=el("input");
    file.type="file";file.accept=".json,application/json";importLabel.append(file);
    const confirmImport=action("Replace local journal with validated import",()=>{
      if(!pendingImport)return;
      state=pendingImport;pendingImport=null;confirmImport.disabled=true;file.value="";
      try{journal.save(state);message.textContent="Validated journal imported and saved locally.";}
      catch{message.textContent="Validated journal loaded in memory; export to keep it.";}
      showTrade();
    });
    confirmImport.disabled=true;
    file.addEventListener("change",async()=>{
      pendingImport=null;confirmImport.disabled=true;const chosen=file.files?.[0];if(!chosen)return;
      if(chosen.size>500000){message.textContent="Journal import exceeds 500 kB.";return;}
      try{const imported=journal.importJSON(await chosen.text());if(file.files?.[0]!==chosen)return;pendingImport=imported;confirmImport.disabled=false;message.textContent="Validated "+imported.entries.length+" entries. Confirm replacement of local notes.";}
      catch{message.textContent="Invalid journal import. Existing notes unchanged.";}
    });
    tools.append(action("Export personal journal JSON",()=>download("raking-personal-journal.json",journal.exportJSON(state),"application/json")),importLabel,confirmImport);
    local.append(tradeLabel,details,noteLabel,tags,save,tools);showTrade();
    table(parent,"Rule-based discrepancy summary",data.mistakes||[],["code","count","evaluable"]);
    const reviewBox=card(parent,"Recorded five-minute review"), dates=[...new Set([review.requested_day,...(review.source_days||[])].filter(Boolean))];
    const [dayLabel,daySelect]=select("Review day",dates.map(d=>[d,d===review.requested_day?d+" · prior recorded ledger session":d+" · stored bar date"]));
    reviewBox.append(el("p",review.reason||"No observed replay data.","p2-sub"),dayLabel);
    const replay=el("div");reviewBox.append(replay);
    function drawDay(){
      replay.replaceChildren();const chosen=daySelect.value;
      const rows=(review.rows||[]).filter(r=>r.day===chosen);
      if(!rows.length){replay.append(el("p","No matching recorded trades and bars for this selected day. No synthetic replay.","p2-sub"));return;}
      const [rLabel,rSelect]=select("Review trade",rows.map(r=>[r.id,r.symbol+" · "+r.id]));
      const selected=el("div");replay.append(rLabel,selected);
      function drawRow(){
        selected.replaceChildren();const row=rows.find(r=>r.id===rSelect.value);if(!row)return;
        selected.append(el("p",row.basis,"p2-sub"));
        const bars=row.bars||[];
        if(!bars.length){selected.append(el("p","No matching recorded underlying bar window.","p2-sub"));return;}
        let pos=0;
        const fields=el("div"),count=el("p");count.setAttribute("aria-live","polite");
        const back=action("Previous bar",()=>{pos=Math.max(0,pos-1);step();}),next=action("Next bar",()=>{pos=Math.min(bars.length-1,pos+1);step();});
        function step(){fields.replaceChildren();list(fields,bars[pos]);count.textContent="Recorded bar "+(pos+1)+" of "+bars.length;back.disabled=pos===0;next.disabled=pos===bars.length-1;}
        selected.append(count,fields,back,next);step();
      }
      rSelect.addEventListener("change",drawRow);drawRow();
    }
    daySelect.addEventListener("change",drawDay);drawDay();
    for(const n of data.notes||[])parent.append(el("p",n,"p2-sub"));
  };
})();
