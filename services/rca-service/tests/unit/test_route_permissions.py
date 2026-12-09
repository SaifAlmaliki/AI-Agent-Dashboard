from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute, iter_route_contexts

from rca.api.deps import PrincipalDep, require
from rca.core.auth import Principal
from rca.core.permissions import Permission

PUBLIC_PATHS = {"/v1/health", "/v1/ready", "/v1/auth/sign-in", "/v1/auth/setup-status"}
# (method, path) of every route that lets a background run in; each task that adds one extends it
RUN_ALLOWED: set[tuple[str, str]] = {
    ("GET", "/v1/agents/{id}"),
    ("POST", "/v1/usage"),
    ("GET", "/v1/agents/{id}/browser"),
    ("POST", "/v1/agents/{id}/browser"),
    ("POST", "/v1/agents/{id}/browser/lease"),
    ("PUT", "/v1/agents/{id}/browser/lease"),
    ("POST", "/v1/agents/{id}/browser/lease/abort"),
    ("POST", "/v1/agents/{id}/browser/lease/release"),
    ("POST", "/v1/agents/{id}/browser/current-url"),
    ("POST", "/v1/agents/{id}/browser/hosts"),
    ("POST", "/v1/tasks/{id}/claim"),
    ("POST", "/v1/tasks/{id}/finish"),
    ("GET", "/v1/widgets/{id}"),
    ("POST", "/v1/widgets/{id}/data"),
}
# The Phase-2 plant routers, until Task 17 folds them into the domain layout
PLANT_PREFIXES = (
    "/v1/meta",
    "/v1/assets",
    "/v1/tags",
    "/v1/series",
    "/v1/alarms",
    "/v1/stops",
    "/v1/incidents",
    "/v1/anomalies",
)
PLANT_PERMISSIONS = {Permission.PLANT_READ, Permission.INCIDENTS_READ, Permission.INCIDENTS_DISMISS}


def requirements(dependant: Dependant) -> list:
    found = []
    for sub in dependant.dependencies:
        if getattr(sub.call, "require_marker", False):
            found.append(sub.call)
        found.extend(requirements(sub))
    return found


def api_routes(app) -> list:
    # app.routes holds lazily included routers: iter_route_contexts resolves prefixes and the
    # router-level dependencies each route ends up with
    return [
        ctx for ctx in iter_route_contexts(app.routes) if isinstance(ctx.original_route, APIRoute)
    ]


def test_walker_sees_requirements_through_included_routers_and_not_through_bare_principals():
    """Guards the walker itself against FastAPI internals changing: a route with no `require`,
    and one that only depends on the principal, must both report nothing."""
    app = FastAPI()
    router = APIRouter()

    @router.get("/bare")
    async def bare(): ...

    @router.get("/principal-only")
    async def principal_only(principal: PrincipalDep): ...

    @router.get("/guarded")
    async def guarded(p: Annotated[Principal, Depends(require(Permission.AGENTS_USE))]): ...

    guarded_router = APIRouter(dependencies=[Depends(require(Permission.PLANT_READ))])

    @guarded_router.get("/router-level")
    async def router_level(): ...

    app.include_router(router, prefix="/v1")
    app.include_router(guarded_router, prefix="/v1")

    found = {ctx.path: requirements(ctx.dependant) for ctx in api_routes(app)}
    assert found["/v1/bare"] == [] and found["/v1/principal-only"] == []
    assert [req.required_permission for req in found["/v1/guarded"]] == [Permission.AGENTS_USE]
    assert [req.required_permission for req in found["/v1/router-level"]] == [Permission.PLANT_READ]


def test_every_route_declares_a_permission_or_is_public(build_app):
    routes = api_routes(build_app())
    assert len(routes) >= 15  # the walk really sees the plant routes
    undeclared = [
        f"{sorted(route.methods)} {route.path}"
        for route in routes
        if route.path not in PUBLIC_PATHS and not requirements(route.dependant)
    ]
    assert undeclared == []


def test_public_routes_are_not_guarded(build_app):
    for route in api_routes(build_app()):
        if route.path in PUBLIC_PATHS:
            assert requirements(route.dependant) == [], route.path


def test_plant_routes_ask_for_plant_or_incident_permissions_only(build_app):
    plant = [r for r in api_routes(build_app()) if r.path.startswith(PLANT_PREFIXES)]
    assert len(plant) == 13
    for route in plant:
        needed = {req.required_permission for req in requirements(route.dependant)}
        assert needed and needed <= PLANT_PERMISSIONS, route.path


def test_only_listed_routes_allow_runs(build_app):
    allowing = {
        (method, route.path)
        for route in api_routes(build_app())
        for method in route.methods
        if any(req.allow_run for req in requirements(route.dependant))
    }
    assert allowing == RUN_ALLOWED
