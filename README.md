# Tool Contract Diff

Review changes to the tools an agent sees before updating its configuration. Tool Contract Diff pairs tools by name, lists additions and removals, and points to the exact changed fields in descriptions and schemas.

## Try it

Run the bundled example from a checkout with Python 3.11 or later.

```sh
python src/tool_contract_diff.py examples/baseline.json examples/candidate.json
```

The report lists the added and removed tools and points to the changed minimum and required argument in `search_notes`. Install the `tool-contract-diff` command with `python -m pip install .`. Add `--format json` for scriptable results.

## Save catalogs

Use a JSON array of tools, a complete `tools/list` result, or the successful JSON-RPC response that wraps it. Combine the tool arrays from all pages if your client returns a `nextCursor`. [MCP SDK tool listing and pagination](https://ts.sdk.modelcontextprotocol.io/v2/clients/calling)

Each tool needs a unique `name` and an `inputSchema` object. The comparison also includes `description` and `outputSchema` when present. Other tool and response fields are outside the comparison. Tool order and object key order are ignored. Array order within a schema is part of the comparison.

Changed fields are reported as JSON Pointers relative to the tool object. The report shows a structural diff for review. [JSON Pointer syntax](https://www.rfc-editor.org/rfc/rfc6901.html)

## Check for drift

```sh
tool-contract-diff baseline.json candidate.json --check --format json
```

In check mode, exit code `1` means the compared fields changed. In report mode, exit code `0` means comparison completed. Exit code `2` means the catalogs or options are invalid.

## Develop

```sh
python -m unittest discover -s tests -v
```
