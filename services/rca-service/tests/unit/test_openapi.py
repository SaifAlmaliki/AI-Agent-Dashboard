from pathlib import Path

from rca.api.export_openapi import DEFAULT_OUT, build_openapi, render

STREAM_MODELS = {
    "StreamMessage",
    "HelloMessage",
    "TagsMessage",
    "AlarmMessage",
    "ModeMessage",
    "StateMessage",
    "IncidentMessage",
    "AnomalyMessage",
    "LaggedMessage",
}


def test_committed_openapi_is_current():
    assert Path(DEFAULT_OUT).read_text(encoding="utf-8") == render(build_openapi()), (
        "run `uv run python -m rca.api.export_openapi` and commit openapi.json"
    )


def test_contract_includes_the_stream_union_and_its_members():
    schemas = build_openapi()["components"]["schemas"]
    assert STREAM_MODELS <= set(schemas)
    union = schemas["StreamMessage"]
    assert union["discriminator"]["propertyName"] == "type"
    assert {ref["$ref"] for ref in union["oneOf"]} == {
        f"#/components/schemas/{name}" for name in STREAM_MODELS - {"StreamMessage"}
    }
    assert "type" in schemas["HelloMessage"]["required"]


def test_creating_a_dashboard_documents_its_name_errors_and_publishes_the_form_limit():
    spec = build_openapi()
    assert "400" in spec["paths"]["/v1/dashboards"]["post"]["responses"]
    assert (
        spec["components"]["schemas"]["CreateDashboardIn"]["properties"]["name"]["maxLength"] == 40
    )


def test_creating_an_agent_documents_its_errors_and_publishes_the_form_limits():
    spec = build_openapi()
    assert "400" in spec["paths"]["/v1/agents"]["post"]["responses"]
    assert "404" in spec["paths"]["/v1/agents/{id}"]["delete"]["responses"]
    properties = spec["components"]["schemas"]["CreateAgentIn"]["properties"]
    assert properties["name"]["maxLength"] == 40
    assert properties["instructions"]["anyOf"][0]["maxLength"] == 4000


def test_usage_report_has_camel_case_query_parameters_and_todays_shape():
    spec = build_openapi()
    report = spec["paths"]["/v1/usage/report"]["get"]
    assert [p["name"] for p in report["parameters"]] == ["days", "userId"]
    assert "403" in report["responses"]
    shape = spec["components"]["schemas"]["UsageReport"]
    assert set(shape["required"]) == {
        "days",
        "from",
        "totals",
        "daily",
        "byAgent",
        "byModel",
        "bySource",
        "byKind",
        "activity",
    }
    assert shape["properties"]["days"]["enum"] == [7, 30, 90]
    assert "404" in spec["paths"]["/v1/usage"]["post"]["responses"]
    assert "403" not in spec["paths"]["/v1/usage"]["post"]["responses"]


def test_browser_endpoints_document_their_conflicts_and_the_state_shape():
    spec = build_openapi()
    base = spec["paths"]["/v1/agents/{id}/browser"]
    assert set(base) == {"get", "post", "delete"}
    assert "409" in base["delete"]["responses"] and "409" not in base["get"]["responses"]
    lease = spec["paths"]["/v1/agents/{id}/browser/lease"]
    assert set(lease) == {"post", "put"} and "409" in lease["post"]["responses"]
    assert "409" in lease["put"]["responses"]
    state = spec["components"]["schemas"]["BrowserStateOut"]
    assert set(state["required"]) == {
        "contextId",
        "signedInHosts",
        "sessionId",
        "sessionKind",
        "liveViewUrl",
        "currentUrl",
        "leaseExpiresAt",
        "lastSessionEndedAt",
        "open",
    }


