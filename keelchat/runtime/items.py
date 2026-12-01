"""Typed items: what a reply shows besides its text. Two kinds, `Table` and `Listing`; a chart is a hint on a table that
code picks from the column types. A channel renders an item its own way or shows `item.text()`. The model never
writes or rewrites an item, so a figure shown is a figure the tool returned."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

Scalar = float | int | str | bool | None
ColumnType = Literal["number", "text", "date", "bool"]
#: rows a text channel shows of a table
TEXT_ROWS = 5
#: distinct categories a bar chart may have, and series a line chart may have
BAR_MAX = 20
SERIES_MAX = 6


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Column(_Model):
    name: str
    type: ColumnType


class ChartHint(_Model):
    mark: Literal["bar", "line", "point"]
    x: str
    y: str
    series: str | None = None


class Table(_Model):
    kind: Literal["table"] = "table"
    title: str
    columns: list[Column]
    rows: list[list[Scalar]]
    #: of the full result; `rows` may hold fewer
    row_count: int
    chart: ChartHint | None = None

    @model_validator(mode="after")
    def _chart_names_columns(self) -> Table:
        names = {c.name for c in self.columns}
        for axis in ("x", "y", "series"):
            value = getattr(self.chart, axis, None)
            if value is not None and value not in names:
                raise ValueError(f"chart.{axis}: {value!r} is not a column of {self.title!r}")
        return self

    def text(self, note: str = "") -> str:
        lines = [f"{self.title} ({self.row_count} rows)", ", ".join(c.name for c in self.columns)]
        lines += [", ".join(_scalar(v) for v in row) for row in self.rows[:TEXT_ROWS]]
        if self.row_count > TEXT_ROWS:
            lines.append(f"… and {self.row_count - TEXT_ROWS} more")
        return "\n".join(lines)


class Entry(_Model):
    label: str
    detail: str = ""
    #: how the user picks it (a survey option's letter); None → its number in the list
    key: str | None = None
    url: str | None = None
    #: sent back as `InboundMessage.action` when picked on a channel with buttons
    action: str | None = None


class Listing(_Model):
    kind: Literal["list"] = "list"
    title: str = ""
    entries: list[Entry]
    #: "one" or "many" render as buttons or a pick list; "none" is shown only
    select: Literal["none", "one", "many"] = "none"

    @classmethod
    def from_rows(cls, rows: list[dict[str, Any]], *, select: Literal["none", "one", "many"] = "none", title: str = "") -> Listing:
        """Entries from a tool's plain rows (jobs, products): the label from `title`, `name` or `label`, the detail from
        `location` and `pay`."""
        entries = [
            Entry(label=str(r.get("title") or r.get("name") or r.get("label") or ""), detail=" — ".join(str(r[k]) for k in ("location", "pay") if r.get(k)))
            for r in rows
        ]
        return cls(title=title, entries=entries, select=select)

    def text(self, note: str = "") -> str:
        """Numbered lines, or `(key) label` for keyed entries. `note` ("as posted") marks each numbered line."""
        lines = [f"{self.title}:"] if self.title else []
        for i, e in enumerate(self.entries, 1):
            tag = f"({e.key})" if e.key else f"{i}."
            body = e.label + (f" — {e.detail}" if e.detail else "")
            lines.append(f"{tag} {body}" + (f" ({note})" if note and not e.key else ""))
        return "\n".join(lines)


Item = Annotated[Table | Listing, Field(discriminator="kind")]
ITEMS: TypeAdapter[list[Item]] = TypeAdapter(list[Item])


class Thought(_Model):
    """A reply's plan, shown in the console's inspector."""

    need: str
    unknown: str
    plan: list[str]
    #: the rules that matched this turn, and those the model left out of its plan (code added them)
    rules: list[str]
    added_rules: list[str]


def chart_hint(columns: list[Column], rows: list[list[Scalar]]) -> ChartHint | None:
    """The chart a result's shape allows, if any: a date and a number draw a line (one text column of few values
    splits it into series), a text column of few values and a number draw bars, two numbers draw points."""
    by_type: dict[str, list[int]] = {}
    for i, c in enumerate(columns):
        by_type.setdefault(c.type, []).append(i)
    nums, texts, dates = by_type.get("number", []), by_type.get("text", []), by_type.get("date", [])
    if len(columns) == 2 and len(dates) == 1 and len(nums) == 1:
        return ChartHint(mark="line", x=columns[dates[0]].name, y=columns[nums[0]].name)
    if len(columns) == 3 and len(dates) == 1 and len(texts) == 1 and len(nums) == 1 and _distinct(rows, texts[0]) <= SERIES_MAX:
        return ChartHint(mark="line", x=columns[dates[0]].name, y=columns[nums[0]].name, series=columns[texts[0]].name)
    if len(columns) == 2 and len(texts) == 1 and len(nums) == 1 and 0 < _distinct(rows, texts[0]) <= BAR_MAX:
        return ChartHint(mark="bar", x=columns[texts[0]].name, y=columns[nums[0]].name)
    if len(columns) == 2 and len(nums) == 2:
        return ChartHint(mark="point", x=columns[0].name, y=columns[1].name)
    return None


def _distinct(rows: list[list[Scalar]], col: int) -> int:
    return len({row[col] for row in rows if len(row) > col})


def _scalar(v: Scalar) -> str:
    return "" if v is None else str(v)
