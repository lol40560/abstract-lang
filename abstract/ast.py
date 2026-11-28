from dataclasses import dataclass

from .diagnostics import Span


@dataclass(frozen=True, slots=True)
class Node:
    kind: str
    span: Span
    fields: tuple["Node | tuple | str | float | int | bool | None", ...] = ()

    def tree(self, locations=False):
        def convert(value):
            if isinstance(value, Node):
                return value.tree(locations)
            if isinstance(value, tuple):
                return [convert(item) for item in value]
            return value
        result = {"kind": self.kind, "fields": convert(self.fields)}
        if locations:
            from dataclasses import asdict
            result["span"] = asdict(self.span)
        return result
