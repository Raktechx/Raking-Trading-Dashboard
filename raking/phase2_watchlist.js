/* Browser-local watchlist/rule evaluation; no notifications, networking or orders. */
(function(global){
  "use strict";
  const KEY="raking.phase2.watchlist.v1", MAX_BYTES=100000, MAX_SYMBOLS=200, MAX_RULES=100;
  const INDICATORS=Object.freeze(["price","vwap","ema20","ema50","rsi2","volume_multiple"]);
  const OPS=Object.freeze([">",">=","<","<=","=="]);
  const exact=(obj,keys)=>obj && typeof obj==="object" && !Array.isArray(obj) && Object.keys(obj).length===keys.length && keys.every(k=>Object.prototype.hasOwnProperty.call(obj,k));
  const validSymbol=s=>typeof s==="string" && /^[A-Z0-9&.-]{1,32}$/.test(s);
  function validateRule(rule){
    if(!exact(rule,["symbol","indicator","operator","threshold"]) || !validSymbol(rule.symbol) || !INDICATORS.includes(rule.indicator) || !OPS.includes(rule.operator) || typeof rule.threshold!=="number" || !Number.isFinite(rule.threshold) || rule.threshold<0 || rule.threshold>1e9 || (rule.indicator==="rsi2" && rule.threshold>100)) throw new Error("Invalid paper rule");
    return {symbol:rule.symbol,indicator:rule.indicator,operator:rule.operator,threshold:rule.threshold};
  }
  function validate(data){
    if(!exact(data,["version","symbols","rules"]) || data.version!==1 || !Array.isArray(data.symbols) || !Array.isArray(data.rules) || data.symbols.length>MAX_SYMBOLS || data.rules.length>MAX_RULES || data.symbols.some(s=>!validSymbol(s)) || new Set(data.symbols).size!==data.symbols.length) throw new Error("Invalid watchlist");
    const rules=data.rules.map(validateRule);
    if(rules.some(r=>!data.symbols.includes(r.symbol)) || new Set(rules.map(r=>JSON.stringify(r))).size!==rules.length) throw new Error("Invalid watchlist rule set");
    return {version:1,symbols:[...data.symbols],rules};
  }
  function importJSON(text){
    if(typeof text!=="string" || new TextEncoder().encode(text).length>MAX_BYTES) throw new Error("Watchlist too large");
    return validate(JSON.parse(text));
  }
  function exportJSON(data){return JSON.stringify(validate(data));}
  function load(storage=global.localStorage){const raw=storage.getItem(KEY); return raw===null?{version:1,symbols:[],rules:[]}:importJSON(raw);}
  function save(data,storage=global.localStorage){const clean=validate(data); storage.setItem(KEY,exportJSON(clean));return clean;}
  function evaluate(rule,record,now=Date.now()){
    const r=validateRule(rule);
    const unknown=reason=>({status:"unavailable",reason,value:null});
    if(!record || record.symbol!==r.symbol || !record.indicators || !record.availability) return unknown("missing symbol observation");
    const value=record.indicators[r.indicator];
    if(typeof value!=="number" || !Number.isFinite(value) || value<0 || value>1e9 || (r.indicator==="rsi2" && value>100)) return unknown("missing or invalid indicator");
    if(record.availability[r.indicator]!=="current") return unknown("not a current indicator observation");
    if(typeof record.observed_at!=="string" || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|\+00:00)$/.test(record.observed_at)) return unknown("invalid timestamp");
    const stamp=Date.parse(record.observed_at), time=now instanceof Date?now.getTime():now;
    if(typeof time!=="number" || !Number.isFinite(time) || !Number.isFinite(stamp) || stamp>time) return unknown("invalid timestamp");
    if(time-stamp>900000) return unknown("stale indicator observation");
    const matches={">":value>r.threshold,">=":value>=r.threshold,"<":value<r.threshold,"<=":value<=r.threshold,"==":value===r.threshold}[r.operator];
    return {status:matches?"matched":"not_matched",reason:"paper rule comparison only",value};
  }
  function renderText(node,text){node.textContent=String(text);return node;}
  const api=Object.freeze({KEY,INDICATORS,OPS,validateRule,validate,importJSON,exportJSON,load,save,evaluate,renderText});
  if(typeof module==="object" && module.exports) module.exports=api;
  else global.RakingPhase2Watchlist=api;
})(typeof globalThis==="object"?globalThis:this);
