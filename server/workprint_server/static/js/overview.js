// Vue d'ensemble : filtres, menu des outils, ouverture d'une ligne.
(function () {
  var f = 'all', tool = '';
  var rows = document.querySelectorAll('.zq-rw');
  var count = document.getElementById('zq-count'), none = document.querySelector('.zq-none');
  function panel(r) { return document.getElementById('zq-p' + r.dataset.i); }
  function btn(r) { return r.querySelector('.zq-cv button'); }
  function show(r, open) {
    r.classList.toggle('open', open); panel(r).classList.toggle('open', open);
    btn(r).setAttribute('aria-expanded', open ? 'true' : 'false');
  }
  function apply() {
    var n = 0;
    rows.forEach(function (r) {
      var ok = (f === 'all' || r.dataset[f] === '1') && (!tool || r.dataset.tools.split('|').indexOf(tool) >= 0);
      r.style.display = ok ? '' : 'none';
      if (ok) n++; else show(r, false);
    });
    if (none) none.hidden = n > 0;
    if (count) count.textContent = n === 0 ? 'Aucun trajet affiché' : n === 1 ? '1 trajet affiché' : n + ' trajets affichés';
  }
  function toggle(r) {
    var open = !r.classList.contains('open');
    rows.forEach(function (o) { show(o, false); });
    if (open) show(r, true);
  }
  rows.forEach(function (r) {
    r.addEventListener('click', function (e) { if (!e.target.closest('.zq-cv button')) toggle(r); });
    btn(r).addEventListener('click', function () { toggle(r); });
  });
  function press(group, b) {
    group.forEach(function (o) { o.classList.toggle('on', o === b); o.setAttribute('aria-pressed', o === b ? 'true' : 'false'); });
  }
  var chips = document.querySelectorAll('.zq-chips [data-f]');
  chips.forEach(function (b) {
    b.addEventListener('click', function () { f = b.dataset.f; press(chips, b); apply(); });
  });
  var menu = document.querySelector('.zq-mn'), tb = document.querySelector('.zq-tool');
  if (tb) {
    var items = menu.querySelectorAll('button');
    function setOpen(open, focus) {
      menu.classList.toggle('open', open);
      tb.setAttribute('aria-expanded', open ? 'true' : 'false');
      tb.classList.toggle('on', open || !!tool);
      if (open && focus) (menu.querySelector('button.on') || items[0]).focus();
    }
    tb.addEventListener('click', function (e) { e.stopPropagation(); setOpen(!menu.classList.contains('open'), true); });
    document.addEventListener('click', function (e) { if (!menu.contains(e.target)) setOpen(false); });
    menu.addEventListener('keydown', function (e) {
      var l = Array.prototype.slice.call(items), i = l.indexOf(document.activeElement);
      if (e.key === 'Escape') { e.preventDefault(); setOpen(false); tb.focus(); }
      else if (e.key === 'ArrowDown') { e.preventDefault(); l[(i + 1) % l.length].focus(); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); l[(i - 1 + l.length) % l.length].focus(); }
    });
    menu.addEventListener('focusout', function (e) { if (!menu.contains(e.relatedTarget) && e.relatedTarget !== tb) setOpen(false); });
    items.forEach(function (b) {
      b.addEventListener('click', function (e) {
        e.stopPropagation();
        tool = b.dataset.tool;
        press(items, b);
        var tic = tb.querySelector('.zq-tic'), img = b.querySelector('img');
        tic.innerHTML = '';
        if (tool && img) tic.appendChild(img.cloneNode());
        tb.querySelector('.zq-tl').textContent = tool || 'Outil';
        setOpen(false);
        tb.focus();
        apply();
      });
    });
  }
})();
