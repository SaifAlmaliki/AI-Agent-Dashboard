# IndustriAgents OPCUA-MCP mock plant (MIT), pinned to a full commit SHA.
FROM python:3.13-slim

RUN pip install --no-cache-dir "asyncua>=2.1,<2.2" \
    && useradd --system --no-create-home sim

WORKDIR /app
ADD --chmod=644 https://raw.githubusercontent.com/IndustriAgents/OPCUA-MCP/57797962fb51edcb13412cfa9062cd9e018f4ab8/packages/mock-server/opcua_local_server.py /app/opcua_local_server.py

USER sim
EXPOSE 4840
CMD ["python", "/app/opcua_local_server.py", "--endpoint", "opc.tcp://0.0.0.0:4840/freeopcua/server/"]
