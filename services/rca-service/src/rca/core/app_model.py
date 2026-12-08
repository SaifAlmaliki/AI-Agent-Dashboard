from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class AppModel(BaseModel):
    """Base of every app request/response model: camelCase on the wire, snake_case in Python.

    FastAPI serialises by alias, so a field `created_at` is `createdAt` in JSON.
    """

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)
