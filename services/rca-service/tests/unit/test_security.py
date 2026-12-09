import base64
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from rca.core import security
from rca.core.auth import AuthError, Principal, sign_stream_token, verify_stream_token
from rca.core.security import (
    RunClaims,
    dummy_password_hash,
    generate_password,
    hash_password,
    hash_token,
    new_session_token,
    password_problem,
    sign_run_token,
    verify_password,
    verify_run_token,
)

VECTOR = json.loads(
    (Path(__file__).resolve().parents[1] / "fixtures" / "scrypt_vector.json").read_text("utf-8")
)
SECRET = "s" * 32


def run_token(**overrides) -> str:
    args = {
        "user_id": "u1",
        "agent_id": "a1",
        "task_id": "t1",
        "secret": SECRET,
        "ttl_s": 60,
        "now": 1_000,
    }
    return sign_run_token(**{**args, **overrides})


def test_verifies_a_hash_made_by_node():
    assert verify_password(VECTOR["password"], VECTOR["hash"]) is True
    assert verify_password("wrong password", VECTOR["hash"]) is False


def test_hash_format():
    stored = hash_password("correct horse battery")
    scheme, n, r, p, salt, key = stored.split("$")
    assert (scheme, n, r, p) == ("scrypt", "32768", "8", "1")
    assert len(base64.b64decode(salt, validate=True)) == 16
    assert len(base64.b64decode(key, validate=True)) == 64
    assert verify_password("correct horse battery", stored)
    assert not verify_password("Correct horse battery", stored)
    assert hash_password("correct horse battery") != stored  # fresh salt


def test_dummy_hash_is_a_valid_hash_nobody_knows():
    dummy = dummy_password_hash()
    assert len(dummy.split("$")) == 6
    assert verify_password("", dummy) is False
    assert dummy_password_hash() == dummy


def test_dummy_hash_is_made_once_and_only_when_first_needed(monkeypatch):
    made = []
    monkeypatch.setattr(security, "hash_password", lambda plain: made.append(plain) or "scrypt$x")
    dummy_password_hash.cache_clear()
    try:
        assert made == []
        assert dummy_password_hash() == dummy_password_hash() == "scrypt$x"
        assert len(made) == 1
    finally:
        dummy_password_hash.cache_clear()


def test_importing_security_does_not_hash_anything():
    code = "import rca.core.security as s; print(s.dummy_password_hash.cache_info().currsize)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "0"


def stored_hash(n: int, r: int, p: int, key_bytes: int = 64, *, real: bool = True) -> str:
    """A hash string with the given parameters; `real=False` skips computing the key."""
    salt = b"0123456789abcdef"
    key = b"k" * key_bytes
    if real:
        key = hashlib.scrypt(b"pw", salt=salt, n=n, r=r, p=p, maxmem=2**28, dklen=key_bytes)
    return f"scrypt${n}${r}${p}${b64(salt)}${b64(key)}"


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


@pytest.mark.parametrize(
    "parameters",
    [(2**17, 1, 1, 64), (2**15, 17, 1, 64), (2**10, 8, 5, 64), (2**10, 1, 1, 129)],
    ids=["N too large", "r too large", "p too large", "key too long"],
)
def test_verify_refuses_parameters_beyond_the_bounds_without_computing(monkeypatch, parameters):
    monkeypatch.setattr(security, "_scrypt", lambda *a: pytest.fail("scrypt must not run"))
    assert verify_password("pw", stored_hash(*parameters, real=False)) is False


@pytest.mark.parametrize(
    "parameters",
    [(2**16, 2, 1, 64), (2**10, 16, 4, 64), (2**10, 1, 1, 128), (2**10, 1, 1, 1)],
)
def test_verify_accepts_parameters_at_the_bounds(parameters):
    assert verify_password("pw", stored_hash(*parameters)) is True
    assert verify_password("other", stored_hash(*parameters)) is False


@pytest.mark.parametrize(
    "stored",
    [
        "",
        "scrypt$1$2",
        "bcrypt$32768$8$1$AAAA$AAAA",
        "scrypt$x$8$1$AAAA$AAAA",
        "scrypt$0$8$1$AAAA$AAAA",
        "scrypt$32768$8$1$$AAAA",
        "scrypt$32768$8$1$AAAA$",
        "scrypt$32768$8$1$!!!!$AAAA",
        "scrypt$3$8$1$AAAA$AAAA",  # N is not a power of two: scrypt refuses it
    ],
)
def test_malformed_hashes_are_false(stored):
    assert verify_password("anything", stored) is False


def test_password_problem():
    assert password_problem("1234567") == "Use at least 8 characters."
    assert password_problem("x" * 129) == "Use at most 128 characters."
    assert password_problem("12345678") is None
    assert password_problem("x" * 128) is None


def test_generated_password_alphabet_and_length():
    alphabet = "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    for _ in range(50):
        password = generate_password()
        assert len(password) == 16 and set(password) <= set(alphabet)
    assert generate_password() != generate_password()


def test_session_token_is_43_chars_base64url():
    token = new_session_token()
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", token)
    assert new_session_token() != token


def test_hash_token_is_sha256_hex():
    assert hash_token("abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_run_token_round_trip():
    token = run_token(ttl_s=300)
    assert verify_run_token(token, SECRET, now=1_100) == RunClaims(
        sub="u1", agent_id="a1", task_id="t1", exp=1_300
    )


def test_run_token_expired_rejected():
    with pytest.raises(AuthError):
        verify_run_token(run_token(), SECRET, now=1_000 + 60 + 6)


def test_run_token_with_another_secret_is_rejected():
    with pytest.raises(AuthError):
        verify_run_token(run_token(), "t" * 32, now=1_001)


def test_stream_token_is_not_a_run_token():
    stream = sign_stream_token(Principal(sub="u1", name="n", role="operator"), SECRET, now=1_000)
    with pytest.raises(AuthError):
        verify_run_token(stream, SECRET, now=1_001)


def test_run_token_is_not_a_stream_token():
    with pytest.raises(AuthError):
        verify_stream_token(run_token(), SECRET, now=1_001)
