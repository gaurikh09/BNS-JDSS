/**
 * api.js — BNS-JDSS REST API client
 *
 * Wraps fetch() with JWT auth, JSON handling, and error normalisation.
 * All pages import this; nothing here touches Django templates directly.
 *
 * Usage:
 *   const cases = await API.get('/api/cases/');
 *   const report = await API.post('/api/reports/generate/', { case: id });
 */

'use strict';

// ── Token storage ─────────────────────────────────────────────────────
const TOKEN_KEY   = 'bns_access';
const REFRESH_KEY = 'bns_refresh';
const USER_KEY    = 'bns_user';

const Auth = {
  getAccess  : () => localStorage.getItem(TOKEN_KEY),
  getRefresh : () => localStorage.getItem(REFRESH_KEY),
  getUser    : () => { try { return JSON.parse(localStorage.getItem(USER_KEY)); } catch { return null; } },
  setTokens(access, refresh, user) {
    localStorage.setItem(TOKEN_KEY,   access);
    localStorage.setItem(REFRESH_KEY, refresh);
    if (user) localStorage.setItem(USER_KEY, JSON.stringify(user));
  },
  clear() {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(REFRESH_KEY);
    localStorage.removeItem(USER_KEY);
  },
  isLoggedIn : () => !!localStorage.getItem(TOKEN_KEY),
};

// ── Core fetch wrapper ────────────────────────────────────────────────
const API = {
  _baseHeaders(extra = {}) {
    const h = { 'Content-Type': 'application/json', ...extra };
    const tok = Auth.getAccess();
    if (tok) h['Authorization'] = `Bearer ${tok}`;
    return h;
  },

  async _refreshToken() {
    const refresh = Auth.getRefresh();
    if (!refresh) throw new Error('No refresh token — please log in again.');
    const res = await fetch('/api/auth/token/refresh/', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh }),
    });
    if (!res.ok) { Auth.clear(); throw new Error('Session expired — please log in.'); }
    const data = await res.json();
    Auth.setTokens(data.access, refresh);
    return data.access;
  },

  async _request(method, url, body = null, attempt = 1) {
    const opts = { method, headers: this._baseHeaders() };
    if (body !== null) opts.body = JSON.stringify(body);

    let res = await fetch(url, opts);

    // Auto-refresh on 401
    if (res.status === 401 && attempt === 1) {
      try { await this._refreshToken(); } catch { window.location.href = '/app/login/'; return; }
      return this._request(method, url, body, 2);
    }

    if (!res.ok) {
      let msg = `HTTP ${res.status}`;
      try {
        const err = await res.json();
        msg = Object.values(err).flat().join(' ') || msg;
      } catch {}
      throw new APIError(msg, res.status);
    }

    if (res.status === 204) return null;
    return res.json();
  },

  async upload(url, formData) {
    const headers = {};
    const tok = Auth.getAccess();
    if (tok) headers['Authorization'] = `Bearer ${tok}`;
    const res = await fetch(url, { method: 'POST', headers, body: formData });
    if (!res.ok) {
      let msg = `HTTP ${res.status}`;
      try { const err = await res.json(); msg = Object.values(err).flat().join(' ') || msg; } catch {}
      throw new APIError(msg, res.status);
    }
    return res.json();
  },

  /**
   * Open an authenticated HTML page (e.g. a report export) in a new tab.
   * A plain link cannot send the Bearer token, so the page is fetched here
   * and shown from a blob URL. The tab is opened synchronously, inside the
   * click handler, so popup blockers allow it.
   */
  async openHtml(url) {
    const win = window.open('', '_blank');
    if (win) win.document.write('<p style="font-family:sans-serif;padding:2em">Loading…</p>');
    try {
      const headers = () => { const h = this._baseHeaders({ Accept: 'text/html' }); delete h['Content-Type']; return h; };
      let res = await fetch(url, { headers: headers() });
      if (res.status === 401) {
        await this._refreshToken();
        res = await fetch(url, { headers: headers() });
      }
      if (!res.ok) throw new APIError(`HTTP ${res.status}`, res.status);
      const blobUrl = URL.createObjectURL(new Blob([await res.text()], { type: 'text/html' }));
      if (win) win.location.href = blobUrl; else window.location.href = blobUrl;
      setTimeout(() => URL.revokeObjectURL(blobUrl), 60000);
    } catch (err) {
      if (win) win.close();
      showAlert('Could not open the report: ' + err.message);
    }
  },

  /** Download an authenticated file (e.g. a PDF export) under `filename`. */
  async download(url, filename) {
    try {
      const headers = () => { const h = this._baseHeaders({}); delete h['Content-Type']; return h; };
      let res = await fetch(url, { headers: headers() });
      if (res.status === 401) {
        await this._refreshToken();
        res = await fetch(url, { headers: headers() });
      }
      if (!res.ok) throw new APIError(`HTTP ${res.status}`, res.status);
      const blobUrl = URL.createObjectURL(await res.blob());
      const a = document.createElement('a');
      a.href = blobUrl; a.download = filename || 'download';
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(blobUrl), 60000);
    } catch (err) {
      showAlert('Download failed: ' + err.message);
    }
  },

  get    : (url)        => API._request('GET',    url),
  post   : (url, body)  => API._request('POST',   url, body),
  patch  : (url, body)  => API._request('PATCH',  url, body),
  delete : (url)        => API._request('DELETE', url),
};

