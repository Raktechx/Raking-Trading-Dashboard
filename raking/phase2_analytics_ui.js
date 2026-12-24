(() => {
  "use strict";
  const ui = window.RakingPhase2UI;
  if (!ui) return;
  const {el, card, list, select, table, fmt} = ui.helpers;
  const NS = "http://www.w3.org/2000/svg";
  const finite = Number.isFinite;
  const array = v => Array.isArray(v) ? v : [];
  const svgNode = (tag, attrs = {}, text = null) => {
    const node = document.createElementNS(NS, tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
    if (text !== null) node.textContent = String(text);
    return node;
  };
  const plot = (box, title, description, height=220) => {
    const svg = svgNode("svg", {viewBox: `0 0 640 ${height}`, width:"100%", height, role:"img",
      "aria-label":title + ". " + description, preserveAspectRatio:"xMidYMid meet"});
    svg.append(svgNode("title",{},title),svgNode("desc",{},description));
    box.append(svg);
    return svg;
  };
  function lineChart(parent,title,rows,key,unit){
    const box=card(parent,title), points=array(rows).filter(r=>finite(r[key]));
    if(!points.length){box.append(el("p","Unavailable: complete sample and recorded close order are required.","p2-sub"));return;}
    const vals=points.map(r=>r[key]), min=Math.min(0,...vals),max=Math.max(0,...vals);
    const range=max-min||1, x=i=>72+i*540/Math.max(points.length-1,1),y=v=>28+(max-v)*152/range;
    const svg=plot(box,title,`${points.length} ordered recorded close buckets; ${unit}; minimum ${fmt(Math.min(...vals))}, maximum ${fmt(Math.max(...vals))}.`);
    for(const value of [...new Set([min,0,max])]){
      svg.append(svgNode("line",{x1:72,x2:612,y1:y(value),y2:y(value),stroke:"currentColor","stroke-opacity":0.35}),
                 svgNode("text",{x:66,y:y(value)+4,"text-anchor":"end","font-size":11,fill:"currentColor"},fmt(value)));
    }
    svg.append(svgNode("polyline",{points:vals.map((v,i)=>`${x(i)},${y(v)}`).join(" "),
      stroke:"currentColor","stroke-width":2.5,fill:"none","stroke-linejoin":"round","stroke-linecap":"round"}));
    if(vals.length===1)svg.append(svgNode("circle",{cx:x(0),cy:y(vals[0]),r:4,fill:"currentColor"}));
    svg.append(svgNode("text",{x:72,y:202,"font-size":10,fill:"currentColor"},String(points[0].closed_at||"").slice(0,10)),
      svgNode("text",{x:612,y:202,"text-anchor":"end","font-size":10,fill:"currentColor"},String(points.at(-1).closed_at||"").slice(0,10)));
    box.append(el("p",`Latest ${unit}: ${fmt(vals.at(-1))}. Source: recorded close buckets.`,"p2-sub"));
  }
  function barChart(parent,title,rows,labelKey,valueKey,unit){
    const box=card(parent,title), points=array(rows).filter(r=>finite(r[valueKey]));
    if(!points.length){box.append(el("p","Unavailable: qualifying modeled net evidence is required.","p2-sub"));return;}
    const scale=Math.max(1,...points.map(r=>Math.abs(r[valueKey])));
    const height=Math.max(140,32+points.length*34), svg=plot(box,title,
      points.map(r=>`${r[labelKey]}: ${fmt(r[valueKey])} ${unit}`).join("; "),height);
    const zero=350;
    svg.append(svgNode("line",{x1:zero,x2:zero,y1:8,y2:height-12,stroke:"currentColor","stroke-opacity":0.5}));
    points.forEach((r,i)=>{
      const v=r[valueKey], width=Math.abs(v)*180/scale, y=20+i*34;
      svg.append(svgNode("text",{x:8,y:y+13,"font-size":12,fill:"currentColor"},r[labelKey]),
        svgNode("rect",{x:v<0?zero-width:zero,y,width,height:18,rx:3,fill:"currentColor","fill-opacity":v<0?0.4:0.75}),
        svgNode("text",{x:634,y:y+13,"text-anchor":"end","font-size":12,fill:"currentColor"},fmt(v)));
    });
  }
  const keys=["group","cohort","model","records","closed","priced_closed","days","sample_status","sample_reason",
    "net_pnl","expectancy","expectancy_r","ci_low","ci_high","profit_factor","win_rate_pct","max_drawdown",
    "max_win_streak","max_loss_streak"];
  const decorate=r=>({...r,insufficient_data:r.sample_status!=="complete_modeled_paper"});
  const identity=r=>`${r.group||"Unknown group"} / ${r.cohort||"Unknown cohort"} / ${r.model||"Unknown model"}`;
  const same=(a,b)=>a.group===b.group&&a.cohort===b.cohort&&a.model===b.model;
  ui.custom.analytics=(parent,data)=>{
    const d=data||{}, cohorts=array(d.cohorts), dims=d.dimensions||{};
    list(card(parent,"Paper analytics evidence"),{source_as_of:d.as_of,minimum_priced_closes:d.minimum_closed,
      status:d.status,ci_basis:"Day-block 95% mean modeled net R per trade",scope:"No pooling across cohorts or cost models"});
    table(parent,"Net results by recorded cohort",cohorts.map(decorate),keys);
    if(cohorts.length){
      const controls=el("div",null,"p2-controls"), [cl,c]=select("Chart cohort",cohorts.map((r,i)=>[String(i),identity(r)]));
      const [dl,dim]=select("Performance dimension",Object.keys(dims).map(k=>[k,k.replaceAll("_"," ")]));
      // Prefer an adequately sampled unblocked cohort for the first chart.
      const useful=cohorts.findIndex(r=>r.cohort==="unblocked-recorded"&&r.sample_status==="complete_modeled_paper");
      const adequate=cohorts.findIndex(r=>r.sample_status==="complete_modeled_paper");
      if(useful>=0||adequate>=0)c.value=String(useful>=0?useful:adequate);
      if(Object.prototype.hasOwnProperty.call(dims,"grade"))dim.value="grade";
      controls.append(cl,dl);parent.append(controls);
      const detail=el("div"), visual=el("div",null,"p2-grid");parent.append(detail,visual);
      const chosen=()=>cohorts[Number(c.value)]||cohorts[0];
      function drawDimension(){
        const row=chosen();
        const cells=array(dims[dim.value]).filter(r=>same(r,row)).map(r=>decorate({...r,
          dimension_value:r.dimension_value===null||r.dimension_value===undefined?"Unknown (not recorded)":r.dimension_value}));
        detail.replaceChildren();
        table(detail,`${dim.value.replaceAll("_"," ")} performance · ${identity(row)}`,cells,["dimension_value",...keys]);
      }
      function drawCharts(){
        const row=chosen();visual.replaceChildren();
        lineChart(visual,"Realized paper equity (INR)",row.equity_curve,"cumulative_net_pnl","INR");
        lineChart(visual,"Realized drawdown (INR)",row.equity_curve,"drawdown","INR");
        lineChart(visual,"Rolling expectancy (net R)",row.rolling_expectancy,"expectancy_r","R");
        barChart(visual,"Net R distribution",row.net_r_distribution,"bucket","count","closed trades");
        const drag=row.cost_drag?Object.entries(row.cost_drag).map(([k,v])=>({component:k.replaceAll("_"," "),amount:v})):[];
        barChart(visual,"Cost drag decomposition (INR)",drag,"component","amount","INR");
        const a11y=card(visual,"Chart evidence and export");
        list(a11y,{max_drawdown:row.max_drawdown,max_win_streak:row.max_win_streak,max_loss_streak:row.max_loss_streak,
          ordering_unavailable_reason:row.ordering_unavailable_reason,streak_unavailable_reason:row.streak_unavailable_reason});
        // Accessible tabular alternatives and explicit values, paginated/exportable.
        table(a11y,"Equity and drawdown values",array(row.equity_curve),["closed_at","trades","net_pnl","cumulative_net_pnl","drawdown"]);
        table(a11y,"Rolling expectancy values",array(row.rolling_expectancy),["closed_at","n","expectancy_inr","expectancy_r"]);
        table(a11y,"R distribution values",array(row.net_r_distribution),["bucket","count"]);
        table(a11y,"Cost components",drag,["component","amount"]);
      }
      c.addEventListener("change",()=>{drawDimension();drawCharts()});
      dim.addEventListener("change",drawDimension);drawDimension();drawCharts();
    }
    parent.append(el("p","Recorded paper and prospective shadow are not matched samples. Different CI units must not be compared as if equivalent. No automatic promotion.","p2-sub"));
    table(parent,"Recorded versus prospective shadow (separate evidence)",array(d.shadow_comparison).map(decorate),
      ["kind","label","group","cohort","model","n","days","net_pnl","sample_status","ci_low","ci_high","ci_basis","comparison_basis","promotion"]);
    if(array(d.limitations).length){const box=card(parent,"Analytics limitations"),ul=el("ul");d.limitations.forEach(v=>ul.append(el("li",v)));box.append(ul);}
  };
})();
