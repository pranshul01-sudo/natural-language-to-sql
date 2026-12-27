"""The contract every LLM provider follows. Nothing here depends on a vendor's SDK."""

from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel, Field, model_validator

from app.database.models import TableInfo


@dataclass(frozen=True)
class SqlPrompt:
    """Real providers send system and user. The mock works from question and tables."""

    system: str
    user: str
    question: str
    tables: list[TableInfo]


# What the model must return. The SQL is untrusted: nothing may run it unvalidated.
# This is a comment because a docstring would be sent to the model with the schema.
class SqlDraft(BaseModel):
    outcome: Literal["sql", "clarification", "unsupported"]
    sql: str | None = Field(description="The PostgreSQL query. Null unless outcome is 'sql'.")
    message: str | None = Field(
        description=(
            "For 'sql', an assumption the person should know about, or null. "
            "For 'clarification', the question to ask. For 'unsupported', the reason."
        )
    )

    @model_validator(mode="after")
    def check_outcome_is_complete(self) -> "SqlDraft":
        self.sql = (self.sql or "").strip() or None
        self.message = (self.message or "").strip() or None
        if self.outcome == "sql" and self.sql is None:
            raise ValueError("outcome is 'sql' but there is no query")
        if self.outcome != "sql":
            if self.message is None:
                raise ValueError(f"outcome is '{self.outcome}' but there is no message")
            self.sql = None
        return self


@dataclass(frozen=True)
class LLMReply:
    draft: SqlDraft
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None


class LLMProvider(Protocol):
    name: str

    def generate_sql(self, prompt: SqlPrompt) -> LLMReply:
        """Return a draft, or raise one of the LLM errors in app.errors."""
        ...
