"""General English used to match questions to a schema.

Nothing here names a real table. The synonyms map everyday business words to words
that commonly appear in table and column names, whatever the database.
"""

import re
import unicodedata

STOPWORDS = frozenset(
    """a all also am an and any are as at average be been best between both but by can count
    did do does each every find first for from get give greater had has have highest how i id
    in is it its least less list lowest many me more most much my never no not number of on
    only or our out over per place placed show than that the their them there these they this
    those to top total under up us was we were what when where which who whose will with
    without worst would you your
    one two three four five six seven eight nine ten dozen hundred thousand""".split()
)

# These say the question is about time, not which table it is about.
TIME_WORDS = frozenset(
    """daily date day hour last latest month monthly newest oldest quarter quarterly recent
    recently since time today week weekly year yearly yesterday""".split()
)

SYNONYMS: dict[str, tuple[str, ...]] = {
    "amount": ("price", "quantity"),
    "bought": ("order",),
    "buy": ("order",),
    "buyer": ("customer",),
    "cheap": ("price",),
    "cheapest": ("price",),
    "client": ("customer",),
    "cost": ("price",),
    "earn": ("salary",),
    "earning": ("salary",),
    "expensive": ("price",),
    "headcount": ("employee",),
    "hired": ("hire",),
    "income": ("price", "quantity"),
    "inventory": ("stock",),
    "item": ("product",),
    "joined": ("hire", "signup"),
    "money": ("price", "quantity"),
    "paid": ("salary",),
    "pay": ("salary",),
    "purchase": ("order",),
    "purchased": ("order",),
    "registered": ("signup",),
    "rep": ("employee",),
    "revenue": ("price", "quantity"),
    "sale": ("order",),
    "sell": ("order",),
    "selling": ("order",),
    "sold": ("order",),
    "spend": ("price", "quantity"),
    "spending": ("price", "quantity"),
    "spent": ("price", "quantity"),
    "staff": ("employee",),
    "team": ("department",),
    "value": ("price", "quantity"),
    "wage": ("salary",),
    "worker": ("employee",),
}


def singular(word: str) -> str:
    """Undo common English plurals. Both sides are treated alike, so rare mistakes cancel out."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith(("sses", "xes", "ches", "shes")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def words(text: str) -> list[str]:
    """Split text or an identifier into lowercase singular words.

    Handles snake_case and camelCase: "OrderItems" and "order_items" both give
    ["order", "item"].
    """
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text).lower()
    # Keep letters, marks and numbers. Marks matter because scripts such as Devanagari
    # write vowels with them, and a plain \w pattern would split words at each one.
    kept = "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in spaced)
    return [singular(word) for word in kept.split()]