def test_task_endpoints_document_their_conflicts_and_the_run_payload():
    spec = build_openapi()
    tasks = spec["paths"]["/v1/agents/{id}/tasks"]
    assert set(tasks) == {"get", "post"}
    assert tasks["post"]["responses"]["201"] and "409" in tasks["post"]["responses"]
    assert [p["name"] for p in tasks["get"]["parameters"]] == ["id", "limit"]
    assert "409" in spec["paths"]["/v1/tasks/{id}/claim"]["post"]["responses"]
    assert "204" in spec["paths"]["/v1/tasks/{id}/finish"]["post"]["responses"]
    schemas = spec["components"]["schemas"]
    assert set(schemas["TaskSummary"]["required"]) == {
        "id",
        "title",
        "status",
        "result",
        "error",
        "createdAt",
    }
    assert set(schemas["TaskForRun"]["required"]) == {"task", "agent", "widget", "schedule"}
    assert set(schemas["FinishIn"]["required"]) == {
        "usedBrowser",
        "touchedPrivateData",
        "actionsTaken",
    }
    assert schemas["StartTaskIn"]["properties"]["title"]["maxLength"] == 120


def test_widget_endpoints_have_camel_case_queries_and_document_their_errors():
    spec = build_openapi()
    listing = spec["paths"]["/v1/widgets"]["get"]
    assert [p["name"] for p in listing["parameters"]] == ["agentId", "dashboardId"]
    assert set(spec["paths"]["/v1/widgets/{id}"]) == {"get", "patch", "delete"}
    assert "404" in spec["paths"]["/v1/widgets/{id}"]["patch"]["responses"]
    assert "204" in spec["paths"]["/v1/widgets/{id}"]["delete"]["responses"]
    duplicate = spec["paths"]["/v1/widgets/{id}/duplicate"]["post"]["responses"]
    assert "201" in duplicate and "409" in duplicate
    layout = spec["paths"]["/v1/dashboards/{id}/layout"]["put"]["responses"]
    assert "204" in layout and "404" in layout
    schemas = spec["components"]["schemas"]
    assert "nextRunAt" in schemas["WidgetRecord"]["required"]
    assert schemas["SaveLayoutIn"]["properties"]["items"]["maxItems"] == 200
    assert {"WidgetData", "WidgetDesign", "WidgetBox", "WidgetAppearance"} <= set(schemas)


def test_widget_proposal_and_update_endpoints_are_documented():
    spec = build_openapi()
    paths = spec["paths"]
    proposals = paths["/v1/agents/{id}/widget-proposals"]["post"]["responses"]
    assert "201" in proposals and "404" in proposals and "409" in proposals
    select = paths["/v1/widgets/{id}/select"]["post"]["responses"]
    assert "200" in select and "404" in select and "409" in select
    assert "204" in paths["/v1/widgets/{id}/data"]["post"]["responses"]
    assert "404" in paths["/v1/widgets/{id}/schedule"]["patch"]["responses"]
    assert "202" in paths["/v1/widgets/{id}/refresh"]["post"]["responses"]
    schemas = spec["components"]["schemas"]
    assert set(schemas["ProposeWidgetIn"]["required"]) == {
        "title",
        "subtitle",
        "data",
        "designs",
        "schedule",
        "refreshBrief",
        "timezone",
        "isPrivate",
    }
    assert schemas["ProposeWidgetIn"]["properties"]["designs"]["maxItems"] == 4
    assert set(schemas["SelectDesignIn"]["required"]) == {"design", "resolvedDesign"}
    assert set(schemas["SelectedWidget"]["required"]) == {"kind", "widget"}
    assert set(schemas["WriteDataIn"]["required"]) == {"data", "isPrivate", "appendSeries"}
    assert set(schemas["ScheduleChanged"]["required"]) == {"widget", "moved", "enabledChanged"}


