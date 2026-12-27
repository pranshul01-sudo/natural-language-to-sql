"""An offline provider for development and tests. It is free, instant and not intelligent."""

from sqlalchemy.dialects import postgresql

from app.llm.provider import LLMReply, SqlDraft, SqlPrompt

_quote = postgresql.dialect().identifier_preparer.quote


class MockProvider:
    """Previews the best-matching table. It does not understand the question."""

    name = "mock"

    def generate_sql(self, prompt: SqlPrompt) -> LLMReply:
        table = prompt.tables[0]
        columns = ", ".join(_quote(column.name) for column in table.columns[:5])
        return LLMReply(
            draft=SqlDraft(
                outcome="sql",
                sql=f"SELECT {columns}\nFROM {_quote(table.schema_name)}.{_quote(table.name)}\nLIMIT 10;",
                message=(
                    "Mock provider: this only previews the closest table and does not answer "
                    "the question. Set LLM_PROVIDER=anthropic for real answers."
                ),
            ),
            model="mock",
        )
