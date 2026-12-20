"""Find a concrete new structured output that an old reader would reject."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from decimal import Decimal
import json
import math
from pathlib import Path
import sys
from typing import Any

TYPES = {"string", "boolean", "integer", "number", "object", "array", "null"}
META = {"title", "description", "$comment"}
MAX_NODES = 4000
MAX_DEPTH = 40


class Unsupported(ValueError):
    """A contract falls outside the closed, acyclic schema subset."""


def escape(name):
    return name.replace("~", "~0").replace("/", "~1")


def fits(value, kind):
    if kind == "null":
        return value is None
    if kind == "number":
        return type(value) in (int, float)
    if kind == "integer":
        return type(value) is int or type(value) is float and value.is_integer()
    return type(value) is {"boolean": bool, "string": str, "array": list, "object": dict}[kind]


def equal(left, right):
    # Python's True == 1 is not the JSON equality relation.
    return (type(left) is bool) == (type(right) is bool) and left == right


@dataclass(frozen=True)
class Shape:
    kind: str
    nullable: bool = False
    choices: tuple | None = None
    fields: tuple[tuple[str, Shape], ...] = ()
    items: Shape | None = None

    def accepts(self, value):
        if self.choices is not None:
            return any(equal(value, item) for item in self.choices)
        if value is None and self.nullable:
            return True
        if not fits(value, self.kind):
            return False
        if self.kind == "array":
            return all(self.items.accepts(item) for item in value)
        if self.kind == "object":
            return len(value) == len(self.fields) and all(
                k in value and child.accepts(value[k]) for k, child in self.fields
            )
        return True


def compile_schema(schema: dict) -> Shape:
    """Expand local definitions with depth and total work limits. No external reads."""
    if not isinstance(schema, dict) or not isinstance(schema.get("$defs", {}), dict):
        raise Unsupported("expected a schema object")
    definitions = {"#/$defs/" + escape(k): v for k, v in schema.get("$defs", {}).items()}
    remaining = MAX_NODES

    def visit(node, depth=0, refs=()):
        nonlocal remaining
        remaining -= 1
        if remaining < 0 or depth > MAX_DEPTH:
            raise Unsupported("expanded schema limit exceeded")
        if not isinstance(node, dict):
            raise Unsupported("expected a typed schema node")
        keys = node.keys() - META
        if depth == 0:
            keys.discard("$defs")
        if keys == {"$ref"}:
            ref = node["$ref"]
            if not isinstance(ref, str) or ref not in definitions or ref in refs or "%" in ref:
                raise Unsupported("expected acyclic local definition reference")
            return visit(definitions[ref], depth + 1, refs + (ref,))
        if keys == {"anyOf"}:
            arms = node["anyOf"]
            if isinstance(arms, list) and len(arms) == 2:
                for i in (0, 1):
                    if arms[i] == {"type": "null"}:
                        item = visit(arms[1 - i], depth + 1, refs)
                        choices = None if item.choices is None else item.choices + (None,)
                        return Shape(item.kind, True, choices, item.fields, item.items)
            raise Unsupported("only a nullable anyOf is supported")
        kind = node.get("type")
        nullable = isinstance(kind, list)
        if nullable:
            if len(kind) != 2 or kind.count("null") != 1:
                raise Unsupported("expected one type plus null")
            kind = next(t for t in kind if t != "null")
        if not isinstance(kind, str) or kind not in TYPES:
            raise Unsupported("missing or unknown type")
        if kind == "object":
            if keys != {"type", "required", "properties", "additionalProperties"}:
                raise Unsupported("object needs properties, required and additionalProperties only")
            props, req = node["properties"], node["required"]
            if not isinstance(props, dict) or not isinstance(req, list) or not all(
                isinstance(k, str) for k in req
            ) or len(req) != len(props) or set(req) != props.keys() or node["additionalProperties"] is not False:
                raise Unsupported("expected closed object with every property required")
            fields = tuple((k, visit(v, depth + 1, refs)) for k, v in props.items())
            return Shape(kind, nullable, fields=fields)
        if kind == "array":
            if keys != {"type", "items"}:
                raise Unsupported("expected homogeneous array with items")
            return Shape(kind, nullable, items=visit(node["items"], depth + 1, refs))
        if keys == {"type"}:
            return Shape(kind, nullable)
        if keys not in ({"type", "enum"}, {"type", "const"}):
            raise Unsupported("unsupported scalar constraint")
        values = node["enum"] if "enum" in node else [node["const"]]
        if not isinstance(values, list) or not values or len(values) > 1000:
            raise Unsupported("expected 1 to 1000 scalar choices")
        if not all((nullable and x is None) or fits(x, kind) for x in values):
            raise Unsupported("choice outside declared type")
        return Shape(kind, nullable, tuple(values))

    root = visit(schema)
    if root.kind != "object" or root.nullable:
        raise Unsupported("expected non-null object at root")
    return root


@dataclass(frozen=True)
class Change:
    code: str
    path: str
    witness: Any


def sample(shape):
    if shape.choices is not None:
        return shape.choices[0]
    if shape.kind == "object":
        return {k: sample(child) for k, child in shape.fields}
    if shape.kind == "array":
        return []
    return {"integer": 0, "number": 0.5, "boolean": False, "null": None, "string": ""}[shape.kind]


def candidates(new, old):
    if new.choices is not None:
        yield from new.choices
        return
    if new.nullable:
        yield None
    yield sample(new)
    if new.kind == "boolean":
        yield True
    # One more distinct value than the old finite set suffices.
    if old.choices and new.kind in ("string", "integer", "number"):
        for i in range(len(old.choices) + 1):
            yield str(i) if new.kind == "string" else i


def _difference(old: Shape, new: Shape, path: str):
    if old.kind == new.kind and new.kind in ("object", "array"):
        if new.nullable and not old.nullable:
            return Change("new-null", path, None)
        if new.kind == "array":
            child = _difference(old.items, new.items, path + "/0")
            if child:
                return Change(child.code, child.path, [child.witness])
            return None
        before, after = dict(old.fields), dict(new.fields)
        for name in before:
            if name not in after:
                return Change("removed-key", path + "/" + escape(name), sample(new))
        for name, field in after.items():
            loc = path + "/" + escape(name)
            if name not in before:
                return Change("added-key", loc, sample(new))
            child = _difference(before[name], field, loc)
            if child:
                obj = sample(new)
                obj[name] = child.witness
                return Change(child.code, child.path, obj)
        return None
    for value in candidates(new, old):
        if not old.accepts(value):
            code = "new-null" if value is None else "outside-enum" if old.choices else "type"
            return Change(code, path, value)
    return None


def compare(reader: dict, writer: dict) -> Change | None:
    """Return the first incompatibility in writer -> reader direction."""
    old, new = compile_schema(reader), compile_schema(writer)
    result = _difference(old, new, "")
    if result and (not new.accepts(result.witness) or old.accepts(result.witness)):
        raise RuntimeError("witness verification failed")
    return result


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise Unsupported("duplicate key")
    return obj


def number(raw):
    value = float(raw)
    if not math.isfinite(value) or Decimal(raw) != Decimal(str(value)) or (
        value.is_integer() and Decimal(raw) != int(value)
    ):
        raise Unsupported("nonfinite or lossy numeric literal")
    return value


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique,
                      parse_float=number, parse_constant=number)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("reader", help="schema enforced by the consuming application")
    parser.add_argument("writer", help="schema used for model output")
    parser.add_argument("--json", action="store_true")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--show-witness", action="store_true", help="include synthetic values and schema literals")
    output.add_argument("--redact", action="store_true", help="omit property paths and values")
    args = parser.parse_args(argv)
    try:
        result = compare(read(args.reader), read(args.writer))
    except Unsupported as exc:
        print(f"Unsupported: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError, RecursionError):
        print("Cannot load input schemas as UTF-8 JSON", file=sys.stderr)
        return 2
    report = {"compatible": result is None}
    if result:
        report["code"] = result.code
        if not args.redact:
            report["path"] = result.path
        if args.show_witness:
            report["witness"] = result.witness
    if args.json:
        print(json.dumps(report))
    elif result:
        print(result.code if args.redact else f"{result.code} at {json.dumps(result.path)}")
        if args.show_witness:
            print(json.dumps(result.witness))
    else:
        print("Compatible within supported subset")
    return int(result is not None)


if __name__ == "__main__":
    sys.exit(main())
