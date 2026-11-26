import { apiFetch, formatCurrency, showToast } from "./app.js";

export async function loadOrderSummary() {
  const res = await apiFetch("/cart/");
  if (!res.ok) throw new Error("Failed to load cart");
  return res.json();
}

export async function submitCheckout(formData: Record<string, string>) {
  const res = await apiFetch("/cart/checkout", {
    method: "POST",
    body: JSON.stringify({
      items: [],
      notes: formData.notes,
      discount_code: formData.discount_code,
    }),
  });
  if (!res.ok) throw new Error("Checkout failed");
  return res.json();
}

export function mockPaymentProcessing(orderId: number): Promise<{ success: boolean }> {
  return new Promise((resolve) => {
    setTimeout(() => {
      resolve({ success: true, orderId });
    }, 2000);
  });
}
