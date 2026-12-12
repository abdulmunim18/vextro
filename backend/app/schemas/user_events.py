"""Shopping actions a signed-in consumer's browser reports."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class UserEventRequest(BaseModel):
    """A view, comparison, store click (with a product) or a search (with text)."""

    model_config = ConfigDict(extra="forbid")

    event_type: Literal["product_view", "search", "compare", "outbound_click"]
    product_id: int | None = Field(default=None, ge=1)
    search_query: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def target_matches_type(self) -> "UserEventRequest":
        query = " ".join((self.search_query or "").split()).lower() or None
        if self.event_type == "search":
            if query is None or self.product_id is not None:
                raise ValueError("A search event needs search_query and no product_id.")
        elif self.product_id is None or query is not None:
            raise ValueError(f"A {self.event_type} event needs product_id and no search_query.")
        self.search_query = query
        return self


class UserEventResponse(BaseModel):
    recorded: bool


class ErasedEventsResponse(BaseModel):
    deleted: int = Field(ge=0)
