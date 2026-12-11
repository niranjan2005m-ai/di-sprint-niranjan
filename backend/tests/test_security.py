"""PIN hashing and verification tests."""

import pytest

from app.services.security import hash_pin, verify_pin


def test_hash_and_verify_pin():
    raw_pin = "1234"
    hashed = hash_pin(raw_pin)

    assert hashed != raw_pin
    assert hashed.startswith("$2")
    assert verify_pin("1234", hashed) is True
    assert verify_pin("9999", hashed) is False
    assert verify_pin("", hashed) is False
    assert verify_pin("1234", "not-a-valid-hash") is False


def test_hash_pin_rejects_empty_values():
    with pytest.raises(ValueError):
        hash_pin("")
    with pytest.raises(ValueError):
        hash_pin("   ")
