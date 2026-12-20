// Paramètres : chaque action demande confirmation dans une boîte, puis recharge la page.
(function () {
  // En cas de refus, le message du serveur (« detail ») est montré tel quel.
  function post(url, data) {
    return fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, credentials: 'same-origin', body: JSON.stringify(data || {}) })
      .then(function (r) {
        if (r.ok) return r.json();
        return r.json().catch(function () { return {}; }).then(function (j) {
          throw new Error(typeof j.detail === 'string' ? j.detail : 'La demande a échoué (' + r.status + ').');
        });
      }, function () { throw new Error('Workprint ne répond pas. Vérifie que son icône est toujours près de l’horloge.'); });
  }
  function reload() { window.location.reload(); }
  function message(e) { return e && e.message ? e.message : 'La demande a échoué.'; }
  function fail(e) { dialog({ title: 'Rien n’a changé', text: message(e), noLabel: 'Fermer', alert: true }); }
  // message visible sous un réglage (role=alert : lu dès qu'il apparaît)
  function note(el, text) {
    var m = el.closest('.sc').querySelector('.wp-msg');
    if (!m) return;
    m.textContent = text || ''; m.hidden = !text;
  }
  function plural(n, one, many) { return n + ' ' + (n < 2 ? one : many); }
  var ov = document.querySelector('.wp-ov'), yes = ov.querySelector('.wp-yes'), no = ov.querySelector('.wp-no'), extra = ov.querySelector('.wp-dx');
  var db = ov.querySelector('.wp-db'), dn = ov.querySelector('.wp-dn'), box = ov.querySelector('[role=dialog]');
  var modal = window.wpModal(ov);
  function dialog(o) {
    ov.querySelector('.wp-dt').textContent = o.title;
    ov.querySelector('.wp-dp').textContent = o.text || '';
    box.setAttribute('role', o.alert ? 'alertdialog' : 'dialog');
    extra.innerHTML = '';
    dn.textContent = '';
    db.querySelectorAll('.wp-alt').forEach(function (b) { b.remove(); });
    var why = [];
    (o.choices || []).forEach(function (c) {
      var s = document.createElement('button'); s.type = 'button'; s.className = 'cp'; s.textContent = c.label;
      if (c.disabled) {
        s.disabled = true; s.className = 'cp wp-off';
        if (c.why) { why.push(c.why); s.setAttribute('aria-describedby', 'wp-dn'); }
      } else {
        s.addEventListener('click', function () { modal.close(); c.run(); });
      }
      extra.appendChild(s);
    });
    if (why.length) dn.textContent = why[0];
    (o.alt ? [o.alt] : []).forEach(function (a) {
      var b = document.createElement('button'); b.type = 'button'; b.className = 'cp wp-alt'; b.style.padding = '9px 18px'; b.textContent = a.label;
      b.addEventListener('click', function () { modal.close(); a.run(); }); db.insertBefore(b, yes);
    });
    no.textContent = o.noLabel || 'Annuler';
    yes.style.display = o.ok ? '' : 'none';
    yes.textContent = o.okLabel || 'OK';
    yes.classList.toggle('wp-danger', !!o.danger);
    yes.onclick = function () { modal.close(); o.ok(); };
    modal.open(o.choices ? extra.querySelector('button:not([disabled])') : no);
  }
  no.addEventListener('click', modal.close);
  ov.querySelector('.wp-bk').addEventListener('click', modal.close);

  document.querySelectorAll('[data-act]').forEach(function (a) {
    a.addEventListener('click', function (e) {
      e.preventDefault();
      var act = a.dataset.act;
      if (act === 'pause') dialog({ title: 'Mettre en pause', text: 'Rien n’est noté pendant la pause. L’icône le montre.', choices: [
        { label: '15 minutes', run: function () { post('/api/pause', { minutes: 15 }).then(reload, fail); } },
        { label: '1 heure', run: function () { post('/api/pause', { minutes: 60 }).then(reload, fail); } },
        // minutes 0 : jusqu'au début du prochain jour ouvré
        { label: a.dataset.long || 'Jusqu’à demain', run: function () { post('/api/pause', { minutes: 0 }).then(reload, fail); } },
        // minutes -1 : sans fin, jusqu'à « Reprendre »
        { label: 'Jusqu’à ce que je reprenne', run: function () { post('/api/pause', { minutes: -1 }).then(reload, fail); } }] });
      if (act === 'resume') post('/api/resume').then(reload, fail);
      if (act === 'duration') {
        var elapsed = +a.dataset.elapsed || 0, lens = {};
        try { lens = JSON.parse(a.dataset.lens || '{}'); } catch (err) { lens = {}; }
        dialog({ title: 'Changer la durée', text: 'L’audit garde le même premier jour.' + (elapsed ? ' Une durée plus courte que les jours déjà mesurés n’est pas possible.' : ''), choices: [
          ['5d', '5 jours'], ['10d', '10 jours'], ['1m', '1 mois'], ['6m', '6 mois']].map(function (d) {
            var short = lens[d[0]] !== undefined && lens[d[0]] < elapsed;
            return { label: d[1], disabled: short, why: short ? 'Déjà ' + plural(elapsed, 'jour mesuré', 'jours mesurés') + '\u202f: les durées plus courtes ne sont pas possibles.' : '',
              run: function () { post('/api/duration', { duration: d[0] }).then(reload, fail); } }; }) });
      }
      if (act === 'stop' && a.dataset.cancel) dialog({ title: 'Annuler l’audit\u202f?', text: 'L’audit ne commencera pas et rien ne sera noté. Tu pourras en lancer un autre depuis l’écran de démarrage.',
        okLabel: 'Annuler l’audit', noLabel: 'Garder l’audit', danger: true,
        ok: function () { post('/api/stop').then(reload, fail); } });
      else if (act === 'stop') dialog({ title: 'Arrêter l’audit\u202f?', text: 'Plus rien ne sera noté. Les rapports et les données restent disponibles.', okLabel: 'Arrêter', danger: true,
        ok: function () { post('/api/stop').then(reload, fail); } });
    });
  });

  // les textes des niveaux viennent de la page (une seule source, ui.LEVEL_GAIN)
  var chips = document.querySelectorAll('.wp-lvc');
  var cur = document.querySelector('.wp-lvc.on');
  var curI = cur ? +cur.dataset.i : 1;
  function gain(i) { return chips[i].dataset.gain; }
  chips.forEach(function (c) {
    c.addEventListener('click', function () {
      var i = +c.dataset.i, lv = c.dataset.lv, name = c.dataset.name;
      if (i === curI) return;
      if (i > curI) dialog({ title: 'Passer au niveau ' + name + '\u202f?', text: 'À partir de maintenant, Workprint note aussi ' + (i === 2 && curI === 0 ? gain(1) + ', ainsi que ' + gain(2) : gain(i)) + '. Jamais les mots de passe ni la navigation privée.', okLabel: 'Passer au niveau ' + name,
        ok: function () { post('/api/level', { level: lv }).then(reload, fail); } });
      else dialog({ title: 'Passer au niveau ' + name + '\u202f?', text: 'Workprint ne notera plus ' + (i === 0 && curI === 2 ? gain(1) + ', ni ' + gain(2) : gain(i + 1)) + '. Ce qui a déjà été noté peut être effacé maintenant.',
        okLabel: 'Effacer ce qui a été noté en plus', danger: true,
        ok: function () { post('/api/level', { level: lv, erase: true }).then(reload, fail); },
        alt: { label: 'Garder ce qui a été noté', run: function () { post('/api/level', { level: lv, erase: false }).then(reload, fail); } } });
    });
  });

  document.querySelectorAll('.wp-toggle').forEach(function (t) {
    function flip() {
      var on = !t.classList.contains('on'); var d = {}; d[t.dataset.key] = on;
      post('/api/settings', d).then(reload, function (e) { note(t, message(e)); });
    }
    t.addEventListener('click', flip);
    t.addEventListener('keydown', function (e) { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); flip(); } });
  });
  var cost = document.querySelector('.wp-costin');
  if (cost) {
    var saved = cost.value;
    function save() {
      if (cost.value === saved) return;
      var v = cost.value === '' ? NaN : +cost.value;
      if (isNaN(v) || v < 0) { note(cost, 'Indique un nombre d’euros, 0 ou plus.'); return; }
      if (v > 500) { note(cost, 'Coût horaire trop élevé\u202f: 500\u202f€ au plus.'); return; }
      post('/api/settings', { hourly_cost: v }).then(function () { saved = cost.value; note(cost, ''); }, function (e) { note(cost, message(e)); });
    }
    cost.addEventListener('change', save);
    cost.addEventListener('keydown', function (e) { if (e.key === 'Enter') cost.blur(); });
  }
  var eur = document.querySelector('.wp-eur');
  if (eur) eur.addEventListener('click', function () {
    post('/api/settings', { show_euros: eur.dataset.on !== '1' }).then(reload, function (e) { note(eur, message(e)); });
  });

  // Exclure : on coche des logiciels ou des sites déjà vus sur ce PC, puis on confirme.
  var add = document.querySelector('.wp-add'), pick = document.getElementById('wp-pick');
  var go = pick.querySelector('.wp-exgo'), find = pick.querySelector('.wp-find'), err = pick.querySelector('.wp-err');
  var boxes = pick.querySelectorAll('.wp-pi input');
  function chosen() { return Array.prototype.filter.call(boxes, function (b) { return b.checked; }).map(function (b) { return b.value; }); }
  function sync() {
    var n = chosen().length;
    if (go) { go.disabled = !n; go.textContent = n > 1 ? 'Exclure les ' + n : 'Exclure'; }
    boxes.forEach(function (b) { b.parentNode.classList.toggle('on', b.checked); });
  }
  function show(open) {
    pick.hidden = !open; add.setAttribute('aria-expanded', open ? 'true' : 'false'); add.style.display = open ? 'none' : '';
    if (open) (find || boxes[0] || pick).focus(); else { boxes.forEach(function (b) { b.checked = false; }); sync(); add.focus(); }
  }
  add.addEventListener('click', function () { show(true); });
  boxes.forEach(function (b) { b.addEventListener('change', sync); });
  var cancel = pick.querySelector('.wp-excancel');
  if (cancel) cancel.addEventListener('click', function () { show(false); });
  if (find) find.addEventListener('input', function () {
    var q = find.value.trim().toLowerCase();
    pick.querySelectorAll('.wp-pi').forEach(function (l) { l.hidden = q && l.dataset.name.indexOf(q) < 0; });
  });
  if (go) go.addEventListener('click', function () {
    var names = chosen(); if (!names.length) return;
    var what = names.length === 1 ? names[0] : names.slice(0, -1).join(', ') + ' et ' + names[names.length - 1];
    dialog({ title: 'Exclure ' + what + '\u202f?', text: 'Workprint ne notera plus rien dans ' + what + ' et efface dès maintenant ce qui y a été noté.', okLabel: 'Exclure',
      ok: function () {
        names.reduce(function (p, k) { return p.then(function () { return post('/api/exclude', { key: k, erase: true }); }); }, Promise.resolve())
          .then(reload, function (e) { err.textContent = message(e); });
      } });
  });
  document.querySelectorAll('.wp-unex').forEach(function (a) {
    a.addEventListener('click', function (e) { e.preventDefault(); post('/api/unexclude', { key: a.dataset.key }).then(reload, fail); });
  });
  var er = document.querySelector('.wp-erase');
  er.addEventListener('click', function () {
    dialog({ title: 'Tout effacer\u202f?', text: 'Les relevés, les réglages et les captures seront supprimés de cet ordinateur, et l’audit s’arrête. C’est définitif.', okLabel: 'Tout effacer', danger: true,
      ok: function () { post('/api/erase').then(function () { window.location.href = '/demarrage'; }, fail); } });
  });
})();
