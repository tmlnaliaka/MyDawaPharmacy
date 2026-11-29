def test_favicon_returns_200(client):
    """Browser requests /favicon.ico on every page load; must return 200 to avoid console 404s."""
    res = client.get("/favicon.ico")
    assert res.status_code == 200
    assert "svg" in res.headers.get("content-type", "")
