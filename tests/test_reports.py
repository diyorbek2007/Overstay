"""Phase 03: reports, hostile text, output files and the evaluation command."""

import contextlib
import io
import json
import re
import runpy
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

from overstay import report
from overstay.cli import main
from overstay.engine import assess
from overstay.evaluate import evaluate
from overstay.loader import load_case_file, parse_case
from overstay.visibility import build_view

from . import support as s

HOSTILE = ("<script>alert(1)</script> [click](javascript:alert(1)) `tick` | pipe\n# heading "
           "\x1b[31mred \u202eflip http://example.test/x <img src=x onerror=alert(1)>")


def hostile_case() -> dict:
    data = s.case([s.removal()], title=HOSTILE[:200])
    data["aliases"] = {s.HD04: "<b>" + HOSTILE[:100], s.TECH: "field|tech`</code>"}
    data["ticket_export"]["source"] = HOSTILE
    data["ticket_export"]["tickets"][0]["reason"] = HOSTILE
    data["group_events"][0]["source"] = "</td></details><script>x()</script>"
    return data


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.attributes, self.outside_details = [], [], []
        self.depth = 0

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.attributes += [name for name, _ in attrs]
        self.depth += tag == "details"

    def handle_endtag(self, tag):
        self.depth -= tag == "details"

    def handle_data(self, data):
        if not self.depth:
            self.outside_details.append(data)


def parse_html(text: str) -> Tags:
    parser = Tags()
    parser.feed(text)
    return parser


class HostileTextTests(unittest.TestCase):
    def setUp(self):
        case = parse_case(hostile_case())
        self.decision, self.view = assess(case), build_view(case)

    def outputs(self) -> dict[str, str]:
        """Every output a person can open, with and without the recommendation."""
        found = {name: report.render(self.view, name) for name in report.FORMATS}
        for name in report.GRAPH_FORMATS:
            found[f"relationships {name}"] = report.render_relationships(self.view, name)
        return found

    def test_html_stays_inert(self):
        page = parse_html(self.outputs()["html"])
        self.assertFalse({"script", "img", "a", "b", "iframe"} & set(page.tags))
        self.assertFalse([a for a in page.attributes if a.startswith("on") or a in ("href", "src")])
        self.assertEqual(page.tags.count("details"), 1)
        self.assertIn("default-src 'none'", self.outputs()["html"])

    def test_no_control_or_bidi_characters_in_any_output(self):
        for name, text in self.outputs().items():
            with self.subTest(name):
                self.assertNotIn("\x1b", text)
                self.assertNotIn("\u202e", text)

    def test_json_keeps_the_original_text(self):
        data = json.loads(report.to_json(self.decision))
        ticket = next(r for r in data["records"] if r["kind"] == "ticket")
        self.assertEqual(ticket["reason_text"], HOSTILE)

    def test_markdown_has_no_live_markup_outside_code_spans(self):
        for name in ("markdown", "relationships markdown"):
            text = self.outputs()[name]
            without_code = re.sub(r"(`+)(?:(?!\1).)+?\1", "", text)
            self.assertNotRegex(without_code, r"(?<!\\)<")
            self.assertNotRegex(without_code, r"(?<!\\)\]\(")
            for line in text.splitlines():
                if line.startswith("#"):
                    self.assertNotIn("<script", line.replace("\\<", ""))


