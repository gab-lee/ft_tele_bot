import pytest

from ftbot.secrets import STATE_MAX_AGE, Box, DecryptError


def test_encrypt_round_trip() -> None:
    box = Box("one secret key value")
    hidden = box.encrypt("token-123")
    assert "token-123" not in hidden
    assert box.decrypt(hidden) == "token-123"


def test_other_key_cannot_decrypt() -> None:
    hidden = Box("one secret key value").encrypt("token-123")
    with pytest.raises(DecryptError):
        Box("another secret key").decrypt(hidden)


def test_state_round_trip_and_expiry() -> None:
    box = Box("one secret key value")
    state = box.make_state(42, now=1000)
    assert box.read_state(state, now=1010) == 42
    assert box.read_state(state, now=1000 + STATE_MAX_AGE + 1) is None


def test_state_tampering_rejected() -> None:
    box = Box("one secret key value")
    state = box.make_state(42, now=1000)
    forged = "43" + state[2:]
    assert box.read_state(forged, now=1010) is None
    assert Box("another secret key").read_state(state, now=1010) is None
    assert box.read_state("nonsense", now=1010) is None
