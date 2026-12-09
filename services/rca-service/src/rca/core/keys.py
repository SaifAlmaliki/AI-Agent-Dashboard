"""The shape of a display key (an icon, a color, a template, an avatar).

The lists of valid keys live in the web app (lib/dashboard-options.ts, lib/agent-options.ts);
the API only keeps them to a safe shape."""

from typing import Annotated

from pydantic import Field

KEY_PATTERN = r"^[a-z0-9-]{1,40}$"
Key = Annotated[str, Field(pattern=KEY_PATTERN)]
