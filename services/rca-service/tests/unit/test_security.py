import base64
import json
import re
from pathlib import Path

import pytest

from rca.core.auth import AuthError, Principal, sign_token
from rca.core.security import (
    DUMMY_PASSWORD_HASH,
    RunClaims,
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
    assert len(DUMMY_PASSWORD_HASH.split("$")) == 6
    assert verify_password("", DUMMY_PASSWORD_HASH) is False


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
    stream = sign_token(Principal(sub="u1", name="n", role="operator"), SECRET, now=1_000)
    with pytest.raises(AuthError):
        verify_run_token(stream, SECRET, now=1_001)


def test_run_token_is_not_a_stream_token():
    from rca.core.auth import verify_token

    with pytest.raises(AuthError):
        verify_token(run_token(), SECRET, now=1_001)
