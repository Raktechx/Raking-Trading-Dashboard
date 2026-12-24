(() => {
  "use strict";
  const ui=window.RakingPhase2UI;
  if(!ui)return;
  const {el,card,list,select,table,fmt}=ui.helpers;
  const array=v=>Array.isArray(v)?v:[];
  const decorate=r=>({...r,insufficient_data:r.sample_status!==undefined&&r.sample_status!=="complete_modeled_paper"});
  const identity=r=>`${r.group}/${r.cohort}/${r.model}`;
  const stats=["records","closed","priced_closed","missing_closed","days","sample_status","sample_reason","gross_inr","slippage_inr","charges_inr",
    "net_inr","net_r_mean","profit_factor","win_rate_pct","ci_low","ci_high"];
  function heatmap(parent,rows){
    const box=card(parent,"Score cutoff × filter sensitivity heatmap");
    box.append(el("p","Net mean R/trade and 95% day-block CI. Each cell reports n; grey cells have insufficient or unavailable evidence. No parameters selected or promoted.","p2-sub"));
    if(!rows.length){box.append(el("p","No recorded sensitivity cells for this selection.","p2-sub"));return;}
    const cutoffs=[...new Set(rows.map(r=>r.score_cutoff))].sort((a,b)=>(a??-1)-(b??-1));
    const filters=[...new Set(rows.map(r=>r.filter))];
    const lookup=new Map(rows.map(r=>[`${r.score_cutoff}|${r.filter}`,r]));
    const wrap=el("div",null,"tablewrap");wrap.tabIndex=0;wrap.setAttribute("role","region");wrap.setAttribute("aria-label","Sensitivity heatmap");
    const t=el("table"),head=el("thead"),header=el("tr");
    const first=el("th","Score cutoff");first.scope="col";header.append(first);
    filters.forEach(f=>{const th=el("th",f.replaceAll("_"," "));th.scope="col";header.append(th)});head.append(header);
    const body=el("tbody");
    cutoffs.forEach(c=>{
      const tr=el("tr"),th=el("th",c===null?"No cutoff":`≥ ${c}`);th.scope="row";tr.append(th);
      filters.forEach(f=>{
        const r=lookup.get(`${c}|${f}`),td=el("td");
        if(!r||r.sample_status!=="complete_modeled_paper"||!Number.isFinite(r.net_r_mean)){
          td.dataset.insufficient="true";td.classList.add("p2-sub");td.textContent=r?`Insufficient data (n=${fmt(r.n)})`:"Unavailable";
        }else{
          td.dataset.sign=r.net_r_mean>0?"positive":r.net_r_mean<0?"negative":"zero";
          td.append(el("strong",`${r.net_r_mean>0?"+":""}${fmt(r.net_r_mean)} R`),
            el("p",`n=${fmt(r.n)}; CI [${fmt(r.ci_low)}, ${fmt(r.ci_high)}]`,"p2-sub"));
        }
        tr.append(td);
      });body.append(tr);
    });
    t.append(head,body);wrap.append(t);box.append(wrap);
  }
  ui.custom.lab=(parent,data)=>{
    const d=data||{}, dates=array(d.replay_days), sensitivity=array(d.sensitivity), replay=array(d.day_replay), individual=array(d.record_replay);
    parent.append(el("p",d.banner||"Research only, not a recommendation","p2-value"));
    list(card(parent,"Fixed research evidence"),{source_as_of:d.as_of,train_start:d.train_start,train_end:d.train_end,
      heldout_start:d.heldout_start,minimum_priced_closes:d.minimum_closed,status:d.status,future_records_excluded:d.future_record_count});
    parent.append(el("p","Daily / individual figures reprice already recorded premium pairs at selected adverse slippage. They do not reconstruct missing fills, run new strategies, or imply statistical performance for thin daily samples.","p2-sub"));
    const replayControls=el("div",null,"p2-controls");
    const [dateLabel,date]=select("Replay signal date",dates.slice().reverse().map(x=>[x,x]));
    const [slipLabel,slip]=select("Replay slippage per side",[["0","0%"],["0.5","0.5%"],["1","1%"]]);
    slip.value="0.5";replayControls.append(dateLabel,slipLabel);parent.append(replayControls);
    const replayView=el("div");parent.append(replayView);
    function drawReplay(){
      replayView.replaceChildren();
      const selected=replay.filter(r=>r.day===date.value&&r.slippage_per_side_pct===Number(slip.value));
      const records=individual.filter(r=>r.day===date.value&&r.slippage_per_side_pct===Number(slip.value));
      table(replayView,"Selected-day recorded paper totals",selected.map(r=>decorate({...r,strategy_id:r.strategy_id??"Unknown (not recorded)"})),
        ["day","split","group","cohort","model","strategy_id","slippage_per_side_pct",...stats]);
      table(replayView,"Individual recorded outcome replay",records.map(r=>({...r,strategy_id:r.strategy_id??"Unknown (not recorded)"})),
        ["id","symbol","group","cohort","strategy_id","status","slippage_per_side_pct","gross_inr","slippage_inr","charges_inr","net_inr","net_r","missing_reason"]);
    }
    date.addEventListener("change",drawReplay);slip.addEventListener("change",drawReplay);drawReplay();
    const researchControls=el("div",null,"p2-controls");
    const [splitLabel,split]=select("Research split",[["train","Training (fixed)"],["heldout","Held-out (fixed)"]]);
    const groups=[...new Map(sensitivity.map(r=>[identity(r),r])).keys()];
    const [groupLabel,group]=select("Research cohort",groups.map(x=>[x,x]));
    const useful=sensitivity.find(r=>r.split==="train"&&r.cohort==="unblocked-recorded"&&r.sample_status==="complete_modeled_paper");
    if(useful)group.value=identity(useful);
    const [caseLabel,costCase]=select("Sensitivity slippage per side",[["0","0%"],["0.5","0.5%"],["1","1%"]]);costCase.value="0.5";
    researchControls.append(splitLabel,groupLabel,caseLabel);parent.append(researchControls);
    const studyView=el("div");parent.append(studyView);
    function drawStudy(){
      studyView.replaceChildren();
      const rows=sensitivity.filter(r=>r.split===split.value&&identity(r)===group.value&&r.slippage_per_side_pct===Number(costCase.value));
      heatmap(studyView,rows);
      table(studyView,"Sensitivity cell evidence and export",rows.map(decorate),
        ["split","group","cohort","model","score_cutoff","filter","pool_records","unknown_filter_evidence","slippage_per_side_pct",...stats]);
    }
    split.addEventListener("change",drawStudy);group.addEventListener("change",drawStudy);costCase.addEventListener("change",drawStudy);drawStudy();
    parent.append(el("p","Swing archive is separate shadow coverage only. Verified equity costs and net results are unavailable; no legacy cost proxy is relabeled as net.","p2-sub"));
    table(parent,"Archived swing variant coverage",array(d.swing_archive).map(decorate),["split","variant","source_as_of","slippage_per_side_pct","eligible_signals","attempted","closed","not_filled","unresolved","signal_days_closed","sample_status","sample_reason","net_inr","ci_low","ci_high","promotion"]);
    if(array(d.limitations).length){const box=card(parent,"Replay limitations"),ul=el("ul");d.limitations.forEach(v=>ul.append(el("li",v)));box.append(ul);}
  };
})();
