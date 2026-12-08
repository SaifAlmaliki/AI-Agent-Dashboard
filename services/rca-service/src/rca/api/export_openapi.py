"""Writes the committed API contract: `python -m rca.api.export_openapi [--out FILE | --out -]`.

The WebSocket has no OpenAPI representation, so the `StreamMessage` union and its member models
are merged into `components/schemas`; the TypeScript generator then emits them as well.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from rca.api.app import create_app
from rca.core.settings import Settings
from rca.core.template import load_template
from rca.ingest.derived_memory import InMemoryDerivedStore
from rca.ingest.hub import StreamMessage
from rca.ingest.memory import InMemoryStore

SERVICE_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUT = SERVICE_ROOT / "openapi.json"
REF_TEMPLATE = "#/components/schemas/{model}"


def _without_null_defaults(node: Any) -> Any:
    """FastAPI leaves `"default": null` out of the REST schemas; do the same for the stream ones,
    so a model that is in both compares equal."""
    if isinstance(node, dict):
        return {
            key: _without_null_defaults(value)
            for key, value in node.items()
            if not (key == "default" and value is None)
        }
    if isinstance(node, list):
        return [_without_null_defaults(item) for item in node]
    return node


def build_openapi() -> dict[str, Any]:
    template = load_template(SERVICE_ROOT / "config" / "stacker.yaml")
    settings = Settings(
        _env_file=None,
        RCA_DATABASE_URL="postgresql+asyncpg://export:export@localhost/export",
        RCA_SHARED_SECRET="x" * 32,
    )
    app = create_app(
        settings,
        store=InMemoryStore(template),
        derived=InMemoryDerivedStore(),
        template=template,
    )
    spec = app.openapi()

    stream = _without_null_defaults(
        TypeAdapter(StreamMessage).json_schema(ref_template=REF_TEMPLATE, mode="serialization")
    )
    schemas: dict[str, Any] = spec.setdefault("components", {}).setdefault("schemas", {})
    for name, schema in {**stream.pop("$defs", {}), "StreamMessage": stream}.items():
        if schemas.setdefault(name, schema) != schema:
            raise ValueError(f"schema {name!r} differs between the REST and stream contracts")
    return spec


def render(spec: dict[str, Any]) -> str:
    return json.dumps(spec, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m rca.api.export_openapi")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="output file, or - for stdout")
    args = parser.parse_args(argv)
    text = render(build_openapi())
    if args.out == "-":
        sys.stdout.write(text)
    else:
        Path(args.out).write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