class APIError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

// ── Convenience helpers ───────────────────────────────────────────────
function showAlert(msg, type = 'danger') {
  const el  = document.getElementById('page-alert');
  const txt = document.getElementById('page-alert-msg');
  if (!el || !txt) return;
  el.className = `alert alert-${type} alert-dismissible fade show`;
  txt.textContent = (typeof gettext === 'function') ? gettext(msg) : msg;
  el.classList.remove('d-none');
  if (type !== 'danger') setTimeout(() => el.classList.add('d-none'), 5000);
}

function showLoading(show = true) {
  let el = document.getElementById('loading-overlay');
  if (!el && show) {
    el = document.createElement('div');
    el.id = 'loading-overlay';
    el.innerHTML = '<div class="spinner-border text-primary" role="status"><span class="visually-hidden">Loading…</span></div>';
    document.body.appendChild(el);
  }
  if (el) el.style.display = show ? 'flex' : 'none';
}

function statusBadge(val, map) {
  const entry = map[val] || { label: val, cls: 'secondary' };
  return `<span class="badge bg-${entry.cls}">${entry.label}</span>`;
}

function escHtml(s) {
  return String(s)
    .replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')
    .replace(/"/g,'&quot;').replace(/'/g,'&#39;');
}

function fmtDate(iso) {
  if (!iso) return '—';
  return new Date(iso).toLocaleDateString('en-IN', { day:'2-digit', month:'short', year:'numeric' });
}

function fmtDateTime(iso) {
  if (!iso) return '—';
  return new Date(iso).toLocaleString('en-IN', { day:'2-digit', month:'short', year:'numeric',
    hour:'2-digit', minute:'2-digit' });
}

// Pagination helper — wraps paginated DRF responses
async function fetchAll(url) {
  let results = [], next = url;
  while (next) {
    const data = await API.get(next);
    if (Array.isArray(data)) { results = data; break; }
    results = results.concat(data.results || []);
    next = data.next || null;
  }
  return results;
}

// Standard status badge maps
const STAGE_MAP = {
  FIR_REGISTERED:   { label:'FIR Registered',    cls:'secondary' },
  INVESTIGATION:    { label:'Investigation',       cls:'warning'   },
  CHARGE_SHEET_FILED:{ label:'Charge Sheet Filed', cls:'info'     },
  COGNIZANCE:       { label:'Cognizance',          cls:'info'      },
  BAIL_HEARING:     { label:'Bail Hearing',         cls:'warning'   },
  CHARGE_FRAMING:   { label:'Charge Framing',       cls:'primary'   },
  TRIAL:            { label:'Trial',                cls:'primary'   },
  ARGUMENTS:        { label:'Arguments',            cls:'primary'   },
  JUDGMENT:         { label:'Judgment',             cls:'success'   },
  APPEAL:           { label:'Appeal',               cls:'danger'    },
  CLOSED:           { label:'Closed',               cls:'dark'      },
  OTHER:            { label:'Other',                cls:'secondary' },
};
const EXTRACTION_MAP = {
  PENDING:     { label:'Pending',     cls:'secondary' },
  IN_PROGRESS: { label:'Processing',  cls:'warning'   },
  COMPLETED:   { label:'Completed',   cls:'success'   },
  PARTIAL:     { label:'Partial',     cls:'warning'   },
  FAILED:      { label:'Failed',      cls:'danger'    },
  NEEDS_OCR:   { label:'Needs OCR',   cls:'info'      },
};
const VERIFICATION_MAP = {
  EXTRACTED:       { label:'Extracted',        cls:'info'      },
  HUMAN_REVIEWED:  { label:'Verified ✓',       cls:'success'   },
  UNVERIFIED:      { label:'Unverified ⚠',     cls:'warning'   },
  MISMATCH:        { label:'Mismatch ⚠',       cls:'warning'   },
  HALLUCINATED:    { label:'Hallucinated ✗',   cls:'danger'    },
  NOT_FOUND:       { label:'Not Found',         cls:'secondary' },
  VERIFIED_EXISTS: { label:'Verified (exists)', cls:'success'   },
  VERIFIED_MATCH:  { label:'Verified (match)',  cls:'success'   },
};
const REVIEW_MAP = {
  PENDING:              { label:'Pending',    cls:'secondary' },
  ACCEPTED:             { label:'Accepted ✓', cls:'success'   },
  REJECTED:             { label:'Rejected ✗', cls:'danger'    },
  EDITED:               { label:'Edited',     cls:'info'      },
  FLAGGED_HALLUCINATION:{ label:'Hallucination ⚠', cls:'danger' },
  MARKED_UNCERTAIN:     { label:'Uncertain',  cls:'warning'   },
};

// ── Bilingual cited provisions ────────────────────────────────────────
// A cited statute section shown as English text next to the official Hindi
// text from the database (never machine-translated). `s` is the payload of
// apps.legal_sources.bilingual.section_payload().
function _t(s) { return (typeof gettext === 'function') ? gettext(s) : s; }

function bilingualCite(s) {
  const hasHi = !!(s.hindi_available && s.text_hi);
  const hi = hasHi
    ? `<div class="hindi-text" lang="hi"><div class="fw-semibold">${escHtml(s.title_hi || '')}</div><pre>${escHtml(s.text_hi)}</pre></div>`
    : `<div class="small text-muted fst-italic hindi-missing">${escHtml(_t('Hindi text not available (flagged for review)'))}</div>`;
  return `<details class="cited-section mb-2">
    <summary class="small"><strong>${escHtml(s.reference)}</strong> — ${escHtml(s.heading || '')}
      ${s.title_hi && hasHi ? `<span class="hindi-text ms-1" lang="hi">${escHtml(s.title_hi)}</span>` : ''}</summary>
    <div class="row g-2 mt-1">
      <div class="col-md-6"><div class="small fw-semibold text-muted mb-1">English</div>
        <div class="source-preview"><pre>${escHtml(s.text_en || '')}</pre></div></div>
      <div class="col-md-6"><div class="small fw-semibold text-muted mb-1" lang="hi">हिंदी</div>
        <div class="source-preview">${hi}</div></div>
    </div>
    <div class="small text-muted mt-1">${escHtml(_t('English text is authoritative; Hindi is the official Gazette text for reference.'))}</div>
  </details>`;
}

function citedSectionsHtml(list) {
  if (!list || !list.length) return '';
  return `<div class="cited-sections mt-2">
    <div class="small fw-semibold mb-1">${escHtml(_t('Cited provisions (English | हिंदी)'))}</div>
    ${list.map(bilingualCite).join('')}</div>`;
}
