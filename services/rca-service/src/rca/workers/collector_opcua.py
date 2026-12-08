from pathlib import Path

import structlog

from rca.connectors.opcua import NodeMap, OpcuaPointParser, OpcuaSource
from rca.core.db import create_engine
from rca.core.settings import Settings
from rca.core.template import load_template
from rca.ingest.bus import BusPublisher
from rca.ingest.timescale import TimescaleStore
from rca.workers.ingest_mqtt import IngestWorker
from rca.workers.runtime import run_main, run_until_signalled

log = structlog.get_logger()


async def run(settings: Settings) -> int:
    if not settings.OPCUA_ENABLED:
        log.info("opcua_disabled")
        return 0
    if not settings.OPCUA_NODES_FILE:
        raise ValueError("OPCUA_NODES_FILE is required when OPCUA_ENABLED is true")
    node_map = NodeMap.load(settings.OPCUA_NODES_FILE)
    source = OpcuaSource(settings, node_map)
    template = load_template(Path(settings.TEMPLATE_PATH))
    BusPublisher(settings)  # fail fast on a bus that points at the plant broker
    engine = create_engine(settings.RCA_DATABASE_URL)
    worker = IngestWorker(
        source.batches(),
        OpcuaPointParser(source.stats),
        TimescaleStore(engine, template),
        lambda: BusPublisher(settings),
    )
    log.info(
        "opcua_collector_started",
        endpoint=settings.OPCUA_ENDPOINT,
        nodes=len(node_map.node_ids),
        security_policy=settings.OPCUA_SECURITY_POLICY,
    )
    try:
        await run_until_signalled(worker.run())
    finally:
        await engine.dispose()
    return 0


def main() -> None:
    run_main(run)


if __name__ == "__main__":
    main()
