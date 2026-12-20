// Boîtes de dialogue : le focus entre dans la boîte, Tab y reste, Échap ferme, le focus revient où il était.
window.wpModal = function (ov, onClose) {
  var box = ov.querySelector('[role=dialog]'), back = null;
  var SEL = 'a[href],button:not([disabled]),input:not([disabled]),select,textarea,iframe,[tabindex]:not([tabindex="-1"])';
  function items() {
    return Array.prototype.filter.call(box.querySelectorAll(SEL), function (el) { return el.offsetParent !== null; });
  }
  function key(e) {
    if (e.key === 'Escape') { e.preventDefault(); close(); return; }
    if (e.key !== 'Tab') return;
    var l = items(); if (!l.length) return;
    var first = l[0], last = l[l.length - 1];
    if (e.shiftKey && (document.activeElement === first || !box.contains(document.activeElement))) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && (document.activeElement === last || !box.contains(document.activeElement))) { e.preventDefault(); first.focus(); }
  }
  function open(focus) {
    back = document.activeElement;
    ov.style.display = 'block';
    document.addEventListener('keydown', key, true);
    var el = focus || items()[0] || box;
    if (el === box) box.setAttribute('tabindex', '-1');
    el.focus();
  }
  function close() {
    if (ov.style.display === 'none') return;
    ov.style.display = 'none';
    document.removeEventListener('keydown', key, true);
    if (onClose) onClose();
    if (back && back.focus) back.focus();
  }
  return { open: open, close: close };
};