def test_schedule_endpoints_are_documented():
    spec = build_openapi()
    paths = spec["paths"]
    assert set(paths["/v1/schedules/{id}"]) == {"get", "patch", "delete"}
    assert "201" in paths["/v1/agents/{id}/schedule-proposals"]["post"]["responses"]
    assert "409" in paths["/v1/agents/{id}/schedule-proposals"]["post"]["responses"]
    confirm = paths["/v1/schedules/{id}/confirm"]["post"]["responses"]
    assert {"200", "404", "409"} <= set(confirm)
    assert {"202", "404"} <= set(paths["/v1/schedules/{id}/run"]["post"]["responses"])
    assert "409" in paths["/v1/schedules/{id}"]["patch"]["responses"]
    assert "204" in paths["/v1/schedules/{id}"]["delete"]["responses"]
    runs = next(
        p for p in paths["/v1/agents/{id}/scheduling"]["get"]["parameters"] if p["name"] == "runs"
    )
    assert (runs["schema"]["minimum"], runs["schema"]["maximum"]) == (1, 200)
    schemas = spec["components"]["schemas"]
    assert set(schemas["SchedulingView"]["required"]) == {"widgets", "tasks", "runs", "hasMoreRuns"}
    assert "jobsAvailable" not in schemas["SchedulingView"]["properties"]  # CloudHike is gone
    assert set(schemas["ConfirmScheduleOut"]["required"]) == {"schedule", "nextRunAt"}
    assert "dueSince" in schemas["ScheduleOut"]["required"]
    assert "jobScheduleIds" not in schemas["ScheduleOut"]["properties"]


def test_contract_lists_every_v1_route_with_bearer_security():
    spec = build_openapi()
    assert set(spec["paths"]) == {
        "/v1/health",
        "/v1/ready",
        "/v1/auth/sign-in",
        "/v1/auth/sign-out",
        "/v1/auth/session",
        "/v1/auth/stream-token",
        "/v1/auth/change-password",
        "/v1/auth/setup-status",
        "/v1/users",
        "/v1/users/generated-password",
        "/v1/users/{id}",
        "/v1/users/{id}/reset-password",
        "/v1/users/{id}/disable",
        "/v1/users/{id}/enable",
        "/v1/dashboards",
        "/v1/dashboards/{id}/appearance",
        "/v1/agents",
        "/v1/agents/{id}",
        "/v1/agents/{id}/browser",
        "/v1/agents/{id}/browser/lease",
        "/v1/agents/{id}/browser/lease/abort",
        "/v1/agents/{id}/browser/lease/release",
        "/v1/agents/{id}/browser/current-url",
        "/v1/agents/{id}/browser/hosts",
        "/v1/agents/{id}/messages",
        "/v1/agents/{id}/model-context",
        "/v1/agents/{id}/approvals/{cardId}/claim",
        "/v1/agents/{id}/approvals/{cardId}/result",
        "/v1/usage",
        "/v1/usage/report",
        "/v1/agents/{id}/tasks",
        "/v1/tasks/{id}/claim",
        "/v1/tasks/{id}/finish",
        "/v1/widgets",
        "/v1/widgets/{id}",
        "/v1/widgets/{id}/duplicate",
        "/v1/agents/{id}/widget-proposals",
        "/v1/widgets/{id}/select",
        "/v1/widgets/{id}/data",
        "/v1/widgets/{id}/schedule",
        "/v1/widgets/{id}/refresh",
        "/v1/dashboards/{id}/layout",
        "/v1/agents/{id}/schedule-proposals",
        "/v1/agents/{id}/schedules",
        "/v1/agents/{id}/scheduling",
        "/v1/schedules/{id}",
        "/v1/schedules/{id}/confirm",
        "/v1/schedules/{id}/run",
        "/v1/meta",
        "/v1/assets",
        "/v1/assets/{stacker}",
        "/v1/tags",
        "/v1/series",
        "/v1/alarms",
        "/v1/alarms/per-stacker",
        "/v1/alarms/top",
        "/v1/stops",
        "/v1/incidents",
        "/v1/incidents/{id}",
        "/v1/incidents/{id}/dismiss",
        "/v1/anomalies",
    }
    assert "security" not in spec["paths"]["/v1/health"]["get"]
    assert "security" not in spec["paths"]["/v1/auth/sign-in"]["post"]
    assert "security" not in spec["paths"]["/v1/auth/setup-status"]["get"]
    assert spec["paths"]["/v1/users"]["get"]["security"] == [{"HTTPBearer": []}]
    assert spec["paths"]["/v1/auth/session"]["get"]["security"] == [{"HTTPBearer": []}]
    assert spec["paths"]["/v1/assets"]["get"]["security"] == [{"HTTPBearer": []}]


