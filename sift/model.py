"""Language-neutral source positions and graph records."""

from dataclasses import dataclass


@dataclass(frozen=True, order=True)
class Span:
    file: str
    line: int
    column: int
    end_line: int
    end_column: int


@dataclass(frozen=True)
class Symbol:
    id: str
    name: str
    qualified: str
    kind: str
    span: Span
    parent: str | None


@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    kind: str
    site: Span
    reason: str
