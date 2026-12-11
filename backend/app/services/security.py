"""PIN hashing and verification helpers using bcrypt."""

import bcrypt


def hash_pin(pin: str) -> str:
    """Hash a non-empty user PIN with a random bcrypt salt."""
    if not isinstance(pin, str) or not pin.strip():
        raise ValueError("PIN must be a non-empty string.")
    hashed = bcrypt.hashpw(pin.encode("utf-8"), bcrypt.gensalt())
    return hashed.decode("utf-8")


def verify_pin(pin: str, pin_hash: str) -> bool:
    """Verify a plaintext PIN against a stored bcrypt hash."""
    if not pin or not pin_hash:
        return False
    try:
        return bcrypt.checkpw(pin.encode("utf-8"), pin_hash.encode("utf-8"))
    except ValueError:
        return False
