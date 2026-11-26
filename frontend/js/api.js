// =========================================================
// PharmForYou – Shared API & Auth Utility
// =========================================================

export const API_BASE = "/api/v1";

// ── Auth helpers ─────────────────────────────────────────
export function getToken()  { return localStorage.getItem("pfy_token"); }
export function getUser()   { try { return JSON.parse(localStorage.getItem("pfy_user")); } catch { return null; } }
export function setToken(t) { localStorage.setItem("pfy_token", t); }
export function setUser(u)  { localStorage.setItem("pfy_user", JSON.stringify(u)); }
export function clearAuth() { localStorage.removeItem("pfy_token"); localStorage.removeItem("pfy_user"); }
export function isAuth()    { return !!getToken(); }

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
  const res = await fetch(API_BASE + path, { ...options, headers });
  if (res.status === 401) { clearAuth(); location.href = "/pages/login.html"; }
  return res;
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
    container.style.cssText = "position:fixed;bottom:1.5rem;right:1.5rem;z-index:9999;display:flex;flex-direction:column;gap:.5rem;";
    document.body.appendChild(container);
  }
  const colors = {
    success: "linear-gradient(135deg,#10b981,#059669)",
    error:   "linear-gradient(135deg,#ef4444,#dc2626)",
    info:    "linear-gradient(135deg,#0ea5e9,#0284c7)",
    warning: "linear-gradient(135deg,#f59e0b,#d97706)"
  };
  const icons = { success: "✓", error: "✕", info: "ℹ", warning: "⚠" };
  const toast = document.createElement("div");
  toast.style.cssText = `
    background:${colors[type]||colors.info};color:#fff;padding:.75rem 1.25rem;border-radius:.75rem;
    box-shadow:0 10px 25px rgba(0,0,0,.2);font-weight:600;display:flex;align-items:center;gap:.5rem;
    min-width:220px;max-width:360px;animation:slideIn .3s ease;font-size:.9rem;
  `;
  toast.innerHTML = `<span style="font-size:1rem">${icons[type]||icons.info}</span><span>${escapeHtml(message)}</span>`;
  container.appendChild(toast);
  setTimeout(() => { toast.style.animation = "slideOut .3s ease forwards"; setTimeout(()=>toast.remove(),300); }, 3500);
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
  return String(v ?? "").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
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
