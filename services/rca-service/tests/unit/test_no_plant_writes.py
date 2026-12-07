from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "rca"

BANNED_EVERYWHERE = ("write_value", "write_values", "call_method", "set_value(")
BANNED_IN_SOURCES = {
    "connectors/mqtt.py": (".publish(",),
    "connectors/opcua.py": (".publish(",),
}


def offenders(files: dict[str, str]) -> list[str]:
    found = []
    for name, text in files.items():
        banned = BANNED_EVERYWHERE + BANNED_IN_SOURCES.get(name, ())
        for number, line in enumerate(text.splitlines(), start=1):
            found.extend(f"{name}:{number}: {token}" for token in banned if token in line)
    return found


def test_no_plant_writes():
    files = {
        p.relative_to(SRC).as_posix(): p.read_text(encoding="utf-8") for p in SRC.rglob("*.py")
    }
    assert "connectors/opcua.py" in files and "connectors/mqtt.py" in files
    assert offenders(files) == []


def test_scanner_reports_file_and_line():
    files = {
        "connectors/opcua.py": "x = 1\nawait node.write_value(1)\n",
        "connectors/mqtt.py": "await client.publish('t')\n",
        "ingest/bus.py": "await client.publish('t')\nnode.set_value(1)\n",
    }
    assert offenders(files) == [
        "connectors/opcua.py:2: write_value",
        "connectors/mqtt.py:1: .publish(",
        "ingest/bus.py:2: set_value(",
    ]
