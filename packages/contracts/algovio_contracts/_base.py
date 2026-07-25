"""Base model used by every contract type."""

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class ContractModel(BaseModel):
    """Serialises to camelCase JSON, accepts either casing on input.

    Python code stays snake_case; the wire format is camelCase because it is
    consumed by TypeScript. Use ``model_dump(by_alias=True)`` when writing to
    the wire.
    """

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
        frozen=True,
    )
