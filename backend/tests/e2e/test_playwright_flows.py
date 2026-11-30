"""Real-browser Playwright E2E regression tests for MyDawaPharmacy.

Run against a live local server (http://127.0.0.1:8000) with:
    RUN_BROWSER_E2E=1 pytest tests/e2e/test_playwright_flows.py -q
Skipped automatically during standard unit/integration pytest runs when RUN_BROWSER_E2E != "1".
"""
import os
import pytest

RUN_E2E = os.getenv("RUN_BROWSER_E2E", "0") == "1"
BASE_URL = os.getenv("E2E_BASE_URL", "http://127.0.0.1:8000")

pytestmark = pytest.mark.skipif(
    not RUN_E2E,
    reason="Set RUN_BROWSER_E2E=1 with a running server at E2E_BASE_URL to execute Playwright E2E tests",
)


@pytest.fixture(scope="module")
def browser_page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", headless=True)
        except Exception:
            browser = p.chromium.launch(channel="msedge", headless=True)
        ctx = browser.new_context(viewport={"width": 1280, "height": 800})
        page = ctx.new_page()
        yield page
        browser.close()


def test_browser_home_search_and_xss_safety(browser_page):
    dialogs = []
    browser_page.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))
    browser_page.goto(f"{BASE_URL}/", wait_until="networkidle")

    age_modal = browser_page.locator("#ageConsentModal")
    if age_modal.is_visible():
        age_modal.locator("button.btn-primary, button").first.click()

    browser_page.locator("#enhancedSearchInput").fill("Paracetamol")
    browser_page.wait_for_timeout(400)
    browser_page.locator(".chat-fab, #chatFab, button[onclick*='toggleChat']").first.click()
    browser_page.locator("#chatInput").fill("Test <img src=x onerror=alert(1)>")
    browser_page.locator("#chatInput").press("Enter")
    browser_page.wait_for_timeout(500)
    assert dialogs == []
    assert "&lt;img" in browser_page.locator("#chatMessages").inner_html()


def test_browser_customer_login_quiz_and_dashboard(browser_page):
    browser_page.goto(f"{BASE_URL}/login", wait_until="networkidle")
    browser_page.locator("#fill-customer-d").click()
    browser_page.locator("#login-submit-d").click()
    browser_page.wait_for_url(lambda u: "login" not in u, timeout=6000)

    # Supplement quiz live catalog recommendations
    browser_page.goto(f"{BASE_URL}/supplement-quiz", wait_until="networkidle")
    for q in range(1, 6):
        browser_page.locator(f'.quiz-question[data-question="{q}"] .quiz-option').first.click()
        browser_page.locator("#next-btn").click()
    browser_page.wait_for_selector(".quiz-add-btn", timeout=6000)
    assert browser_page.locator(".quiz-add-btn").count() >= 1

    # Customer dashboard renders receipts, saved cards, and DPA privacy controls
    browser_page.goto(f"{BASE_URL}/customer-dashboard", wait_until="networkidle")
    assert browser_page.locator("#export-data-btn").is_visible()
    assert browser_page.locator("#delete-account-btn").is_visible()
    assert browser_page.locator("#change-password-form").is_visible()

    browser_page.locator("#auth-btn").click()
    browser_page.wait_for_timeout(400)


def test_browser_pharmacist_portal_and_inventory(browser_page):
    browser_page.goto(f"{BASE_URL}/login", wait_until="networkidle")
    browser_page.locator("#fill-pharma-d").click()
    browser_page.locator("#login-submit-d").click()
    browser_page.wait_for_url(lambda u: "dashboard" in u, timeout=6000)

    browser_page.goto(f"{BASE_URL}/inventory", wait_until="networkidle")
    assert browser_page.locator("#add-product-btn").is_visible()
    browser_page.goto(f"{BASE_URL}/order_detail", wait_until="networkidle")
    assert "No order selected" in browser_page.content()
