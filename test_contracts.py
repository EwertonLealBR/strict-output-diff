import itertools
import json
from pathlib import Path
import subprocess
import sys
import unittest

from strict_output_diff import Unsupported, compare, compile_schema, number, unique


def obj(**fields):
    return {"type": "object", "properties": fields, "required": list(fields),
            "additionalProperties": False}


def array(item):
    return {"type": "array", "items": item}


string = {"type": "string"}
integer = {"type": "integer"}


class Comparison(unittest.TestCase):
    def test_shared_log_mode_hides_names_and_never_enables_witness_by_prefix(self):
        def run(*flags):
            return subprocess.run([sys.executable, "strict_output_diff.py",
                                   "examples/reader.json", "examples/writer.json", *flags],
                                  cwd=Path(__file__).parent, capture_output=True, text=True)
        for flags in (("--show",), ("--redact", "--show-witness")):
            result = run(*flags)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
        result = run("--json", "--redact")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout), {"compatible": False, "code": "outside-enum"})
        self.assertEqual(run("--redact").stdout.strip(), "outside-enum")

    def test_reader_direction(self):
        old = obj(value={"type": "string", "enum": ["a", "b"]})
        new = obj(value={"type": "string", "enum": ["a"]})
        self.assertIsNone(compare(old, new))
        self.assertEqual(compare(new, old).witness, {"value": "b"})

    def test_nullable(self):
        old = obj(a=string)
        for schema in ({"type": ["string", "null"]}, {"anyOf": [{"type": "null"}, string]}):
            new = obj(a=schema)
            self.assertEqual(compare(old, new).witness, {"a": None})
            self.assertIsNone(compare(new, old))
        restricted = obj(a={"type": ["null", "string"], "enum": ["x"]})
        self.assertIsNone(compare(old, restricted))
        nullable = obj(a={"anyOf": [restricted["properties"]["a"], {"type": "null"}]})
        self.assertEqual(compare(old, nullable).witness, {"a": None})

    def test_object_and_array_null(self):
        for field in (obj(), array(string)):
            new = {**field, "type": [field["type"], "null"]}
            self.assertEqual(compare(obj(x=field), obj(x=new)).witness, {"x": None})

    def test_closed_keys(self):
        a = obj(one=integer)
        b = obj(one=integer, two=string)
        self.assertEqual(compare(a, b).code, "added-key")
        self.assertEqual(compare(b, a).code, "removed-key")
        self.assertIsNone(compare(b, obj(two=string, one=integer)))

    def test_escape_and_references(self):
        old = obj(a=array(obj(**{"a/b~": integer})))
        new = obj(a=array({"$ref": "#/$defs/A~1B"}))
        new["$defs"] = {"A/B": obj(**{"a/b~": string})}
        result = compare(old, new)
        self.assertEqual(result.path, "/a/0/a~1b~0")
        self.assertEqual(result.witness, {"a": [{"a/b~": ""}]})

    def test_integer_and_number(self):
        self.assertIsNone(compare(obj(x={"type": "number"}), obj(x=integer)))
        self.assertEqual(compare(obj(x=integer), obj(x={"type": "number"})).witness, {"x": 0.5})
        self.assertIsNone(compare(obj(x=integer), obj(x={"type": "number", "const": 2.0})))

    def test_boolean_is_not_number(self):
        before = obj(x={"type": "integer", "const": 1})
        after = obj(x={"type": "boolean", "const": True})
        self.assertIsNotNone(compare(before, after))

    def test_unrestricted_string_escapes_finite_set(self):
        before = obj(x={"type": "string", "enum": [""] + list(map(str, range(99)))})
        self.assertEqual(compare(before, obj(x=string)).witness["x"], "99")

    def test_finite_oracle(self):
        values = [None, False, True, 0, 1, 2, 0.5, "", "s", "t", [], {}, [0], [1], ["s"]]
        universe = [dict(x=v) for v in values]
        schemas = [obj(x=t) for t in [
            string, integer, {"type": "null"}, {"type": "boolean"}, {"type": "number"},
            {"type": "boolean", "enum": [False, True]}, {"type": "string", "const": "s"},
            {"type": ["string", "null"]}, {"type": "integer", "enum": [0, 1]},
            obj(), array(integer), array(string)
        ]]
        for reader, writer in itertools.product(schemas, repeat=2):
            old, new = map(compile_schema, (reader, writer))
            mismatch = any(new.accepts(v) and not old.accepts(v) for v in universe)
            self.assertEqual(mismatch, bool(compare(reader, writer)), (reader, writer))

    def test_refuse_ambiguity(self):
        for contract in [
            [], string, {"type": "object"}, dict(obj(), additionalProperties=True),
            dict(obj(x=string), required=[]), obj(x={"type": "array"}),
            obj(x={"type": "string", "pattern": "abc"}), obj(x={"type": "string", "enum": [1]}),
            obj(x={"$ref": "https://example.org"}), obj(x={"type": "string", "minLength": 2}),
            obj(x={"oneOf": [integer, string]}), obj(x={"type": [{}, "null"]}),
            obj(x={"anyOf": [integer, string]}), obj(x={"type": "string", "enum": []}),
        ]:
            with self.assertRaises(Unsupported):
                compare(contract, obj())
        with self.assertRaises(Unsupported):
            unique([("a", 1), ("a", 2)])
        with self.assertRaises(Unsupported):
            number("1e3000")
        with self.assertRaises(Unsupported):
            number("9007199254740993.0")

    def test_recursion_and_expansion_cap(self):
        ref = lambda i: {"$ref": f"#/$defs/{i}"}
        schema = dict(obj(x=ref(0)), **{"$defs": {"0": ref(0)}})
        with self.assertRaises(Unsupported):
            compile_schema(schema)
        defs = {str(i): obj(a=ref(i + 1), b=ref(i + 1)) for i in range(13)}
        defs["13"] = integer
        schema["$defs"] = defs
        with self.assertRaises(Unsupported):
            compile_schema(schema)

    def test_cli(self):
        def run(name, *args):
            return subprocess.run([sys.executable, "strict_output_diff.py", "examples/reader.json",
                                   name, "--json", *args], cwd=Path(__file__).parent,
                                  capture_output=True, text=True)

        p = run("examples/writer.json")
        self.assertEqual(p.returncode, 1)
        self.assertNotIn("queued", p.stdout)
        self.assertEqual(json.loads(p.stdout)["path"], "/orders/0/status")
        p = run("examples/writer.json", "--show-witness")
        self.assertEqual(json.loads(p.stdout)["witness"], {"orders": [{"status": "queued"}]})
        self.assertEqual(run("examples/narrow.json").returncode, 0)
        self.assertEqual(run("missing").returncode, 2)


if __name__ == "__main__":
    unittest.main()
