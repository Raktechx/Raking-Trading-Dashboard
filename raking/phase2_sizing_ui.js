(() => {
  "use strict";
  // Pure browser-side calculation, mirrored by phase2_sizing.calculate_sizing.
  function calculate(capital,risk,premium,lot,rates,slippage=.5){
    if(![capital,risk,premium,lot,slippage,rates?.fixed,rates?.buy_rate,rates?.sell_rate].every(Number.isFinite)||
       capital<0||risk<0||risk>100||premium<=0||!Number.isSafeInteger(lot)||lot<1||
       slippage<0||slippage>=100||rates.fixed<0||rates.buy_rate<0||rates.sell_rate<0||rates.sell_rate>=1)
      throw new Error("Invalid what-if inputs");
    const paid=premium*(1+slippage/100), received=premium*(1-slippage/100);
    const riskBudget=capital*(risk/100), budget=Math.min(capital,riskBudget);
    const perLot=paid*lot*(1+rates.buy_rate), fixed=rates.fixed;
    if(!Number.isFinite(perLot)||perLot<=0||budget/perLot>Number.MAX_SAFE_INTEGER)
      throw new Error("Sizing exceeds numeric range");
    const fees=(buy,sell,q)=>fixed+q*(buy*rates.buy_rate+sell*rates.sell_rate);
    const loss=n=>n?paid*n*lot+fees(paid,0,n*lot):0;
    let n=budget>=fixed?Math.max(0,Math.floor((budget-fixed)/perLot)):0;
    if(n&&loss(n)>budget)n--;
    if(loss(n+1)<=budget)n++;
    const q=n*lot;if(!Number.isSafeInteger(q))throw new Error("Quantity exceeds numeric range");
    const unchanged=q?fees(paid,received,q):0, maxLoss=loss(n);
    const be=q?maxLoss/(q*(1-slippage/100)*(1-rates.sell_rate)):null;
    const drag=q?(paid-received)*q+unchanged:0;
    if(![paid*q,maxLoss,drag,unchanged].every(Number.isFinite)||(be!==null&&!Number.isFinite(be)))
      throw new Error("Sizing exceeds numeric range");
    return {lots_allowed:n,quantity:q,capital_budget:capital,risk_budget:riskBudget,premium_paid:paid*q,
      max_loss:maxLoss,cost_drag:drag,fees_at_unchanged_premium:unchanged,break_even_premium:be,
      break_even_premium_move:be===null?null:be-premium,policy_option_lots:1,policy_swing_quantity:10};
  }
  if(typeof module==="object"&&module.exports)module.exports={calculate};
  if(typeof window==="undefined"||!window.RakingPhase2UI)return;
  const {custom,helpers:{el,card,list,select,input,fmt,action,getLocal,setLocal}}=window.RakingPhase2UI;
  custom.sizing=(parent,d)=>{
    parent.append(el("p","Paper what-if only. No orders, no broker connection, no trading decisions. Historical premium is not a live quote.","p2-sub"));
    const policy=card(parent,"Existing paper defaults");
    list(policy,{option_lots:d?.policy_option_lots??1,swing_shares:d?.policy_swing_quantity??10});
    const records=Array.isArray(d?.contracts)?d.contracts:[];
    if(!records.length){parent.append(el("p","No validated recorded option contracts with fee schedule available."));return;}
    const controls=card(parent,"What-if position sizing");
    const [cl,contract]=select("Recorded option contract",records.map(r=>[r.id,`${r.recorded_at} · ${r.contract||r.symbol+" "+r.side} · ${fmt(r.premium)} INR`]));
    const local=getLocal("sizingInputs",{});
    const [cal,capital]=input("Capital (INR)","number",local.capital??"");
    const [rl,risk]=input("Risk per trade (%)","number",local.risk??"1");
    capital.min="0";capital.step="any";risk.min="0";risk.max="100";risk.step="any";
    const status=el("p",null,"p2-sub");status.setAttribute("aria-live","polite");
    const evidence=el("div"), result=el("div");
    controls.append(cl,cal,rl,el("p","Capital and risk stay in this browser; not exported or sent to a server.","p2-sub"),action("Clear saved capital and risk",()=>{
      capital.value="";risk.value="1";setLocal("sizingInputs",{});draw();
    }),status,evidence,result);
    function draw(){
      evidence.replaceChildren();result.replaceChildren();
      const row=records.find(r=>r.id===contract.value);
      if(!row){status.textContent="No recorded contract selected.";return;}
      list(evidence,{contract:row.contract,recorded_at:row.recorded_at,premium_INR:row.premium,lot_size:row.lot_size,
        fee_schedule_date:row.trade_date,brokerage_round_trip:d.brokerage_round_trip,slippage_percent_per_side:d.slippage_pct});
      if(!capital.value.trim()||!risk.value.trim()){status.textContent="Enter capital and risk to calculate locally.";return;}
      try{
        const c=Number(capital.value),r=Number(risk.value);
        const out=calculate(c,r,row.premium,row.lot_size,row.fees,d.slippage_pct);
        setLocal("sizingInputs",{capital:capital.value,risk:risk.value});
        status.textContent="Hypothetical size: "+out.lots_allowed+" whole option lots. The existing policy remains one lot.";
        list(result,out);
        result.append(el("p","Max loss includes full premium, adverse entry slippage, and modeled closing-at-zero fees. Cost drag assumes an unchanged premium. Exercise fees and actual fills unavailable.","p2-sub"));
      }catch{status.textContent="Invalid or unsupported numeric inputs. No sizing calculated.";}
    }
    contract.addEventListener("change",draw);capital.addEventListener("input",draw);risk.addEventListener("input",draw);draw();
  };
})();
