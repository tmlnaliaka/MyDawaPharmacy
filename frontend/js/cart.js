import { getToken, isAuthenticated, apiFetch, formatCurrency } from "./app.js";

export function updateCartCount() {
  const el = document.getElementById("cart-count");
  if (!el) return;
  const cart = JSON.parse(localStorage.getItem("pfy_cart") || "[]");
  const count = cart.reduce((sum: number, i: { qty: number }) => sum + i.qty, 0);
  el.textContent = String(count);
}

export function showToast(message: string, type: "success" | "error" | "info" = "info") {
  const container = document.getElementById("toast-container");
  if (!container) return;
  const toast = document.createElement("div");
  toast.className = `fixed bottom-4 right-4 px-4 py-3 rounded-lg shadow-sm text-white z-50 text-sm font-medium ${
    type === "success" ? "bg-emerald-700" : type === "error" ? "bg-red-700" : "bg-slate-900"
  }`;
  toast.textContent = message;
  container.appendChild(toast);
  setTimeout(() => toast.remove(), 3000);
}

export function addToCart(productId: number, qty = 1) {
  const cart = JSON.parse(localStorage.getItem("pfy_cart") || "[]");
  const existing = cart.find((i: { id: number }) => i.id === productId);
  if (existing) existing.qty += qty; else cart.push({ id: productId, qty });
  localStorage.setItem("pfy_cart", JSON.stringify(cart));
  updateCartCount();
}
