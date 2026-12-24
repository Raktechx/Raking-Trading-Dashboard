(() => {
  "use strict";
  const ui = window.RakingPhase2UI;
  if (!ui) return;
  const {el, card, list, select, fieldGroup, fmt, download, action} = ui.helpers;
  const ns = "http://www.w3.org/2000/svg";
  function node(tag, attrs, text) {
    const n = document.createElementNS(ns, tag);
    Object.entries(attrs || {}).forEach(([k, v]) => n.setAttribute(k, String(v)));
    if (text !== undefined) n.textContent = String(text);
    return n;
  }
  function chart(parent, data) {
    const p = Array.isArray(data?.points) ? data.points.filter(v =>
      [v.underlying, v.gross, v.net].every(Number.isFinite)) : [];
    if (!p.length) {
      parent.append(el("p", "Payoff not available: " + fmt(data?.reason), "p2-sub"));
      return;
    }
    const w=600, h=260;
    const lo=Math.min(...p.map(v=>v.underlying)), hi=Math.max(...p.map(v=>v.underlying));
    const bottom=Math.min(0,...p.flatMap(v=>[v.gross,v.net])), top=Math.max(0,...p.flatMap(v=>[v.gross,v.net]));
    const x=n=>52+(n-lo)/(hi-lo||1)*(w-72);
    const y=n=>16+(top-n)/(top-bottom||1)*(h-56);
    const svg=node("svg",{viewBox:"0 0 600 260",role:"img",width:"100%",
      "aria-label":`Expiry payoff in INR. Underlying ${fmt(lo)} to ${fmt(hi)}. Gross dashed; modeled net solid.`});
    svg.append(node("title",{},"Expiry payoff, gross and modeled net after costs"));
    svg.append(node("path",{d:`M52 ${y(0)} H580`,stroke:"currentColor",opacity:".65",fill:"none"}));
    if(Number.isFinite(data.net_break_even)&&data.net_break_even>=lo&&data.net_break_even<=hi)
      svg.append(node("path",{d:`M${x(data.net_break_even)} 16 V220`,stroke:"currentColor","stroke-dasharray":"3 4",fill:"none"}));
    for(const [key,dash,width] of [["gross","5 4",2],["net","none",3]])
      svg.append(node("polyline",{points:p.map(v=>`${x(v.underlying).toFixed(2)},${y(v[key]).toFixed(2)}`).join(" "),
        stroke:"currentColor","stroke-dasharray":dash,"stroke-width":width,fill:"none"}));
    svg.append(node("text",{x:52,y:246,fill:"currentColor","font-size":11},fmt(lo)),
      node("text",{x:580,y:246,"text-anchor":"end",fill:"currentColor","font-size":11},fmt(hi)),
      node("text",{x:48,y:16,"text-anchor":"end",fill:"currentColor","font-size":10},fmt(top)),
      node("text",{x:48,y:220,"text-anchor":"end",fill:"currentColor","font-size":10},fmt(bottom)));
    parent.append(svg,el("p","Dashed: gross. Solid: modeled net. Vertical marker: attainable net break-even.", "p2-sub"),
      action("Export selected payoff points JSON",()=>download("payoff-points.json",JSON.stringify(p,null,2),"application/json")));
    const detail=el("details");
    detail.append(el("summary","Numeric payoff points (accessible alternative)"));
    fieldGroup(detail,"Expiry payoff: underlying and INR",p);
    parent.append(detail);
  }
  ui.custom.workbench=(parent,d)=>{
    const records=Object.values(d||{}).filter(v=>v&&typeof v==="object"&&v.id);
    if(!records.length){parent.append(el("p","No validated paper signal details available."));return;}
    records.sort((a,b)=>String(b.timestamp).localeCompare(String(a.timestamp))||String(a.id).localeCompare(String(b.id)));
    const [label,chooser]=select("Inspect recorded signal",records.map(r=>[r.id,`${r.timestamp} · ${r.symbol} ${r.side} · ${r.grade||"Grade unavailable"}`]));
    const panel=el("div",null,"p2-grid");
    parent.append(label,panel);
    function draw(){
      const r=records.find(v=>v.id===chooser.value);
      if(!r)return;
      panel.replaceChildren();
      list(card(panel,"Recorded signal"),{symbol:r.symbol,side:r.side,timestamp:r.timestamp,grade:r.grade,score:r.score,
        strategy_id:r.strategy_id,strategy_name:r.strategy_name,setup:r.setup,rules_version:r.rules_version,
        numeric_score_breakdown:r.numeric_score_breakdown});
      fieldGroup(panel,"Recorded reasons",r.reasons);
      fieldGroup(panel,"Supporting evidence",r.supporting_notes);
      fieldGroup(panel,"Adverse evidence",r.adverse_notes);
      const conditions=card(panel,"Condition evidence");
      conditions.append(el("p",r.condition_evidence_available?"Recorded condition status only; observed values and thresholds unavailable.":"No explicit condition evidence available.","p2-sub"));
      fieldGroup(conditions,"Conditions",r.conditions);
      fieldGroup(panel,"Underlying price levels and target R",r.price_levels);
      fieldGroup(panel,"Option contract and target R",r.contract);
      list(card(panel,"Recorded costs and ledger outcomes"),{recorded_cost_estimate:r.recorded_cost_estimate,
        recorded_cost_basis:r.recorded_cost_basis,recorded_cost_unavailable_reason:r.recorded_cost_unavailable_reason,
        modeled_realized_fees:r.modeled_realized_fees,modeled_realized_slippage:r.modeled_realized_slippage,
        modeled_realized_net:r.modeled_realized_net});
      const p=card(panel,"Hypothetical expiry payoff");
      p.append(el("p",r.payoff.basis,"p2-sub"));
      list(p,{gross_break_even:r.payoff.gross_break_even,net_break_even:r.payoff.net_break_even,
        max_loss_premium:r.payoff.max_loss_premium,modeled_zero_exit_loss:r.payoff.modeled_zero_exit_loss,
        hypothetical_expiry_move_from_recorded_underlying:r.net_expiry_move_from_recorded_underlying,
        current_mark:r.payoff.current_mark,current_payoff:r.payoff.current_payoff});
      chart(p,r.payoff);
      fieldGroup(panel,"Recorded timeline (not delivery evidence)",r.timeline);
    }
    chooser.addEventListener("change",draw);draw();
  };
})();
