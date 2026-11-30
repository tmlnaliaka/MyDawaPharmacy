// =========================================================
// PharmForYou – Shared API & Auth Utility
// =========================================================

export const API_BASE = "/api/v1";

// ── Auth helpers ─────────────────────────────────────────
export function getToken() { return localStorage.getItem("pfy_token"); }
export function getUser() { try { return JSON.parse(localStorage.getItem("pfy_user")); } catch { return null; } }
export function setToken(t) { localStorage.setItem("pfy_token", t); }
export function setUser(u) { localStorage.setItem("pfy_user", JSON.stringify(u)); }
export function clearAuth() {
  const token = localStorage.getItem("pfy_token");
  localStorage.removeItem("pfy_token");
  localStorage.removeItem("pfy_user");
  if (token) {
    fetch(API_BASE + "/auth/logout", {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      keepalive: true,
    }).catch(() => {});
  }
}
export function isAuth() { return !!getToken(); }

// Roles: user object contains a roles array from /me
export function hasRole(role) {
  const u = getUser();
  if (!u || !u.roles) return false;
  return u.roles.some(r => (typeof r === "string" ? r : r.name) === role);
}

// ── Fetch wrapper ─────────────────────────────────────────
export async function apiFetch(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;

  let controller = null;
  let timer = null;
  let signal = options.signal;
  if (!signal && typeof AbortController !== "undefined") {
    controller = new AbortController();
    signal = controller.signal;
    timer = setTimeout(() => controller.abort(), options.timeoutMs || 15000);
  }
  if (typeof navigator !== "undefined" && navigator.onLine === false) {
    showToast("You appear to be offline. Check your internet connection.", "error");
    throw new Error("Offline: no internet connection");
  }
  try {
    const res = await fetch(API_BASE + path, { ...options, headers, signal });
    if (res.status === 401 && !location.pathname.includes("login")) {
      clearAuth();
      location.href = "/pages/login.html";
    }
    return res;
  } catch (err) {
    if (err && err.name === "AbortError" && !options.signal) {
      showToast("Request timed out. Please try again.", "error");
    }
    throw err;
  } finally {
    if (timer) clearTimeout(timer);
  }
}

export async function errorText(res) {
  try { const j = await res.clone().json(); return j.detail || "An error occurred"; }
  catch { return "An error occurred"; }
}

// ── Toast notification ────────────────────────────────────
export function showToast(message, type = "info") {
  let container = document.getElementById("toast-container");
  if (!container) {
    container = document.createElement("div");
    container.id = "toast-container";
    container.style.cssText = "position:fixed;bottom:24px;right:24px;z-index:9999;display:flex;flex-direction:column;gap:8px;";
    document.body.appendChild(container);
  }
  const styles = {
    success: "background:#15803d;color:#ffffff;",
    error: "background:#b91c1c;color:#ffffff;",
    info: "background:#0f172a;color:#ffffff;",
    warning: "background:#b45309;color:#ffffff;"
  };
  const icons = {
    success: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>',
    error: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>',
    info: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/></svg>',
    warning: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>'
  };
  const toast = document.createElement("div");
  toast.style.cssText = `
    ${styles[type] || styles.info}padding:12px 16px;border-radius:8px;
    box-shadow:0 4px 12px rgba(15,23,42,.15);font-weight:500;display:flex;align-items:center;gap:8px;
    min-width:220px;max-width:360px;font-size:14px;font-family:Inter,system-ui,sans-serif;
  `;
  toast.innerHTML = `<span style="display:inline-flex;flex-shrink:0">${icons[type] || icons.info}</span><span>${escapeHtml(message)}</span>`;
  container.appendChild(toast);
  setTimeout(() => toast.remove(), 3500);
}

// Add keyframes once
if (!document.getElementById("_toast_styles")) {
  const s = document.createElement("style");
  s.id = "_toast_styles";
  s.textContent = `
    @keyframes slideIn{from{transform:translateX(120%);opacity:0}to{transform:translateX(0);opacity:1}}
    @keyframes slideOut{from{transform:translateX(0);opacity:1}to{transform:translateX(120%);opacity:0}}
  `;
  document.head.appendChild(s);
}

