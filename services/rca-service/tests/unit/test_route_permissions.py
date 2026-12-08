from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute, iter_route_contexts

PUBLIC_PATHS = {"/v1/health", "/v1/ready", "/v1/auth/sign-in", "/v1/auth/setup-status"}
# (method, path) of every route that lets a background run in; each task that adds one extends it
RUN_ALLOWED: set[tuple[str, str]] = set()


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


def test_every_plant_route_needs_a_plant_or_incident_permission(build_app):
    for route in api_routes(build_app()):
        if route.path in PUBLIC_PATHS:
            continue
        assert any(req.required_permission is not None for req in requirements(route.dependant)), (
            route.path
        )


def test_only_listed_routes_allow_runs(build_app):
    allowing = {
        (method, route.path)
        for route in api_routes(build_app())
        for method in route.methods
        if any(req.allow_run for req in requirements(route.dependant))
    }
    assert allowing == RUN_ALLOWED
