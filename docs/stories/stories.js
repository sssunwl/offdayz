/* 旅行筆記:過期標示＋分類篩選。沒有 JS 時全部照常顯示。 */
(()=>{
  const today=SoSol.todayISO();
  document.querySelectorAll('.st-card[data-until]').forEach(c=>{
    if(c.dataset.until<today)c.querySelector('.st-pic').insertAdjacentHTML('beforeend','<span class="st-over">已結束</span>');
  });
  document.querySelectorAll('[data-ended]').forEach(p=>{p.hidden=p.dataset.ended>=today;});
  const btns=[...document.querySelectorAll('.st-filter button')];
  btns.forEach(b=>b.addEventListener('click',()=>{
    btns.forEach(x=>{x.classList.toggle('on',x===b);x.setAttribute('aria-pressed',x===b);});
    document.querySelectorAll('.st-card').forEach(c=>{c.hidden=b.dataset.f!=='all'&&c.dataset.series!==b.dataset.f;});
  }));
})();
