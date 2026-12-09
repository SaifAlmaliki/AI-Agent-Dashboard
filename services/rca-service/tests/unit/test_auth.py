import json
import subprocess
import sys
import time

import jwt
import pytest
from tests.fixtures.make_jwt_vector import VECTOR_PATH, build_vector

from rca.core.auth import AuthError, Principal, sign_stream_token, verify_stream_token

VECTOR = json.loads(VECTOR_PATH.read_text(encoding="utf-8"))
IAT = VECTOR["payload"]["iat"]
SECRET = VECTOR["secret"]


def _token(secret: str = SECRET, **overrides) -> str:
    payload = {**VECTOR["payload"], **overrides}
    payload = {k: v for k, v in payload.items() if v is not None}
    return jwt.encode(payload, secret, algorithm="HS256")


def test_committed_vector_matches_generator():
    assert VECTOR == build_vector()


def test_verify_vector():
    principal = verify_stream_token(VECTOR["token"], SECRET, now=IAT + 10)
    assert principal == Principal(sub="user-1", name="Ada Operator", role="operator")


def test_verify_accepts_leeway_both_sides():
    assert verify_stream_token(VECTOR["token"], SECRET, now=IAT - 5).sub == "user-1"
    assert verify_stream_token(VECTOR["token"], SECRET, now=IAT + 60 + 4).sub == "user-1"


@pytest.mark.parametrize("now", [IAT - 6, IAT + 60 + 5, IAT + 3600])
def test_rejects_outside_validity_window(now):
    with pytest.raises(AuthError):
        verify_stream_token(VECTOR["token"], SECRET, now=now)


def test_rejects_expired_wrong_aud_wrong_secret():
    now = IAT + 10
    with pytest.raises(AuthError):
        verify_stream_token(VECTOR["token"], SECRET, now=IAT + 120)
    with pytest.raises(AuthError):
        verify_stream_token(_token(aud="other"), SECRET, now=now)
    with pytest.raises(AuthError):
        verify_stream_token(_token(iss="other"), SECRET, now=now)
    with pytest.raises(AuthError):
        verify_stream_token(VECTOR["token"], "another-secret-another-secret-123456", now=now)


@pytest.mark.parametrize("missing", ["exp", "iat", "sub", "role", "use"])
def test_rejects_missing_required_claim(missing):
    with pytest.raises(AuthError):
        verify_stream_token(_token(**{missing: None}), SECRET, now=IAT + 10)


def test_rejects_unknown_role_and_garbage():
    with pytest.raises(AuthError):
        verify_stream_token(_token(role="root"), SECRET, now=IAT + 10)
    with pytest.raises(AuthError):
        verify_stream_token("not-a-jwt", SECRET, now=IAT + 10)
    with pytest.raises(AuthError):
        verify_stream_token("", SECRET, now=IAT + 10)


@pytest.mark.filterwarnings("ignore::jwt.warnings.InsecureKeyLengthWarning")
def test_rejects_non_hs256_algorithm():
    forged = jwt.encode(VECTOR["payload"], SECRET, algorithm="HS512")
    with pytest.raises(AuthError):
        verify_stream_token(forged, SECRET, now=IAT + 10)
    unsigned = jwt.encode(VECTOR["payload"], None, algorithm="none")
    with pytest.raises(AuthError):
        verify_stream_token(unsigned, SECRET, now=IAT + 10)


@pytest.mark.parametrize("role", ["admin", "engineer", "operator"])
def test_accepts_every_role(role):
    assert verify_stream_token(_token(role=role), SECRET, now=IAT + 10).role == role


def test_rejects_the_retired_member_role():
    with pytest.raises(AuthError, match="unknown role"):
        verify_stream_token(_token(role="member"), SECRET, now=IAT + 10)


def test_sign_stream_token_round_trip():
    token = sign_stream_token(Principal(sub="s", name="n", role="engineer"), SECRET, now=IAT)
    assert verify_stream_token(token, SECRET, now=IAT + 1) == Principal(
        sub="s", name="n", role="engineer"
    )
    claims = jwt.decode(
        token,
        SECRET,
        algorithms=["HS256"],
        audience="blyzk-stream",
        options={"verify_exp": False, "verify_iat": False},
    )
    assert (claims["iss"], claims["exp"] - claims["iat"], claims["use"]) == ("blyzk", 60, "stream")


def test_dev_token_cli_prints_a_valid_token(tmp_path):
    env = {
        "PATH": "",
        "RCA_DATABASE_URL": "postgresql+asyncpg://u:p@localhost/twin",
        "RCA_SHARED_SECRET": SECRET,
        "SYSTEMROOT": "C:\\Windows",
    }
    out = subprocess.run(
        [sys.executable, "-m", "rca.core.auth", "dev-token", "--role", "engineer", "--name", "Bo"],
        capture_output=True,
        text=True,
        check=True,
        cwd=tmp_path,
        env=env,
    )
    principal = verify_stream_token(out.stdout.strip(), SECRET, now=time.time())
    assert principal == Principal(sub="dev", name="Bo", role="engineer")


def test_rejects_the_old_audience_and_any_other_use():
    now = IAT + 10
    with pytest.raises(AuthError):
        verify_stream_token(_token(aud="rca-api"), SECRET, now=now)
    with pytest.raises(AuthError, match="not a stream token"):
        verify_stream_token(_token(use="session"), SECRET, now=now)
