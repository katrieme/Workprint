// Démarrage : niveau, durée, accord, lancement.
(function () {
  var cards = document.querySelectorAll('.wp-lv'), durs = document.querySelectorAll('.wp-dur');
  var level = (document.querySelector('.wp-lv.on') || cards[1]).dataset.lv;
  var duration = (document.querySelector('.wp-dur.on') || document.querySelector('.wp-dur[data-d="10d"]')).dataset.d;
  // un groupe de boutons radio : un seul choisi, les flèches passent de l'un à l'autre
  function radios(list, pick) {
    list.forEach(function (c, i) {
      c.addEventListener('click', function () { pick(c); });
      c.addEventListener('keydown', function (e) {
        var j = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
        if (j) { e.preventDefault(); var n = list[(i + j + list.length) % list.length]; pick(n); n.focus(); }
        else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(c); }
      });
    });
  }
  function select(list, c) {
    list.forEach(function (o) {
      o.classList.toggle('on', o === c); o.setAttribute('aria-checked', o === c ? 'true' : 'false'); o.tabIndex = o === c ? 0 : -1;
    });
  }
  radios(cards, function (card) {
    level = card.dataset.lv;
    var i = +card.dataset.i;
    select(cards, card);
    document.querySelectorAll('.wp-it').forEach(function (it) {
      var off = +it.dataset.need > i;
      it.classList.toggle('off', off);
      it.querySelector('.wp-st').textContent = off ? ', non noté' : ', noté';
    });
  });
  radios(durs, function (c) {
    duration = c.dataset.d;
    select(durs, c);
    document.querySelector('.wp-end').textContent = c.dataset.end;
    document.querySelector('.wp-fin').textContent = c.dataset.fin;
  });
  var ok = document.querySelector('.wp-okc'), go = document.querySelector('.wp-go');
  var why = document.querySelector('.wp-why'), msg = document.querySelector('.wp-msg');
  function sync() {
    go.disabled = !ok.checked;
    why.hidden = ok.checked;
    if (ok.checked) go.removeAttribute('aria-describedby'); else go.setAttribute('aria-describedby', 'wp-why');
  }
  ok.addEventListener('change', sync);
  sync();
  function fail(text) { go.disabled = false; msg.textContent = text; msg.hidden = false; }
  go.addEventListener('click', function () {
    if (!ok.checked) return;
    go.disabled = true; msg.hidden = true;
    fetch('/api/start', { method: 'POST', headers: { 'Content-Type': 'application/json' }, credentials: 'same-origin',
      body: JSON.stringify({ level: level, duration: duration }) })
      .then(function (r) {
        if (r.ok) { window.location.href = '/'; return; }
        return r.json().catch(function () { return {}; }).then(function (j) {
          fail(typeof j.detail === 'string' ? j.detail : 'Le lancement a échoué (' + r.status + ').');
        });
      })
      .catch(function () { fail('Workprint ne répond pas. Vérifie que son icône est toujours près de l’horloge, puis réessaie.'); });
  });
})();
