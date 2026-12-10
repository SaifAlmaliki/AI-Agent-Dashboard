# Third-party notices

The plant twin (`services/rca-service`, `infra/`, `docker-compose.yml`) adapts patterns from the open-source projects
below. Licences were checked against each repository's LICENSE file on 2026-12-07. No code from non-permissive sources is
used. Where a file is copied or fetched, its original header stays intact.

## Source projects

| Project | Licence | URL | Used for |
| --- | --- | --- | --- |
| NVIDIA Multi-Agent Intelligent Warehouse | Apache-2.0 | https://github.com/NVIDIA-AI-Blueprints/Multi-Agent-Intelligent-Warehouse | Patterns only: orchestration and human-approval design. No code copied. |
| IndustriAgents OPCUA-MCP | MIT, © 2025 Midhun Xavier | https://github.com/IndustriAgents/OPCUA-MCP | Mock plant for the OPC UA collector. `infra/opcua-sim/Dockerfile` downloads `packages/mock-server/opcua_local_server.py` at image build time from commit `57797962fb51edcb13412cfa9062cd9e018f4ab8`. The file is not vendored in this repository. Read-only profile ideas. |
| IndustriAgents MQTT-MCP / IndustriConnect | MIT | https://github.com/IndustriAgents/MQTT-MCP, https://github.com/IndustriAgents/IndustriConnect | Patterns only: read-only MQTT profile ideas. No code copied. |
| DoWhy | MIT | https://github.com/py-why/dowhy | Python dependency from Phase 4 (causal analysis). Not used in Phase 1. |
| Salesforce PyRCA | BSD-3-Clause | https://github.com/salesforce/PyRCA | Ideas only. Not a dependency, no code copied. |
| AWS sample-agent-rca-smartmanuf | MIT-0 | https://github.com/aws-samples/sample-agent-rca-smartmanuf | Step structure of the 8D / Ishikawa analysis only. No code copied, no Bedrock. |
| NVIDIA video-search-and-summarization | Apache-2.0 | https://github.com/NVIDIA-AI-Blueprints/video-search-and-summarization | Interface shape only (Phase 6). Its separate data licence is not used. No code copied. |

## Runtime container images

These images are pulled by the Compose stack and its Nginx override. They are not redistributed in this repository.

| Image | Licence | URL | Notes |
| --- | --- | --- | --- |
| `timescale/timescaledb-ha:pg17` | PostgreSQL License (PostgreSQL), Apache-2.0 and Timescale License (TimescaleDB), PostgreSQL License (pgvector) | https://github.com/timescale/timescaledb, https://github.com/pgvector/pgvector | TimescaleDB source is Apache-2.0 outside its `tsl` directory and Timescale License inside it. The Timescale License covers features such as retention policies, which the twin uses on a single self-hosted instance. The image also contains other packages with their own licences. |
| `eclipse-mosquitto:2` | EPL-2.0 OR BSD-3-Clause (EDL-1.0) | https://github.com/eclipse-mosquitto/mosquitto | Dev MQTT broker. |
| `nginx:1.30-alpine` | BSD-2-Clause (Nginx) | https://hub.docker.com/_/nginx | HTTPS and WebSocket reverse proxy. The image also contains other packages with their own licences. |
| `python:3.13-slim`, `ghcr.io/astral-sh/uv` | Python Software Foundation License, MIT or Apache-2.0 | https://hub.docker.com/_/python, https://github.com/astral-sh/uv | Base image and build tool of `services/rca-service/Dockerfile`. |

Python dependencies of `services/rca-service` are listed in `pyproject.toml` and locked in `uv.lock`; each keeps its own licence.
