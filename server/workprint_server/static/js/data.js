// Données : format CSV/JSON, téléchargements, aperçu des rapports.
(function () {
  var fmt = 'csv';
  var fmts = document.querySelectorAll('[data-fmt]');
  fmts.forEach(function (b) {
    b.addEventListener('click', function () {
      fmt = b.dataset.fmt;
      fmts.forEach(function (o) { o.classList.toggle('on', o === b); o.setAttribute('aria-pressed', o === b ? 'true' : 'false'); });
      document.querySelectorAll('.zq-cw').forEach(function (w) { w.style.display = w.dataset.v === fmt ? '' : 'none'; });
      var sz = document.querySelector('.zq-sz'), fn = document.querySelector('.zq-fn');
      sz.textContent = sz.dataset[fmt]; fn.textContent = fn.dataset[fmt];
      var go = document.querySelector('[data-go^="/export"]');
      go.dataset.go = '/export.' + fmt;
    });
  });
  document.querySelectorAll('[data-go]').forEach(function (b) {
    b.addEventListener('click', function () {
      var u = b.dataset.go;
      if (u.indexOf('/rapport') === 0) {
        // le rapport s'ouvre dans un onglet, où l'impression propose de l'enregistrer en PDF
        window.open(u, '_blank', 'noopener');
        b.classList.add('done');
        b.querySelector('.lb').textContent = 'Ouvert';
      } else {
        window.location.href = u;
        b.classList.add('done');
        b.querySelector('.lb').textContent = 'Téléchargé';
      }
    });
  });
  var ov = document.querySelector('.zq-ov'), fr = ov.querySelector('iframe');
  var modal = window.wpModal(ov, function () { fr.src = 'about:blank'; });
  document.querySelectorAll('[data-pv]').forEach(function (b) {
    b.addEventListener('click', function () {
      fr.src = b.dataset.pv;
      ov.querySelector('.zq-mn2').textContent = b.closest('.zq-dc').querySelector('.zq-dn').textContent;
      modal.open(ov.querySelector('.zq-cx'));
    });
  });
  ov.querySelector('.zq-bk').addEventListener('click', modal.close);
  ov.querySelector('.zq-cx').addEventListener('click', modal.close);
})();
