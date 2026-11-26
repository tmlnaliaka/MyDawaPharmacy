import { apiFetch, formatCurrency, showToast } from "./app.js";

export async function fetchProducts(category?: string, search?: string) {
  const qs = new URLSearchParams();
  if (category) qs.set("category", category);
  if (search) qs.set("search", search);
  const res = await apiFetch(`/products/?${qs.toString()}`);
  if (!res.ok) throw new Error("Failed to load products");
  return res.json();
}

export async function addToCartApi(productId: number, qty = 1) {
  const res = await apiFetch("/cart/items", {
    method: "POST",
    body: JSON.stringify({ product_id: productId, quantity: qty }),
  });
  if (!res.ok) {
    const error = await res.json();
    throw new Error(error.detail || "Failed to add to cart");
  }
  showToast("Added to cart", "success");
  return res.json();
}
