/**
 * nav.js — Initialises navigation state based on JWT user info.
 * Runs on every page after api.js is loaded.
 */
'use strict';

(function initNav() {
  const user = Auth.getUser();

  if (Auth.isLoggedIn() && user) {
    // Show username + role badge
    const userMenu  = document.getElementById('nav-user-menu');
    const loginLink = document.getElementById('nav-login-link');
    const usernameEl= document.getElementById('nav-username');
    const roleEl    = document.getElementById('nav-role-badge');

    if (userMenu)  userMenu.classList.remove('d-none');
    if (loginLink) loginLink.classList.add('d-none');
    if (usernameEl) usernameEl.textContent = user.display_name || user.username;
    if (roleEl) {
      const roleLabels = {
        ADMIN:'Admin', PROSECUTION:'Prosecution', DEFENCE:'Defence',
        REVIEWER:'Reviewer', RESEARCH:'Research'
      };
      roleEl.textContent = roleLabels[user.role] || user.role;
    }

    // Show role-specific nav items
    const role = user.role;
    if (role === 'ADMIN' || role === 'PROSECUTION' || role === 'DEFENCE') {
      document.querySelectorAll('.nav-item-upload').forEach(el => el.style.display = '');
    }
    if (role === 'ADMIN' || role === 'REVIEWER') {
      document.querySelectorAll('.nav-item-reviewer').forEach(el => el.style.display = '');
    }
    if (role === 'ADMIN') {
      document.querySelectorAll('.nav-item-admin').forEach(el => el.style.display = '');
    }
  } else {
    const loginLink = document.getElementById('nav-login-link');
    if (loginLink) loginLink.classList.remove('d-none');
  }

  // Hide sidebar group labels when every item in the group is hidden
  document.querySelectorAll('.sidebar-nav .nav-group').forEach(group => {
    const items = Array.from(group.querySelectorAll('.nav-item'));
    const anyVisible = items.some(li => li.style.display !== 'none');
    group.style.display = anyVisible ? '' : 'none';
  });

  // Highlight active nav link (longest matching path wins)
  const here = window.location.pathname;
  let best = null, bestLen = -1;
  document.querySelectorAll('.sidebar-nav .nav-link').forEach(link => {
    if (!link.href) return;
    const p = new URL(link.href).pathname;
    const match = (p === '/app/') ? here === '/app/' : here.startsWith(p);
    if (match && p.length > bestLen) { best = link; bestLen = p.length; }
  });
  if (best) {
    best.classList.add('active');
    best.setAttribute('aria-current', 'page');
  }

  // Sidebar drawer (below lg)
  const toggle   = document.getElementById('sidebar-toggle');
  const backdrop = document.getElementById('sidebar-backdrop');
  function setDrawer(open) {
    document.body.classList.toggle('sidebar-open', open);
    if (toggle) toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
  }
  if (toggle) toggle.addEventListener('click', () => setDrawer(!document.body.classList.contains('sidebar-open')));
  const closeBtn = document.getElementById('sidebar-close');
  if (closeBtn) closeBtn.addEventListener('click', () => setDrawer(false));
  if (backdrop) backdrop.addEventListener('click', () => setDrawer(false));
  document.addEventListener('keydown', e => { if (e.key === 'Escape') setDrawer(false); });
  document.querySelectorAll('.sidebar-nav .nav-link').forEach(l => l.addEventListener('click', () => setDrawer(false)));

  // Logout handler
  const logoutBtn = document.getElementById('btn-logout');
  if (logoutBtn) {
    logoutBtn.addEventListener('click', (e) => {
      e.preventDefault();
      Auth.clear();
      window.location.href = '/app/login/';
    });
  }
})();
