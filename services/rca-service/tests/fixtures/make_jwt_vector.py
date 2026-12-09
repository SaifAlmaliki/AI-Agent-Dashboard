"""Builds tests/fixtures/jwt_vector.json: a stream token with a hand-rolled HS256 signature (no JWT
library), so `verify_stream_token` is checked against an independent implementation of the format.

Node no longer signs or verifies tokens (rca-api mints them), so only the Python tests read it.
Regenerate with `uv run python -m tests.fixtures.make_jwt_vector`.
"""

import base64
import hashlib
import hmac
import json
from pathlib import Path

VECTOR_PATH = Path(__file__).with_name("jwt_vector.json")
SECRET = "test-secret-for-the-jwt-vector-0123456789"
HEADER = {"alg": "HS256", "typ": "JWT"}
PAYLOAD = {
    "sub": "user-1",
    "name": "Ada Operator",
    "role": "operator",
    "iat": 1795000000,
    "exp": 1795000060,
    "iss": "blyzk",
    "aud": "blyzk-stream",
    "use": "stream",
}


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _compact(value: dict) -> bytes:
    return json.dumps(value, separators=(",", ":")).encode("utf-8")


def build_vector() -> dict:
    signing_input = f"{_b64url(_compact(HEADER))}.{_b64url(_compact(PAYLOAD))}"
    signature = hmac.new(SECRET.encode("utf-8"), signing_input.encode("ascii"), hashlib.sha256)
    return {
        "secret": SECRET,
        "header": HEADER,
        "payload": PAYLOAD,
        "token": f"{signing_input}.{_b64url(signature.digest())}",
    }


if __name__ == "__main__":
    VECTOR_PATH.write_text(json.dumps(build_vector(), indent=2) + "\n", encoding="utf-8")
