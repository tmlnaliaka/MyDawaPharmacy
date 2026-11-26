import os
from locust import HttpUser, task, between


class PharmedLocust(HttpUser):
    wait_time = between(1, 5)
    host = os.environ.get("TARGET_HOST", "http://localhost:8000")
    token: str | None = None

    def on_start(self):
        self.client.get("/health", name="/health")
        email = f"perf_{id(self)}@example.com"
        self.client.post(
            "/api/v1/auth/register",
            json={"email": email, "full_name": "Perf User", "password": "securepass123"},
            name="/auth/register",
        )
        resp = self.client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "securepass123"},
            name="/auth/login",
        )
        if resp.status_code == 200:
            self.token = resp.json().get("access_token")

    def _headers(self):
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    @task(3)
    def browse_products(self):
        self.client.get("/api/v1/products/", headers=self._headers(), name="/products")

    @task(2)
    def view_cart(self):
        self.client.get("/api/v1/cart/", headers=self._headers(), name="/cart")

    @task(2)
    def product_detail(self):
        self.client.get("/api/v1/products/1", headers=self._headers(), name="/products/{id}")

    @task(1)
    def login(self):
        email = f"perf_{id(self)}_2@example.com"
        self.client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "securepass123"},
            name="/auth/login",
        )
