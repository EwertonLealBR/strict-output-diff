# strict-output-diff

[Português do Brasil](README.pt-BR.md) · Python 3.10+ · Standard library

**Can a model using the new schema return something the deployed reader rejects?** Compare two closed JSON output contracts and generate a small counterexample before changing a prompt, SDK or schema. No API calls.

## A change that looks harmless

A model may now return `queued` in addition to `sent` and `failed`. A worker still accepts only the original two states. Both schemas look reasonable on their own.

```sh
python strict_output_diff.py examples/reader.json examples/writer.json --show-witness
```

```text
outside-enum at "/orders/0/status"
{"orders": [{"status": "queued"}]}
```

Exit 1. The object is synthesized from the contracts. The checker verifies that the writer accepts it and the reader rejects it. Update readers before deploying the wider writer. In the opposite direction a writer limited to `sent` is safe for this reader:

```sh
python strict_output_diff.py examples/reader.json examples/narrow.json --json
# {"compatible": true}
```

Always put the **reader first**. Compare both ways for bidirectional rollouts. Add `--json` for automation. Exit 0 means compatible under the subset below, 1 means a verified counterexample, 2 means unsupported schema or input error. The default displays field paths only. `--show-witness` can also reveal literals from your schema. Keep private schemas out of public logs.

## Shared build logs

```sh
python strict_output_diff.py examples/reader.json examples/writer.json --json --redact
# {"compatible": false, "code": "outside-enum"}
```

The command exits 1. Use `--redact` to omit property names and example values from the comparison report. Requesting both `--redact` and `--show-witness` is an error. Spell out long flags in full. Redaction does not hide command lines logged by your shell.

## Using the library

```python
import json
from pathlib import Path
from strict_output_diff import compare

reader, writer = [json.loads(Path(f"examples/{name}.json").read_text())
                  for name in ("reader", "writer")]
change = compare(reader, writer)
if change:
    assert change.path == "/orders/0/status"
    assert change.witness["orders"][0]["status"] == "queued"
```

Use from checkout or `python -m pip install .` to enable the `strict-output-diff` entry point. Run `python -m unittest` to verify the checkout.

## Supported contracts

Supply the raw schema, without a provider envelope. Both roots must be non-null objects. Every object requires every field and sets `additionalProperties` to false. New and removed keys can both break strict readers. Ordering is ignored. Paths are escaped JSON Pointers into the example, or the expected position of a missing key.

* Strings, booleans, integers, numbers, null, homogeneous arrays and closed nested objects.
* Typed scalar `enum` or `const`. Only nullability unions are supported, with `type: ["string", "null"]` or a two-arm `anyOf` containing exactly `{"type":"null"}` as one arm. An enum still restricts nullable types.
* Acyclic references to root `$defs` by name, using JSON Pointer escapes. No percent encoding, network access or file resolution. Unused definitions are ignored. Expansion stops above 4,000 visited nodes or depth 40. A scalar list may have up to 1,000 entries.
* Titles, descriptions and comments are ignored. Other validation keywords such as `pattern`, `minimum`, optional keys and general unions stop comparison. The CLI uses Python integers and floats, rejecting nonfinite or lossy decimal input during parsing. Use ordinary JSON numbers and unique keys in the Python API.

The algorithm descends through matching fields. An array needs only one offending element. Finite choices are checked individually. An unrestricted string or numeric writer can escape a finite reader by trying more distinct samples than there are choices. The result is the first incompatibility, not an exhaustive change log. Runtime and memory depend on expanded size and enum comparisons. Use trusted, bounded schema files.

For provider acceptance, see [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs) and [OpenAI CLI schema check](https://github.com/openai/openai-cli/blob/main/docs/schema.md). That is a separate check. This tool compares output sets for consumers that enforce closed contracts. A tolerant application may accept more. It cannot check business rules, model refusals, downstream coercion or whether outputs are true.

[Contribute a regression](CONTRIBUTING.md) · [MIT](LICENSE)