PLANT_ROUTERS = ("meta", "assets", "tags", "series", "alarms", "stops", "incidents", "anomalies")
PLANT_OPERATIONS = 13  # meta, assets x2, tags, series, alarms x3, stops, incidents x3, anomalies


def plant_operations(spec: dict) -> list[dict]:
    return [
        operation
        for item in spec["paths"].values()
        for operation in item.values()
        if "plant" in operation.get("tags", [])
    ]


def property_names(spec: dict, node, seen: set[str]) -> set[str]:
    """Every property name reachable from a schema node, following `$ref`s once each."""
    names: set[str] = set()
    if isinstance(node, dict):
        ref = node.get("$ref")
        if ref is not None and ref not in seen:
            seen.add(ref)
            names |= property_names(
                spec, spec["components"]["schemas"][ref.rsplit("/", 1)[-1]], seen
            )
        names |= set(node.get("properties", {}))
        for key, value in node.items():
            if key != "properties":
                names |= property_names(spec, value, seen)
        for value in node.get("properties", {}).values():
            names |= property_names(spec, value, seen)
    elif isinstance(node, list):
        for item in node:
            names |= property_names(spec, item, seen)
    return names


def test_plant_routes_are_tagged_plant():
    spec = build_openapi()
    tagged = {
        (path, method)
        for path, item in spec["paths"].items()
        for method, operation in item.items()
        if "plant" in operation.get("tags", [])
    }
    assert len(tagged) == PLANT_OPERATIONS
    plant_paths = {path for path, _ in tagged}
    plant_prefixes = tuple(f"/v1/{name}" for name in PLANT_ROUTERS)
    untagged = {path for path in spec["paths"] if path.startswith(plant_prefixes)} - plant_paths
    assert untagged == set()


def test_plant_json_is_camel_case():
    spec = build_openapi()
    operations = plant_operations(spec)
    names: set[str] = set()
    for operation in operations:
        names |= property_names(spec, operation.get("requestBody", {}), set())
        names |= property_names(spec, operation["responses"], set())
    assert {"sourceMode", "serverNow", "detectLastSeen", "alertNumber", "windowStart"} <= names
    assert {name for name in names if "_" in name} == set()


def test_plant_query_params_are_camel_case():
    spec = build_openapi()
    params = {p["name"] for op in plant_operations(spec) for p in op.get("parameters", [])}
    assert {"includeShort", "showIgnored", "showInfo", "includeIgnored", "stepS"} <= params
    assert {name for name in params if "_" in name} == set()


def test_stream_messages_are_camel_case():
    spec = build_openapi()
    names = property_names(spec, {"$ref": "#/components/schemas/StreamMessage"}, set())
    assert {"sourceMode", "activeAlarms", "assetPath", "gatewayTs", "rawKey"} <= names
    assert {name for name in names if "_" in name} == set()


def test_stream_token_endpoint_is_documented():
    spec = build_openapi()
    post = spec["paths"]["/v1/auth/stream-token"]["post"]
    assert post["security"] == [{"HTTPBearer": []}] and "200" in post["responses"]
    assert set(spec["components"]["schemas"]["StreamTokenOut"]["required"]) == {
        "token",
        "expiresIn",
    }
