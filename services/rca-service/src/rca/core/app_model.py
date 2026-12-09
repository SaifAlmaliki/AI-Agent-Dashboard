from typing import Any

from fastapi import Query
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel
from pydantic_core import PydanticUndefined


class AppModel(BaseModel):
    """Base of every app request/response model: camelCase on the wire, snake_case in Python.

    FastAPI serialises by alias, so a field `created_at` is `createdAt` in JSON.
    """

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


class FrozenModel(AppModel):
    """A read-only AppModel: the plant's events, rows and responses."""

    model_config = ConfigDict(frozen=True)


class Stored(AppModel):
    """A payload kept as saved (chat cards, a widget's data and design). Fields this API doesn't
    know (`cadence`, `layouts`, `medium` on payloads saved before they were dropped) are kept and
    handed back unchanged."""

    model_config = ConfigDict(extra="allow")


def query_alias(name: str, default: Any = PydanticUndefined, **kwargs: Any) -> Any:
    """A query parameter that is camelCase on the wire and snake_case in Python. Used inside
    `Annotated`, the repo's style: `user_id: Annotated[str | None, query_alias("user_id")] = None`
    reads `?userId=` and never `?user_id=`. With no default anywhere the parameter is required;
    `default` is for the plain form `user_id: str = query_alias("user_id", "x")`."""
    return Query(default, alias=to_camel(name), **kwargs)
