export const API_BASE = "/api/v1";

export function getToken() {
  return localStorage.getItem("pfy_token");
}

export function setToken(token) {
  localStorage.setItem("pfy_token", token);
}

export function logout() {
  localStorage.removeItem("pfy_token");
  localStorage.removeItem("pfy_user");
}

export function getUser() {
  const raw = localStorage.getItem("pfy_user");
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

export function setUser(user) {
  localStorage.setItem("pfy_user", JSON.stringify(user));
}

export function isAuthenticated() {
  return !!getToken();
}

export async function apiFetch(path, options = {}) {
  const headers = { ...(options.headers || {}), "Content-Type": "application/json" };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (res.status === 401) logout();
  return res;
}

export function formatCurrency(value) {
  const n = typeof value === "string" ? parseFloat(value) : value;
  return new Intl.NumberFormat("en-KE", { style: "currency", currency: "KES" }).format(n || 0);
}

export function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

export function showToast(message, type = "info") {
  const container = document.getElementById("toast-container");
  if (!container) return;
  const toast = document.createElement("div");
  const colors = {
    success: "bg-emerald-700",
    error: "bg-red-700",
    info: "bg-slate-900",
  };
  toast.className = `fixed bottom-4 right-4 z-50 ${colors[type] || colors.info} text-white px-4 py-3 rounded-lg shadow-sm text-sm font-medium`;
  toast.textContent = message;
  container.appendChild(toast);
  setTimeout(() => toast.remove(), 3000);
}
