import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "rca"

# asyncua calls and request types that change a server; banned in every file
WRITE_NAMES = (
    "write_value",
    "write_values",
    "write_attribute",
    "write_attributes",
    "set_attribute",
    "set_value",
    "set_attr_bit",
    "WriteParameters",
    "WriteValue",
    "WriteRequest",
    "add_nodes",
    "delete_nodes",
    "call_method",
    "uaclient.call",
)
WRITE_PATTERN = re.compile(
    r"(?<!\w)(?:"
    + "|".join(re.escape(n) for n in sorted(WRITE_NAMES, key=len, reverse=True))
    + r")(?!\w)"
)
# the only files that may publish (the local bus, the local replay broker)
PUBLISHERS = ("ingest/bus.py", "connectors/replay.py")
# the only files that may build an MQTT client
MQTT_CLIENT_FILES = ("connectors/mqtt.py", *PUBLISHERS)
OPCUA_FILE = "connectors/opcua.py"

PUBLISH = re.compile(r"\.publish\(")
ASYNCUA_IMPORT = re.compile(r"^\s*(?:from\s+asyncua\b|import\s+asyncua\b)")
MQTT_CLIENT = re.compile(r"\baiomqtt\.Client\(|^\s*from\s+aiomqtt\s+import\b.*\bClient\b")


def offenders(files: dict[str, str]) -> list[str]:
    found = []
    for name, text in files.items():
        for number, line in enumerate(text.splitlines(), start=1):
            where = f"{name}:{number}"
            found.extend(f"{where}: {m.group(0)}" for m in WRITE_PATTERN.finditer(line))
            if name not in PUBLISHERS and PUBLISH.search(line):
                found.append(f"{where}: .publish(")
            if name != OPCUA_FILE and ASYNCUA_IMPORT.search(line):
                found.append(f"{where}: asyncua import")
            if name not in MQTT_CLIENT_FILES and MQTT_CLIENT.search(line):
                found.append(f"{where}: aiomqtt.Client")
    return found


def test_no_plant_writes():
    files = {
        p.relative_to(SRC).as_posix(): p.read_text(encoding="utf-8") for p in SRC.rglob("*.py")
    }
    assert OPCUA_FILE in files and "connectors/mqtt.py" in files
    assert all(name in files for name in PUBLISHERS)
    assert offenders(files) == []


def test_scanner_reports_file_and_line():
    files = {
        "connectors/opcua.py": "from asyncua import Client\nawait node.write_value(1)\n",
        "connectors/mqtt.py": "await client.publish('t')\n",
        "ingest/bus.py": "await client.publish('t')\nnode.set_value(1)\n",
        "workers/other.py": "import asyncua\nfrom asyncua.ua import WriteValue\n",
    }
    assert offenders(files) == [
        "connectors/opcua.py:2: write_value",
        "connectors/mqtt.py:1: .publish(",
        "ingest/bus.py:2: set_value",
        "workers/other.py:1: asyncua import",
        "workers/other.py:2: WriteValue",
        "workers/other.py:2: asyncua import",
    ]


def test_scanner_reports_every_write_name_once():
    for name in WRITE_NAMES:
        line = f"x = self.{name}(1)"
        assert offenders({"ingest/store.py": line}) == [f"ingest/store.py:1: {name}"], name


def test_scanner_does_not_double_report_overlapping_names():
    files = {"a.py": "await n.write_values([1])\nawait n.write_attributes(x)\n"}
    assert offenders(files) == ["a.py:1: write_values", "a.py:2: write_attributes"]


def test_scanner_limits_publish_and_mqtt_clients_to_the_local_modules():
    files = {
        "connectors/replay.py": "c = aiomqtt.Client(hostname=h)\nawait c.publish(t, p)\n",
        "ingest/bus.py": "c = aiomqtt.Client(hostname=h)\nawait c.publish(t, p)\n",
        "connectors/mqtt.py": "c = aiomqtt.Client(hostname=h)\n",
        "workers/ingest_mqtt.py": "except aiomqtt.MqttError:\n    pass\n",
        "workers/evil.py": "c = aiomqtt.Client(hostname=h)\nawait c.publish(t, p)\n",
        "workers/evil2.py": "from aiomqtt import Client, MqttError\n",
    }
    assert offenders(files) == [
        "workers/evil.py:1: aiomqtt.Client",
        "workers/evil.py:2: .publish(",
        "workers/evil2.py:1: aiomqtt.Client",
    ]
