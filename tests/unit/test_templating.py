"""Tests for the workflow templating helpers."""

from __future__ import annotations

import pytest

from revops_hub.engine.templating import (
    RenderError,
    evaluate_condition,
    render_params,
    render_string,
)


@pytest.mark.unit
def test_render_string_basic() -> None:
    out = render_string("hello {{ name }}", {"name": "rosa"})
    assert out == "hello rosa"


@pytest.mark.unit
def test_render_string_missing_var_raises() -> None:
    with pytest.raises(RenderError):
        render_string("hello {{ name }}", {})


@pytest.mark.unit
def test_render_params_recursive() -> None:
    params = {
        "text": "Hi {{ event.customer.first_name }}",
        "nested": {"to": "{{ event.customer.email }}"},
        "list": ["{{ event.customer.id }}", "static"],
        "constant": 42,
    }
    ctx = {"event": {"customer": {"first_name": "Rosa", "email": "r@x.test", "id": 7}}}
    rendered = render_params(params, ctx)
    assert rendered["text"] == "Hi Rosa"
    assert rendered["nested"]["to"] == "r@x.test"
    assert rendered["list"] == ["7", "static"]
    assert rendered["constant"] == 42


@pytest.mark.unit
def test_evaluate_condition_true_when_none() -> None:
    assert evaluate_condition(None, {}) is True


@pytest.mark.unit
def test_evaluate_condition_truthy_and_falsy() -> None:
    ctx = {"event": {"amount": 5000, "email": None}}
    assert evaluate_condition("event.amount > 1000", ctx) is True
    assert evaluate_condition("event.email is not none", ctx) is False
