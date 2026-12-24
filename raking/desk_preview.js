(() => {
  'use strict';
  const one = s => document.querySelector(s);
  const head = one('header'), banner = one('.banner'), nav = one('#dashboard-nav');
  const tools = document.createElement('details');
  tools.className = 'desk-tools';
  tools.innerHTML = '<summary>Tools</summary><div id="phase2-experience-controls"></div>';
  const old = one('#phase2-experience-controls');
  if (old) tools.lastElementChild.replaceWith(old);
  tools.prepend(document.createElement('div'));
  tools.firstChild.append(one('.controls'), ...head.querySelectorAll('.subtitle'));
  one('.headline').append(tools);
  one('h1').textContent = 'Raking the Trader';
  one('h1').insertAdjacentHTML('afterbegin','<svg aria-hidden="true" viewBox="0 0 32 32"><path d="m6 22 7-8 4 4 9-10m-8 0h8v8" stroke="#172234" stroke-width="2.6" fill="none" stroke-linejoin="round"/></svg>');
  const trail = one('.trail');
  if (trail) {
    const points = trail.querySelector('polyline').points;
    const labels = JSON.parse(trail.dataset.labels);
    const marker = trail.querySelector('circle');
    const output = one('.ends output');
    let current = points.length - 1;
    const select = i => {
      current = Math.max(0, Math.min(i, points.length - 1));
      marker.setAttribute('cx',points[current].x);
      marker.setAttribute('cy',points[current].y);
      trail.setAttribute('aria-valuenow',current);
      trail.setAttribute('aria-valuetext',labels[current]);
      output.textContent = labels[current];
    };
    const inspect = e => {
      const x = new DOMPoint(e.clientX,e.clientY).matrixTransform(trail.getScreenCTM().inverse()).x;
      select(Math.round((x-5)/310*(points.length-1)));
    };
    trail.addEventListener('pointermove', inspect);
    trail.addEventListener('pointerdown', inspect);
    trail.addEventListener('keydown', e => {
      const keys = {ArrowLeft:current-1,ArrowRight:current+1,Home:0,End:points.length-1};
      if (Object.hasOwn(keys,e.key)) {e.preventDefault();select(keys[e.key]);}
    });
  }
  one('.eyebrow').textContent = 'Paper · Preview';
  const info = document.createElement('details');
  info.innerHTML = '<summary>Source details</summary>';
  info.append(...banner.querySelectorAll('p,.meta'));
  banner.append(info);
  const names = ['Overview','Signals','Ledger','Strategies','Swing','Research','System'];
  [...nav.children].slice(0,7).forEach((a,i)=>{a.textContent=names[i];});
  const menu = document.createElement('button');
  menu.textContent='All views';
  menu.setAttribute('aria-controls',nav.id);
  const setMenu = open => {
    menu.setAttribute('aria-expanded',String(open));
    nav.classList.toggle('expanded',open);
  };
  setMenu(false);
  menu.addEventListener('click',()=>setMenu(!nav.classList.contains('expanded')));
  banner.insertBefore(menu,info);
  const home = one('#section-0');
  const evidence = document.createElement('details');
  evidence.className='evidence';
  evidence.innerHTML='<summary>Session details &amp; system checks</summary>';
  evidence.append(...[...home.children].filter(el=>!el.classList.contains('desk')));
  home.append(evidence);
  // In a Streamlit srcdoc frame, relative links resolve against the host app.
  if (location.protocol === 'about:') {
    document.addEventListener('click', event => {
      const a = event.target.closest('a[href^="#"]');
      if (!a || event.defaultPrevented) return;
      event.preventDefault();
      const hash = a.getAttribute('href');
      if (location.hash !== hash) location.hash = hash;
      else document.getElementById(hash.slice(1))?.scrollIntoView();
    });
  }
  // Only filter the ledger. The charts above it retain their own labels and cohorts.
  document.querySelectorAll('.book').forEach(link => link.addEventListener('click', () => {
    const ledger = [...document.querySelectorAll('#section-2 .table-card')]
      .find(card => card.querySelector('h3').textContent === 'Paper ledger');
    if (!ledger) return;
    const group = ledger.querySelector('select[data-column="0"]');
    const cohort = ledger.querySelector('select[data-column="1"]');
    if (!group || !cohort) return;
    ledger.querySelector('input').value = '';
    ledger.querySelectorAll('select').forEach(select => {select.value='';});
    group.value = link.dataset.book;
    cohort.value = 'unblocked-recorded';
    group.dispatchEvent(new Event('change',{bubbles:true}));
    window.addEventListener('hashchange', () => {
      requestAnimationFrame(() => ledger.scrollIntoView());
    },{once:true});
  }));
  const update = () => {
    if (['#positions','#session-signals'].includes(location.hash)) {
      document.getElementById(location.hash.slice(1)).scrollIntoView();
      return;
    }
    setMenu(false);
    tools.open=false;
    const link = nav.querySelector('[aria-current=page]');
    if (link) nav.scrollLeft = link.offsetLeft - nav.offsetLeft - 12;
    if (location.hash !== '#main') window.scrollTo(0,0);
  };
  nav.addEventListener('click',e=>{
    if (e.target.closest('a')) setTimeout(update,0);
  });
  window.addEventListener('hashchange',update);
  document.addEventListener('keydown',e=>{
    if(e.altKey && e.key.toLowerCase()==='s') tools.open=true;
    if(e.key==='Escape'){tools.open=false;setMenu(false);}
  },true);
  tools.addEventListener('click',e=>{
    if(e.target.closest('.p2-search-results button')) tools.open=false;
  });
  let openBeforePrint=false;
  window.addEventListener('beforeprint',()=>{openBeforePrint=evidence.open;evidence.open=true;});
  window.addEventListener('afterprint',()=>{evidence.open=openBeforePrint;});
  update();
})();
