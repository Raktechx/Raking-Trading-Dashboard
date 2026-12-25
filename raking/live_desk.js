'use strict';
const views=[...document.querySelectorAll('main>section[data-page]')];
const links=[...document.querySelectorAll('nav.bottom a')];
const byId=id=>document.getElementById(id);
function showPage(hash){
 const target=views.find(e=>e.id===hash)||views[0];
 views.forEach(v=>v.hidden=v!==target);
 links.forEach(a=>a.getAttribute('href')==='#'+target.id?a.setAttribute('aria-current','page'):a.removeAttribute('aria-current'));
}
function navigate(){showPage(location.hash.slice(1));}
window.addEventListener('hashchange',navigate);navigate();
links.forEach(a=>a.addEventListener('click',event=>{
 event.preventDefault();const id=a.getAttribute('href').slice(1);showPage(id);
 if(location.protocol==='http:'||location.protocol==='https:')history.replaceState(null,'','#'+id);
 window.scrollTo(0,0);
}));
document.querySelector('.skip').addEventListener('click',event=>{event.preventDefault();document.getElementById('main').focus();});
document.querySelectorAll('[data-review]').forEach(b=>b.addEventListener('click',()=>{
 document.querySelectorAll('[data-review]').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));
 document.querySelectorAll('[data-review-panel]').forEach(p=>p.hidden=p.dataset.reviewPanel!==b.dataset.review);
}));
document.querySelectorAll('[data-journal-date]').forEach(button=>button.addEventListener('click',()=>{
 const date=button.dataset.journalDate;
 document.querySelectorAll('[data-journal-date]').forEach(b=>b.setAttribute('aria-pressed',String(b===button)));
 document.querySelectorAll('[data-journal-detail]').forEach(d=>d.hidden=d.dataset.journalDetail!==date);
 document.getElementById('journal-instruction').hidden=true;
 document.querySelector('[data-journal-detail="'+date+'"]').scrollIntoView({block:'nearest'});
}));
function elapsed(stamp){if(!stamp)return null;const ms=Date.now()-Date.parse(stamp);return Number.isFinite(ms)&&ms>=0?Math.floor(ms/1000):null;}
function hhmm(stamp){if(!stamp||!Number.isFinite(Date.parse(stamp)))return 'Unavailable';return new Intl.DateTimeFormat('en-IN',{timeZone:'Asia/Kolkata',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'}).format(new Date(stamp))}
function istDay(epoch){if(!Number.isFinite(epoch))return '';const p=Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date(epoch)).filter(x=>x.type!=='literal').map(x=>[x.type,x.value]));return p.year+'-'+p.month+'-'+p.day;}
function update(){
 const banner=byId('market-banner'), market=banner.dataset.market, seconds=elapsed(banner.dataset.scan), source=elapsed(banner.dataset.source);
 const sameDay=banner.dataset.reported&&istDay(Date.parse(banner.dataset.reported))===istDay(Date.now());
 const stale=market==='open'&&(!sameDay||seconds===null||seconds>180||source===null||source>180||banner.dataset.fresh!=='true');
 banner.className='banner '+(stale?'stale':sameDay&&market==='closed'?'closed':!sameDay||market==='unknown'?'unknown':'');
 byId('market-state').textContent=stale?'DATA MAY BE OLD':sameDay&&market==='closed'?'MARKET CLOSED':sameDay&&market==='open'?'MARKET OPEN':'MARKET STATUS UNKNOWN';
 byId('market-time').textContent=hhmm(banner.dataset.scan)+(sameDay&&market==='closed'&&banner.dataset.scan?' · '+istDay(Date.parse(banner.dataset.scan)):seconds!==null?' · '+seconds.toLocaleString('en-IN')+' s ago':'');
 byId('market-caption').textContent=stale?'Data may be old. Do not treat historical cards as a current alert.':sameDay&&market==='closed'?'Market closed, last scan '+hhmm(banner.dataset.scan):sameDay&&market==='open'?'Last recorded scan. No real orders.':'Latest recorded state is not a current market status.';
 const actionable=sameDay&&market==='open'&&!stale;
 byId('active-cards').hidden=!actionable;
 byId('active-stale').hidden=actionable||banner.dataset.active==='0';
 byId('active-empty').hidden=banner.dataset.active!=='0';
 const knownEmpty=actionable||(sameDay&&market==='closed');
 byId('empty-title').textContent=knownEmpty?'No signal right now.':'Signal status unavailable.';
 byId('empty-detail').textContent=knownEmpty?'A signal needs every check to pass.':'No current source evidence. Historical records remain in Trades.';
 document.querySelectorAll('[data-option-mark]').forEach(el=>{
   const a=elapsed(el.dataset.optionMark);
   const fresh=actionable&&a!==null&&a<=180;
   el.querySelectorAll('[data-current]').forEach(v=>v.hidden=!fresh);
   el.querySelectorAll('[data-unavailable-current]').forEach(v=>v.hidden=fresh);
   el.querySelectorAll('[data-mark-label]').forEach(v=>v.textContent=fresh?'Recorded mark '+el.dataset.markValue+' · '+hhmm(el.dataset.optionMark):'Last recorded mark '+el.dataset.markValue+' · '+hhmm(el.dataset.optionMark)+' · not current');
 });
 // Historic reports/positions still visible; never masquerade as today's records.
 const todaySameDay=banner.dataset.day===istDay(Date.now())&&sameDay;
 const todayCurrent=todaySameDay&&((actionable&&banner.dataset.todayState==='current')||
   (market==='closed'&&banner.dataset.todayState==='closed-observed'));
 byId('today-stale').hidden=todayCurrent;
 byId('today-metrics').hidden=!todayCurrent;
 byId('today-stale').textContent=todaySameDay&&banner.dataset.todayState==='no-session-evidence'
   ?'No scan recorded today. See dated reports.'
   :stale?'Today’s session data may be old. See dated reports.'
   :'Today’s session evidence is unavailable. See dated reports.';
 document.querySelectorAll('[data-check-at]').forEach(el=>{
   const a=elapsed(el.dataset.checkAt);el.textContent=a===null?'Checklist unavailable':hhmm(el.dataset.checkAt)+(a>180?' · historical / stale':' · recorded');
 });
}
update();setInterval(update,1000);
const query=byId('trade-search'),book=byId('trade-book'),cohort=byId('trade-cohort');
function filterTrades(){const q=query.value.trim().toLowerCase();let n=0;
 document.querySelectorAll('[data-trade]').forEach(el=>{
   const show=(!q||el.dataset.search.toLowerCase().includes(q))&&(!book.value||el.dataset.group===book.value)&&(!cohort.value||el.dataset.cohort===cohort.value);
   el.hidden=!show;if(show&&el.tagName==='TR')n++;
 });
 byId('trade-count').textContent=n+' matching recorded rows';
}
[query,book,cohort].forEach(e=>e.addEventListener('input',filterTrades));filterTrades();