// ── Escape helper ─────────────────────────────────────────
export function escapeHtml(v) {
  return String(v ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

// ── Format currency ───────────────────────────────────────
export function fmt(value) {
  return new Intl.NumberFormat("en-KE", { style: "currency", currency: "KES" }).format(Number(value) || 0);
}

// ── Update cart badge ─────────────────────────────────────
export async function updateCartBadge() {
  const badge = document.getElementById("cart-count");
  if (!badge) return;
  if (!isAuth()) { badge.textContent = "0"; return; }
  try {
    const res = await apiFetch("/cart/");
    const cart = res.ok ? await res.json() : { item_count: 0 };
    badge.textContent = String(cart.item_count || 0);
    badge.style.display = cart.item_count ? "" : "none";
  } catch { badge.textContent = "0"; }
}

// ── Fetch current user and cache ──────────────────────────
export async function fetchAndCacheUser(token) {
  const res = await fetch(API_BASE + "/auth/me", { headers: { Authorization: `Bearer ${token}` } });
  if (res.ok) { const u = await res.json(); setUser(u); return u; }
  return null;
}

// ── Accessible Input Modal (replaces native window.prompt) ─
export function openInputModal({ title, label, placeholder = "", required = false, submitText = "Save" }) {
  return new Promise((resolve) => {
    const overlay = document.createElement("div");
    overlay.setAttribute("role", "dialog");
    overlay.setAttribute("aria-modal", "true");
    overlay.style.cssText =
      "position:fixed;inset:0;background:rgba(15,23,42,0.55);display:flex;align-items:center;justify-content:center;z-index:10000;padding:16px;";

    overlay.innerHTML = `
      <div style="background:var(--color-surface,#ffffff);border:1px solid var(--color-border,#e2e8f0);border-radius:var(--radius-lg,12px);max-width:460px;width:100%;padding:24px;box-shadow:0 4px 16px rgba(15,23,42,0.12);">
        <h3 style="margin:0 0 12px;font-size:18px;font-weight:700;color:var(--color-text,#0f172a);">${escapeHtml(title)}</h3>
        <form id="_pfy_modal_form">
          <label for="_pfy_modal_input" style="display:block;font-size:14px;font-weight:500;color:var(--color-text,#0f172a);margin-bottom:8px;">${escapeHtml(label)}</label>
          <textarea id="_pfy_modal_input" rows="3" placeholder="${escapeHtml(placeholder)}" ${required ? "required" : ""} style="width:100%;padding:10px 12px;border:1px solid var(--color-border-strong,#cbd5e1);border-radius:var(--radius,8px);font-family:inherit;font-size:14px;color:var(--color-text,#0f172a);background:var(--color-surface,#ffffff);box-sizing:border-box;"></textarea>
          <p id="_pfy_modal_err" style="display:none;margin:6px 0 0;font-size:12px;color:#b91c1c;"></p>
          <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:16px;">
            <button type="button" id="_pfy_modal_cancel" class="btn btn-ghost">Cancel</button>
            <button type="submit" class="btn btn-primary">${escapeHtml(submitText)}</button>
          </div>
        </form>
      </div>
    `;

    const close = (val) => {
      document.removeEventListener("keydown", onKey);
      overlay.remove();
      resolve(val);
    };
    const onKey = (e) => {
      if (e.key === "Escape") close(null);
    };
    document.addEventListener("keydown", onKey);
    overlay.addEventListener("click", (e) => { if (e.target === overlay) close(null); });
    document.body.appendChild(overlay);

    const input = overlay.querySelector("#_pfy_modal_input");
    const errEl = overlay.querySelector("#_pfy_modal_err");
    overlay.querySelector("#_pfy_modal_cancel").addEventListener("click", () => close(null));
    overlay.querySelector("#_pfy_modal_form").addEventListener("submit", (e) => {
      e.preventDefault();
      const val = input.value.trim();
      if (required && !val) {
        errEl.textContent = "This field is required.";
        errEl.style.display = "block";
        input.focus();
        return;
      }
      close(val);
    });
    input.focus();
  });
}
