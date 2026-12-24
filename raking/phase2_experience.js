/* Stage-only enhancement. No third-party requests or private data transmission. */
(() => {
  'use strict';
  if (document.getElementById('p2-global-search')) return;
  const page = document.documentElement;
  const nav = [...document.querySelectorAll('#dashboard-nav a[href^="#"]')];
  const sections = [...document.querySelectorAll('main section[data-section]')];
  const header = document.querySelector('header');
  if (!header || !sections.length) return;
  const KEY = 'raking.phase2.experience.v1';
  const themes = ['auto', 'light', 'dark'];
  const densities = ['comfortable', 'compact'];
  const media = window.matchMedia('(prefers-color-scheme: light)');
  let prefs = {theme: 'auto', density: 'comfortable', large: false, view: null};
  const shortText = (v, n = 120) => typeof v === 'string' && v.length <= n ? v : '';
  function validView(value) {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return null;
    if (!sections.some(s => s.dataset.section === value.section)) return null;
    const filters = {};
    if (value.filters && typeof value.filters === 'object' && !Array.isArray(value.filters)) {
      for (const [key, row] of Object.entries(value.filters).slice(0, 150)) {
        if (!/^[a-zA-Z0-9_-]{1,100}$/.test(key) || !row || !Array.isArray(row.selects)) continue;
        filters[key] = {query: shortText(row.query), selects: row.selects.slice(0, 40).map(x => shortText(x))};
      }
    }
    return {section: value.section, filters};
  }
  try {
    const raw = localStorage.getItem(KEY);
    if (raw && raw.length <= 50000) {
      const stored = JSON.parse(raw);
      if (stored && typeof stored === 'object') {
        prefs.theme = themes.includes(stored.theme) ? stored.theme : prefs.theme;
        prefs.density = densities.includes(stored.density) ? stored.density : prefs.density;
        prefs.large = stored.large === true;
        prefs.view = validView(stored.view);
      }
    }
  } catch (_) { /* Storage blocked or invalid. Defaults remain safe. */ }
  const savePrefs = () => {
    try { localStorage.setItem(KEY, JSON.stringify(prefs)); return true; }
    catch (_) { return false; }
  };
  function node(tag, text, attrs = {}) {
    const el = document.createElement(tag);
    if (text !== null) el.textContent = text;
    for (const [name, value] of Object.entries(attrs)) el.setAttribute(name, String(value));
    return el;
  }
  const controls = document.getElementById('phase2-experience-controls') || node('div', null, {id:'phase2-experience-controls'});
  if (!controls.isConnected) header.insertBefore(controls, document.getElementById('dashboard-nav') || null);
  controls.classList.add('p2-experience-controls');
  const makeSelect = (title, id, choices) => {
    const label = node('label', title, {for:id});
    const select = node('select', null, {id});
    for (const choice of choices) select.append(node('option', choice[0], {value:choice[1]}));
    label.append(select); controls.append(label);
    return select;
  };
  const theme = makeSelect('Theme', 'p2-theme', [['Auto','auto'],['Light','light'],['Dark','dark']]);
  const density = makeSelect('Density', 'p2-density', [['Comfortable','comfortable'],['Compact','compact']]);
  const textLabel = node('label', null, {for:'p2-large'});
  const large = node('input', null, {type:'checkbox',id:'p2-large'});
  textLabel.append(large, document.createTextNode(' Large text'));
  controls.append(textLabel);
  const save = node('button', 'Save view', {type:'button', id:'p2-save-view'});
  const restore = node('button', 'Restore view', {type:'button', id:'p2-restore-view'});
  const clear = node('button', 'Clear saved view', {type:'button', id:'p2-clear-view'});
  const print = node('button', 'Print daily report', {type:'button', id:'p2-print-today'});
  const notice = node('p', '', {id:'p2-experience-status', role:'status', 'aria-live':'polite'});
  const networkStatus = node('p', '', {id:'p2-network-status', role:'status', 'aria-live':'polite'});
  controls.append(save, restore, clear, print, notice, networkStatus);
  function applyPrefs() {
    const light = prefs.theme === 'light' || (prefs.theme === 'auto' && media.matches);
    page.dataset.theme = light ? 'light' : 'dark';
    page.dataset.p2Density = prefs.density;
    page.dataset.p2Large = String(prefs.large);
    theme.value = prefs.theme; density.value = prefs.density; large.checked = prefs.large;
    const old = document.getElementById('theme-toggle');
    if (old) { old.textContent = light ? 'Dark theme' : 'Light theme'; old.setAttribute('aria-pressed', String(light)); }
    restore.disabled = !prefs.view; clear.disabled = !prefs.view;
  }
  theme.addEventListener('change', () => { prefs.theme = theme.value; applyPrefs(); savePrefs(); });
  density.addEventListener('change', () => { prefs.density = density.value; applyPrefs(); savePrefs(); });
  large.addEventListener('change', () => { prefs.large = large.checked; applyPrefs(); savePrefs(); });
  media.addEventListener('change', () => { if (prefs.theme === 'auto') applyPrefs(); });
  // Phase-1 button toggles first (our script follows the Phase-1 script).
  document.getElementById('theme-toggle')?.addEventListener('click', () => {
    prefs.theme = page.dataset.theme === 'light' ? 'light' : 'dark'; applyPrefs(); savePrefs();
  });
  function tableCards() { return [...document.querySelectorAll('.table-card[data-export], .p2-table[data-p2-export]')]; }
  const exportId=t=>t.dataset.export||t.dataset.p2Export;
  function activeSection() {
    return sections.find(s => '#' + s.id === location.hash) || sections.find(s => !s.hidden) || sections[0];
  }
  function jump(section) {
    if (!section) return;
    if (location.hash !== '#' + section.id) location.hash = section.id;
  }
  function fire(el, type) { if (el) el.dispatchEvent(new Event(type, {bubbles:true})); }
  save.addEventListener('click', () => {
    const filters = {};
    for (const table of tableCards().slice(0, 150)) {
      if (!/^[A-Za-z0-9_-]{1,100}$/.test(exportId(table))) continue;
      filters[exportId(table)] = {query: shortText(table.querySelector('input[type="search"]')?.value),
        selects: [...table.querySelectorAll('select[data-column]')].slice(0,40).map(x => shortText(x.value))};
    }
    prefs.view = validView({section:activeSection().dataset.section, filters});
    const stored = savePrefs(); applyPrefs();
    notice.textContent = stored ? 'View and filters saved only on this browser.' : 'View saved for this tab; browser storage unavailable.';
  });
  restore.addEventListener('click', () => {
    if (!prefs.view) return;
    jump(sections.find(s => s.dataset.section === prefs.view.section));
    for (const table of tableCards()) {
      const saved = prefs.view.filters[exportId(table)];
      if (!saved) continue;
      const query = table.querySelector('input[type="search"]');
      if (query) { query.value = saved.query; fire(query,'input'); }
      [...table.querySelectorAll('select[data-column]')].forEach((el, i) => {
        const value = saved.selects[i] || '';
        el.value = [...el.options].some(o => o.value === value) ? value : '';
        fire(el,'change');
      });
    }
    notice.textContent = 'Saved view restored; values not present in this snapshot were skipped.';
  });
  clear.addEventListener('click', () => { prefs.view = null; savePrefs(); applyPrefs(); notice.textContent = 'Saved view cleared.'; });
  print.addEventListener('click', () => {
    page.dataset.p2Print = 'today';
    try { window.print(); } finally { delete page.dataset.p2Print; }
  });
  window.addEventListener('afterprint', () => { delete page.dataset.p2Print; });
  applyPrefs();

  // Global search spans all public rendered sections and tables, independent
  // of current filters. No search terms are sent or stored automatically.
  const searchBox = node('div', null, {class:'p2-search-box'});
  const searchLabel = node('label', 'Global search', {for:'p2-global-search'});
  const search = node('input', null, {type:'search', id:'p2-global-search', placeholder:'Symbol, signal, trade…', maxlength:120,
    'aria-controls':'p2-search-results', 'aria-describedby':'p2-search-help'});
  const help = node('p', 'Alt+S: search · Alt+←/→: sections · Alt+T: theme', {id:'p2-search-help', class:'detail'});
  const results = node('ul', null, {id:'p2-search-results', class:'p2-search-results', 'aria-label':'Search results'});
  const count = node('p', 'Type at least two characters.', {role:'status', 'aria-live':'polite'});
  searchBox.append(searchLabel, search, help, count, results); controls.append(searchBox);
  let searchTimer = 0;
  function updateSearch() {
    results.replaceChildren();
    const raw = search.value.trim(), q = raw.toLocaleLowerCase();
    if (q.length < 2) { count.textContent = 'Type at least two characters.'; return; }
    let hits = 0;
    function addResult(section, text, table = null) {
      hits++;
      if (hits > 30) return;
      const li = node('li', null), button = node('button', text.slice(0,200), {type:'button'});
      li.append(button); results.append(li);
      button.addEventListener('click', () => {
        jump(section);
        if (table) {
          table.querySelectorAll('select[data-column]').forEach(el => { el.value=''; fire(el,'change'); });
          const input = table.querySelector('input[type="search"]');
          if (input) { input.value=raw; fire(input,'input'); }
        }
        const target = table || section;
        window.setTimeout(() => { target.scrollIntoView({block:'start',behavior:'instant'});
          const heading=target.querySelector('h2,h3'); if (heading) { heading.setAttribute('tabindex','-1'); heading.focus({preventScroll:true}); } },0);
      });
    }
    for (const section of sections) {
      const title = section.querySelector('h2')?.textContent || section.dataset.section;
      if (title.toLocaleLowerCase().includes(q)) addResult(section, title);
      for (const table of section.querySelectorAll('.table-card,.p2-table')) {
        const name = table.querySelector('h3')?.textContent || 'Table';
        if (name.toLocaleLowerCase().includes(q)) addResult(section, title+' · '+name);
        for (const row of table.querySelectorAll('tbody tr[data-row]')) {
          if (row.textContent.toLocaleLowerCase().includes(q)) {
            const preview = [...row.cells].slice(0,5).map(c=>c.textContent.trim().slice(0,32)).join(' | ');
            addResult(section, title+' · '+name+' · '+preview, table);
          }
        }
      }
    }
    // Lazy detail panels need a model-backed search, not a scan of
    // only the currently paginated DOM. No browser-local notes are searched.
    const wb=window.RakingPhase2Data?.packages?.workbench||{};
    const wbSection=sections.find(x=>x.dataset.section==="phase2-workbench");
    if(wbSection)for(const record of Object.values(wb)){
      const name=[record.symbol,record.id,record.side,record.timestamp].join(" ");
      if(!name.toLocaleLowerCase().includes(q))continue;
      hits++;if(hits>30)continue;
      const li=node("li",null),b=node("button","Signal workbench · "+name.slice(0,140),{type:"button"});
      li.append(b);results.append(li);b.addEventListener("click",()=>{
        jump(wbSection);setTimeout(()=>{
          const sel=wbSection.querySelector("select");if(sel){sel.value=record.id;fire(sel,"change");sel.focus();}
        },50);
      });
    }
    count.textContent = hits === 0 ? 'No matches in this public snapshot.' : hits+' matches'+(hits>30?' · first 30 shown':'');
  }
  search.addEventListener('input', () => { clearTimeout(searchTimer); searchTimer = window.setTimeout(updateSearch,120); });
  window.addEventListener('keydown', event => {
    if (event.defaultPrevented || event.repeat || event.ctrlKey || event.metaKey || !event.altKey) return;
    if (event.target instanceof HTMLElement && (event.target.isContentEditable || ['INPUT','SELECT','TEXTAREA'].includes(event.target.tagName))) return;
    const key=event.key.toLowerCase();
    if (key==='s') {event.preventDefault();search.focus();}
    if (key==='t') {event.preventDefault();prefs.theme=themes[(themes.indexOf(prefs.theme)+1)%themes.length];applyPrefs();savePrefs();}
    if (key==='arrowleft'||key==='arrowright') {event.preventDefault();
      const i=sections.indexOf(activeSection()), next=(i+(key==='arrowright'?1:-1)+sections.length)%sections.length;
      jump(sections[next]);nav[next]?.focus();}
  });

  // JSON table export parallels Phase-1 CSV, preserving null/number semantics.
  for (const table of tableCards()) {
    const tools = table.querySelector('.tabletools');
    if (!tools) continue;
    const button=node('button','Export JSON',{type:'button',class:'p2-json-export'});tools.append(button);
    button.addEventListener('click',()=>{
      const columns=[...table.querySelectorAll('thead th')].map(x=>x.textContent);
      const rows=[...table.querySelectorAll('tbody tr[data-row]')].filter(x=>!x.hidden).map(r=>[...r.cells].map(c=>{
        if(c.dataset.null==='true')return null;
        if(c.dataset.numeric==='true'){const v=Number(c.textContent);return Number.isFinite(v)?v:null;}
        return c.textContent;
      }));
      const url=URL.createObjectURL(new Blob([JSON.stringify({columns,rows},null,2)],{type:'application/json'}));
      const link=node('a',null,{href:url,download:(/^[A-Za-z0-9_-]{1,100}$/.test(exportId(table))?exportId(table):'table')+'.json'});
      link.click();window.setTimeout(()=>URL.revokeObjectURL(url),1000);
    });
  }

  // Individual badges never treat a build timestamp or global health as a
  // widget-specific observation. Builders supply verified source attributes.
  function refreshBadges() {
    const widgets=[...new Set(document.querySelectorAll('main .card, main [data-p2-widget]'))];
    for (const widget of widgets) {
      let tag=widget.querySelector(':scope > .p2-freshness');
      if(!tag){tag=node('p','',{class:'p2-freshness'});widget.prepend(tag);}
      const source=shortText(widget.dataset.p2Source)||'Source not declared';
      const observed=widget.dataset.p2Observed||'', threshold=Number(widget.dataset.p2Threshold||900);
      const maxAge=Number.isFinite(threshold)&&threshold>0?threshold:900;
      const age=/^\d{4}-\d{2}-\d{2}T.*(?:Z|[+-]\d{2}:\d{2})$/.test(observed)?(Date.now()-Date.parse(observed))/1000:NaN;
      const state=widget.dataset.p2Status;
      const unavailable=state==='unavailable'||state==='error';
      const validAge=Number.isFinite(age)&&age>=0;
      const freshness=unavailable?'unavailable':!validAge?'unknown':(age>maxAge||state==='stale')?'stale':'current';
      tag.dataset.status=freshness;
      tag.textContent=source+' · '+freshness+' · '+(validAge?Math.floor(age/60)+'m old':'age unknown')+' · stale after '+Math.floor(maxAge/60)+'m';
    }
  }
  refreshBadges();window.addEventListener("rakingPhase2Rendered",refreshBadges);window.setInterval(refreshBadges,15000);
  function onlineState() {networkStatus.textContent=navigator.onLine?'Offline-capable staged view; observation timestamps remain authoritative.':'Offline · cached staging data may be stale. Observation timestamps remain authoritative.';}
  window.addEventListener('online',onlineState);window.addEventListener('offline',onlineState);onlineState();
  // Only register on the intended staging route and a secure same-origin
  // context. Never register on the original dashboard root or file://.
  if (window.isSecureContext && 'serviceWorker' in navigator && /\/next\/(?:index\.html)?$/.test(location.pathname)) {
    const version=page.dataset.phase2CacheVersion||'';
    const cacheQuery=/^[0-9a-f]{64}$/.test(version)?'?v='+version:'';
    navigator.serviceWorker.register('./service-worker.js'+cacheQuery,{scope:'./'}).catch(()=>{
      networkStatus.textContent='Offline installation unavailable here; ordinary staged view remains usable.';
    });
  }
})();
