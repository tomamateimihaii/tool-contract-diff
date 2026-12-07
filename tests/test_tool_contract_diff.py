import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "src" / "tool_contract_diff.py"


def tool(name="sample", **fields):
    return {"name": name, "inputSchema": {"type": "object"}, **fields}


class ToolContractDiffTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name)
        self.baseline = path / "baseline tools.json"
        self.candidate = path / "candidate tools.json"

    def write(self, baseline, candidate, encoding="utf-8"):
        for path, catalog in ((self.baseline, baseline), (self.candidate, candidate)):
            path.write_text(
                catalog if isinstance(catalog, str) else json.dumps(catalog, ensure_ascii=False),
                encoding=encoding,
            )

    def cli(self, *args, baseline=None, candidate=None):
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(baseline or self.baseline),
             str(candidate or self.candidate), *args],
            capture_output=True,
            encoding="utf-8",
        )

    def report(self, code, *args, **files):
        result = self.cli("--format", "json", *args, **files)
        self.assertEqual(result.returncode, code, result.stderr)
        return json.loads(result.stdout)

    def test_examples_support_wrapped_and_unwrapped_results(self):
        report = self.report(
            1, "--check", baseline=ROOT / "examples" / "baseline.json",
            candidate=ROOT / "examples" / "candidate.json",
        )
        self.assertEqual(report, {
            "added": ["read_note"],
            "removed": ["list_topics"],
            "changed": [{
                "name": "search_notes",
                "paths": [
                    "/description", "/inputSchema/properties/limit/minimum", "/inputSchema/required/1",
                ],
            }],
        })

    def test_tool_order_object_order_and_metadata_are_ignored(self):
        before = {"jsonrpc": "2.0", "id": 5, "result": {"tools": [
            tool("a", inputSchema={"type": "object", "required": ["key"]}, _meta={"label": 1}),
            tool("b"),
        ]}}
        after = [tool("b"), tool("a", inputSchema={"required": ["key"], "type": "object"},
                                _meta={"label": 2})]
        self.write(before, after, encoding="utf-8-sig")
        self.assertEqual(self.report(0, "--check"), {"added": [], "removed": [], "changed": []})

    def test_schema_pointers_escape_keys_and_report_removed_fields(self):
        self.write([
            tool(inputSchema={"properties": {"a/b~": {"type": "string"}}},
                 outputSchema={"type": "object"}),
        ], [
            tool(inputSchema={"properties": {"a/b~": {"type": "integer"}}}),
        ])
        self.assertEqual(self.report(0)["changed"], [{
            "name": "sample", "paths": ["/inputSchema/properties/a~1b~0/type", "/outputSchema"],
        }])

    def test_numbers_are_exact_and_distinct_from_booleans(self):
        self.write(
            '[{"name":"a","inputSchema":{"n":9007199254740993.0,"flag":true,"one":1}}]',
            '[{"name":"a","inputSchema":{"n":9007199254740992.0,"flag":1,"one":1.00}}]',
        )
        self.assertEqual(self.report(1, "--check")["changed"], [{
            "name": "a", "paths": ["/inputSchema/flag", "/inputSchema/n"],
        }])

    def test_array_index_changes_are_visible(self):
        self.write([tool(inputSchema={"required": ["first", "second"]})], [
            tool(inputSchema={"required": ["second", "first", "third"]}),
        ])
        self.assertEqual(self.report(0)["changed"][0]["paths"], [
            "/inputSchema/required/0", "/inputSchema/required/1", "/inputSchema/required/2",
        ])

    def test_added_tools_change_check_exit_code(self):
        self.write([], [tool("new_tool")])
        self.assertEqual(self.report(0)["added"], ["new_tool"])
        self.assertEqual(self.report(1, "--check")["added"], ["new_tool"])

    def test_invalid_or_incomplete_catalogs_emit_no_partial_report(self):
        cases = [
            ({"tools": [tool()], "nextCursor": "next"}, "catalog has more pages"),
            ({"jsonrpc": "2.0", "id": 1, "error": {}}, "expected a successful JSON-RPC result"),
            ([tool("dup"), tool("dup")], "duplicate tool name"),
            ([{"name": "sample"}], "missing inputSchema"),
            ([tool("", description="test")], "must have a non-empty name"),
            ([tool(description=7)], "invalid description"),
            ([tool(outputSchema=[])], "invalid outputSchema"),
            ('[{"name":"a","name":"b","inputSchema":{}}]', "duplicate JSON key"),
            ('[{"name":"a","inputSchema":{"maximum":Infinity}}]', "not a JSON number"),
        ]
        for catalog, message in cases:
            with self.subTest(message=message):
                self.write(catalog, [])
                result = self.cli("--format", "json")
                self.assertEqual(result.returncode, 2)
                self.assertIn("baseline tools.json", result.stderr)
                self.assertIn(message, result.stderr)
                self.assertEqual(result.stdout, "")

    def test_markdown_preserves_name_and_escapes_control_characters(self):
        self.write([], [tool("café `demo`\nnext")])
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("- `` café `demo`\\nnext ``", result.stdout)
