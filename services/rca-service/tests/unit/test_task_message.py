import json
from pathlib import Path

import pytest

from rca.domains.tasks.service import task_message_text

VECTORS = json.loads(
    (Path(__file__).resolve().parents[1] / "fixtures" / "task_message_vectors.json").read_text(
        encoding="utf-8"
    )
)


@pytest.mark.parametrize("vector", VECTORS, ids=[v["task"]["title"][:20] for v in VECTORS])
def test_task_message_text_vectors(vector):
    task = vector["task"]
    assert (
        task_message_text(task["title"], task["result"], task["error"], task.get("source"))
        == vector["expected"]
    )