class ReportContentTests(unittest.TestCase):
    def test_every_format_cites_the_same_references(self):
        for number in range(1, 21):
            case = load_case_file(s.CATALOG / f"CASE-{number:02d}.json")
            decision = assess(case)
            data = json.loads(report.to_json(decision))
            refs = ", ".join(data["supporting_refs"])
            with self.subTest(number):
                self.assertIn(f"Supporting records: {refs}", report.to_text(decision))
                self.assertIn(f"Supporting records: {refs}", report.to_markdown(decision))
                self.assertIn(f"Supporting records: {refs}.", report.to_html(decision))
                for output in (report.to_markdown(decision), report.to_html(decision)):
                    self.assertIn(decision.recommendation, output)
                    self.assertIn(decision.policy_version, output)

    def test_output_is_reproducible(self):
        case = load_case_file(s.CATALOG / "CASE-20.json")
        for name in report.FORMATS:
            self.assertEqual(report.render(build_view(case), name),
                             report.render(build_view(case), name))

    def test_html_hides_the_recommendation_until_opened(self):
        for number in range(1, 21):
            case = load_case_file(s.CATALOG / f"CASE-{number:02d}.json")
            decision = assess(case)
            visible = "".join(parse_html(report.render(build_view(case), "html")).outside_details)
            with self.subTest(number):
                self.assertNotRegex(visible, r"\b(CLOSE|WATCH|VERIFY|ESCALATE)\b")
                self.assertNotIn(decision.reason_code, visible)
                self.assertNotIn(decision.next_human_action, visible)


class ExampleTests(unittest.TestCase):
    def test_committed_examples_match_the_code(self):
        script = s.ROOT / "scripts" / "make_examples.py"
        namespace = runpy.run_path(str(script), run_name="make_examples")
        for name, content in namespace["build"]().items():
            with self.subTest(name):
                self.assertEqual((s.ROOT / "examples" / name).read_text(encoding="utf-8"), content)


class CommandTests(unittest.TestCase):
    def run_cli(self, *arguments):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(list(arguments))
        return code, out.getvalue(), err.getvalue()

    def test_output_never_replaces_a_file_silently(self):
        case = str(s.CATALOG / "CASE-01.json")
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder, "report.md")
            target.write_text("keep me")
            code, _, err = self.run_cli("review", case, "--format", "markdown",
                                        "--output", str(target))
            self.assertEqual((code, target.read_text()), (2, "keep me"))
            self.assertIn("already exists", err)
            code, _, _ = self.run_cli("review", case, "--output", str(target), "--force")
            self.assertEqual(code, 0)
            self.assertIn("CLOSE", target.read_text())
            link = Path(folder, "link")
            link.symlink_to(target)
            self.assertEqual(self.run_cli("review", case, "--output", str(link), "--force")[0], 2)
            self.assertEqual(self.run_cli("review", case, "--output", folder)[0], 2)

    def test_output_cannot_overwrite_the_input(self):
        with tempfile.TemporaryDirectory() as folder:
            case = Path(folder, "case.json")
            case.write_text(json.dumps(s.base()))
            code, _, err = self.run_cli("review", str(case), "--output", str(case), "--force")
            self.assertEqual(code, 2)
            self.assertIn("input file", err)

    def test_bad_cutoff_is_an_input_error(self):
        code, _, err = self.run_cli("review", str(s.CATALOG / "CASE-01.json"), "--as-of", "09:45")
        self.assertEqual(code, 2)
        self.assertIn("--as-of", err)

    def test_evaluate_reports_denominators_and_the_baseline(self):
        result = evaluate(s.CATALOG, s.EXPECTED / "catalog.json")
        self.assertEqual(result["evaluated"], 20)
        self.assertEqual(result["engine"]["full_matches"], 20)
        self.assertEqual(result["engine"]["incorrect_closures"], [])
        self.assertEqual(result["escalate_every_grant"]["action_agreement"], 7)
        self.assertEqual(len(result["escalate_every_grant"]["extra_escalations"]), 13)

    def test_evaluate_exit_code_shows_mismatches_and_exclusions(self):
        with tempfile.TemporaryDirectory() as folder:
            manifest = json.loads((s.EXPECTED / "catalog.json").read_text())
            manifest["cases"][0]["action"] = "ESCALATE"
            manifest["cases"].append(dict(manifest["cases"][1], case_id="CASE-99"))
            path = Path(folder, "expected.json")
            path.write_text(json.dumps(manifest))
            code, out, _ = self.run_cli("evaluate", str(s.CATALOG), "--expected", str(path))
            self.assertEqual(code, 1)
            self.assertIn("<-- mismatch", out)
            self.assertIn("Evaluated 20 of 21", out)
            self.assertIn("missed escalations:  1 (CASE-01)", out)


if __name__ == "__main__":
    unittest.main()
