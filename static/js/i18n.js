/**
 * i18n.js - translates text that JavaScript renders into the page.
 * Server-rendered text uses Django {% trans %}. Text built in the browser is
 * looked up in Django's JavaScript catalog (locale/<lang>/LC_MESSAGES/djangojs.po)
 * by exact match, so unknown strings (and all stored data) are left unchanged.
 */
'use strict';
(function () {
  if (typeof gettext !== 'function') return;
  const lang = document.documentElement.lang || 'en';
  if (lang === 'en') return;
  const ATTRS = ['placeholder', 'title', 'aria-label'];
  function tr(s) {
    const t = s.trim();
    if (!t) return s;
    const r = gettext(t);
    return r === t ? s : s.replace(t, r);
  }
  function node(n) {
    if (n.nodeType === 3) {
      const p = n.parentNode && n.parentNode.nodeName;
      if (p === 'SCRIPT' || p === 'STYLE' || p === 'TEXTAREA') return;
      const v = tr(n.nodeValue);
      if (v !== n.nodeValue) n.nodeValue = v;
    } else if (n.nodeType === 1) {
      if (n.closest && n.closest('[data-no-i18n]')) return;
      ATTRS.forEach(a => { if (n.hasAttribute(a)) { const v = tr(n.getAttribute(a)); if (v !== n.getAttribute(a)) n.setAttribute(a, v); } });
      n.childNodes.forEach(node);
    }
  }
  let busy = false;
  const mo = new MutationObserver(muts => {
    if (busy) return;
    busy = true;
    muts.forEach(m => {
      if (m.type === 'childList') m.addedNodes.forEach(node);
      else if (m.type === 'characterData') node(m.target);
    });
    busy = false;
  });
  node(document.body);
  mo.observe(document.body, { childList: true, subtree: true, characterData: true });
})();
