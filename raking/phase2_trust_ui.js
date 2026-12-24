(() => {
  "use strict";
  const ui=window.RakingPhase2UI;if(!ui)return;
  const {card,list,table,el,fieldGroup}=ui.helpers;
  ui.custom.trust=(parent,data)=>{
    const source=table(parent,"Sources and observation ages",data.sources||[]);
    source.dataset.p2Source="Recorded source metadata";source.dataset.p2Observed="";source.dataset.p2Status="unavailable";
    fieldGroup(parent,"Reconciliation",data.reconciliation||{});
    fieldGroup(parent,"Data quality log",data.quality_log||[]);
    const b=card(parent,"Build and rollback");
    const build=data.build||{};
    list(b,Object.fromEntries(Object.entries(build).filter(([k])=>!["changelog","rollback_path"].includes(k))));
    if(build.rollback_path==="../RUNBOOK.md"){
      const a=el("a","Operations runbook and rollback instructions");a.href="../RUNBOOK.md";b.append(a);
    }
    fieldGroup(parent,"Changelog (recorded)",build.changelog||[]);
    fieldGroup(parent,"Evidence notices",data.notices||[]);
  };
})();
