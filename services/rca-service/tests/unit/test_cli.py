import pytest

from rca import cli
from rca.core.errors import Validation
from rca.core.security import MIN_LENGTH, PASSWORD_ALPHABET


class FakeEngine:
    def __init__(self) -> None:
        self.disposed = False

    async def dispose(self) -> None:
        self.disposed = True


class FakeService:
    """Stands in for `rca.domains.users.service`: records the calls, optionally has the email."""

    def __init__(self, existing: bool = False) -> None:
        self.existing = existing
        self.created: list[dict] = []
        self.promoted: list[dict] = []

    async def email_exists(self, _engine, email):
        return self.existing

    async def create_admin(self, _engine, **fields):
        # The CLI looks the email up first, so an existing account is never hashed for nothing
        assert not self.existing, "create_admin called for an existing email"
        if len(fields["password"]) < MIN_LENGTH:
            raise Validation("Use at least 8 characters.", code="weak_password")
        self.created.append(fields)

    async def promote_to_admin(self, _engine, **fields):
        self.promoted.append(fields)


@pytest.fixture
def run(monkeypatch):
    def start(service: FakeService, argv: list[str], answer: str | None = None):
        engine = FakeEngine()
        monkeypatch.setattr(cli, "_engine", lambda: engine)
        monkeypatch.setattr(cli, "service", service)
        asked: list[str] = []

        def ask(question: str) -> str:
            asked.append(question)
            if answer is None:
                raise EOFError
            return answer

        code = cli.main(["create-admin", *argv], ask=ask)
        assert engine.disposed
        return code, asked

    return start


def test_prints_generated_password(run, capsys):
    service = FakeService()
    code, asked = run(service, ["--email", "ada@example.com", "--name", "Ada"])
    out = capsys.readouterr().out
    assert code == 0 and asked == []
    (created,) = service.created
    assert created["email"] == "ada@example.com" and created["name"] == "Ada"
    password = created["password"]
    assert len(password) == 16 and set(password) <= set(PASSWORD_ALPHABET)
    assert "Created admin ada@example.com." in out and f"Password: {password}" in out


def test_given_password_is_not_printed(run, capsys):
    code, _ = run(
        FakeService(), ["--email", "a@x.dev", "--name", "Ada", "--password", "a long enough one"]
    )
    assert code == 0
    assert "a long enough one" not in capsys.readouterr().out


def test_existing_email_needs_confirmation(run, capsys):
    refused, accepted = FakeService(existing=True), FakeService(existing=True)
    argv = ["--email", "ada@example.com", "--name", "Ada"]

    code, asked = run(refused, argv, answer="n")
    assert code == 0 and len(asked) == 1 and refused.promoted == []
    out = capsys.readouterr().out
    assert "Nothing changed." in out and "Password:" not in out

    code, _ = run(accepted, argv, answer="Y")
    assert code == 0
    (promoted,) = accepted.promoted
    assert promoted["email"] == "ada@example.com"
    assert f"Password: {promoted['password']}" in capsys.readouterr().out


def test_yes_skips_the_question(run):
    service = FakeService(existing=True)
    code, asked = run(service, ["--email", "ada@example.com", "--name", "Ada", "--yes"])
    assert code == 0 and asked == [] and len(service.promoted) == 1


def test_no_answer_available_is_an_error_not_a_crash(run, capsys):
    service = FakeService(existing=True)
    code, _ = run(service, ["--email", "ada@example.com", "--name", "Ada"], answer=None)
    assert code == 1 and service.promoted == []
    assert "--yes" in capsys.readouterr().err


def test_a_bad_password_exits_with_1_and_a_message(run, capsys):
    code, _ = run(FakeService(), ["--email", "a@x.dev", "--name", "Ada", "--password", "short"])
    captured = capsys.readouterr()
    assert code == 1 and "Use at least 8 characters." in captured.err
    assert "Created" not in captured.out
