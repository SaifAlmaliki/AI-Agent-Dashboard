"""Test-only fault injection for the OPC UA mock plant.

This is the one place under the repo that writes to an OPC UA server. It must never be
imported from src/rca, and it only ever talks to the simulator container.
"""

from asyncua import Client

EMERGENCY_STOP_COMMAND = "ns=2;i=25"
RESET_SYSTEM_COMMAND = "ns=2;i=26"


async def _pulse(endpoint: str, node_id: str) -> None:
    async with Client(url=endpoint) as client:
        await client.get_node(node_id).write_value(True)


async def trigger_emergency_stop(endpoint: str) -> None:
    await _pulse(endpoint, EMERGENCY_STOP_COMMAND)


async def reset_system(endpoint: str) -> None:
    await _pulse(endpoint, RESET_SYSTEM_COMMAND)
