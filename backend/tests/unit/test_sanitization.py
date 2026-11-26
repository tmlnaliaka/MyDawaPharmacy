import pytest
import sys, os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from app.core.middleware import sanitize_text


def test_clean_text_passes_through():
    assert sanitize_text("Hello World") == "Hello World"


def test_script_tag_stripped():
    result = sanitize_text('<script>alert("xss")</script>Hello')
    assert "<script>" not in result
    assert "Hello" in result


def test_img_tag_stripped():
    result = sanitize_text('<img src=x onerror=alert(1)>')
    assert "<img" not in result


def test_attribute_injection_stripped():
    result = sanitize_text('<a href="javascript:alert(1)">click</a>')
    assert "javascript:" not in result


def test_empty_string():
    assert sanitize_text("") == ""


def test_none_returns_empty():
    assert sanitize_text(None) == ""


def test_long_input_truncated_by_validator():
    val = "a" * 10001
    result = sanitize_text(val)
    assert len(result) == 10001  # sanitize_text does not truncate; validation does at schema level
