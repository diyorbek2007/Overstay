"""Phase 04: the HTTP adapter. Skipped when the API packages are not installed."""

import contextlib
import importlib.util
import json
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from overstay import report, storage
from overstay.capacity import catalog as capacity
from overstay.capture.manifest import capture_text
from overstay.engine import assess
from overstay.experiment.compare import compare
from overstay.experiment.sample import sample
from overstay.experiment.text import comparison_markdown
from overstay.loader import MAX_BYTES, load_case_file, parse_case
from overstay.visibility import build_view

from . import support as s
from .test_stored_answers import GRANT, LEAVER, closed, keep, plain

HAS_API = all(importlib.util.find_spec(name) for name in ("fastapi", "uvicorn", "httpx2"))
HEADERS = {"Content-Type": "application/json", "X-Overstay-Client": "1"}


@unittest.skipUnless(HAS_API, "install requirements-dev.txt to run the API tests")
class ApiCase(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient

        from overstay.api.app import create_app

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.database = Path(folder.name, "api.db")
        self.client = TestClient(create_app(self.database), base_url="http://127.0.0.1:8000")
        self.addCleanup(self.client.close)

    def load(self, number, **params):
        text = (s.CATALOG / f"CASE-{number:02d}.json").read_text(encoding="utf-8")
        return self.client.post("/api/cases", content=text.encode(), headers=HEADERS,
                                params=params)

    def review(self, case_id="CASE-01", **changes):
        body = {"request_id": "req-00000001", "action": "CLOSE", "rationale": "Removed in time.",
                "cited_refs": ["R402"], "evidence_version": 1, "as_of": s.at("09:45:00")}
        return self.client.post(f"/api/cases/{case_id}/reviews", json={**body, **changes},
                                headers=HEADERS)


class ExperimentTests(ApiCase):
    #: every path that makes the service calculate
    CALCULATIONS = (
        "experiments/seed-11", "experiments/seed-11/comparison",
        "experiments/seed-11/comparison?format=markdown", "experiments/seed-11/items/GRANT-001",
        "capacity/seed-11", "capacity/seed-11?format=markdown", "capacity/exercise",
        "capacity/seed-11/items/GRANT-001",
    )

    def calculate(self, path):
        return self.client.post(f"/api/{path}", content=b"{}", headers=HEADERS)

    def nothing_calculated(self):
        """A context in which every calculation is an error."""
        def never(*_, **__):
            raise AssertionError("a calculation was started")
        names = ("experiment_catalog.open_experiment", "experiment_catalog.describe",
                 "experiment_catalog.comparison", "capacity_catalog.open_stream",
                 "capacity_catalog.simulation", "trace", "capacity_trace")
        patches = contextlib.ExitStack()
        for name in names:
            patches.enter_context(mock.patch(f"overstay.api.app.{name}", never))
        return patches

    def test_a_link_cannot_start_a_calculation(self):
        with self.nothing_calculated():
            for path in self.CALCULATIONS:
                for site in ({}, {"Sec-Fetch-Site": "none"}, {"Sec-Fetch-Site": "same-origin"}):
                    got = self.client.get(f"/api/{path}", headers=site)
                    self.assertEqual(got.status_code, 405, path)
                    self.assertEqual(got.json()["error"]["code"], "method_not_allowed")
                    self.assertIn("POST", got.json()["error"]["message"])
                self.assertEqual(self.client.head(f"/api/{path}").status_code, 405, path)

    def test_a_calculation_needs_the_protections_of_a_write(self):
        with self.nothing_calculated():
            for path in self.CALCULATIONS:
                for headers, status in (
                        ({"Content-Type": "application/json"}, 403),
                        ({**HEADERS, "Origin": "http://evil.example"}, 403),
                        ({**HEADERS, "Origin": "http://127.0.0.1:5000"}, 403),
                        ({**HEADERS, "Sec-Fetch-Site": "cross-site"}, 403),
                        ({**HEADERS, "Content-Type": "text/plain"}, 415),
                        ({**HEADERS, "Host": "evil.example"}, 400)):
                    got = self.client.post(f"/api/{path}", content=b"{}", headers=headers)
                    self.assertEqual(got.status_code, status, (path, headers))

    def test_inputs_in_the_body_are_refused_and_not_ignored(self):
        with self.nothing_calculated():
            for path in self.CALCULATIONS:
                got = self.client.post(f"/api/{path}", content=b'{"analysts": 2}', headers=HEADERS)
                self.assertEqual(got.status_code, 422, path)
                self.assertEqual(got.json()["error"]["where"], "body")
        self.assertEqual(self.client.post("/api/capacity/exercise", headers=HEADERS).status_code,
                         200)

    def test_labels_stay_hidden_until_the_comparison(self):
        options = self.client.get("/api/experiments").json()
        self.assertEqual(options["options"][0]["id"], "sample")
        dataset = self.calculate("experiments/sample").json()
        self.assertEqual(dataset["items"], 6)
        for word in ("violation_", "eligible", "provable", "labels"):
            self.assertNotIn(word, json.dumps(dataset))
        result = self.calculate("experiments/sample/comparison").json()
        self.assertEqual(result["dataset"]["fingerprint"], dataset["fingerprint"])
        self.assertEqual(result, compare(sample()))
        item = self.calculate("experiments/sample/items/ITEM-5").json()
        self.assertEqual(item["truth"]["violation"], "ended_late")

    def test_export_and_bad_names(self):
        got = self.calculate("experiments/sample/comparison?format=markdown")
        self.assertEqual(got.text, comparison_markdown(compare(sample())))
        self.assertIn('filename="experiment-sample.md"', got.headers["content-disposition"])
        for path in ("seed-1234567", "other", "sample/comparison?format=html",
                     "sample/items/ITEM-9"):
            self.assertEqual(self.calculate(f"experiments/{path}").status_code, 422, path)

    def test_capacity_matches_the_command_and_checks_its_inputs(self):
        got = self.calculate("capacity/seed-11?analysts=2&approach=expiry-alert").json()
        settings = capacity.settings_for("seed-11", {"analysts": 2})
        self.assertEqual(got, capacity.simulation("seed-11", "expiry-alert", settings))
        self.assertEqual(self.client.get("/api/capacity").json()["defaults"]["analysts"], 1)
        item = self.calculate("capacity/exercise/items/URGENT-1").json()
        self.assertEqual([o["state"] for o in item["orders"]], ["waiting", "settled"])
        export = self.calculate("capacity/exercise?format=markdown")
        self.assertIn('filename="capacity-exercise.md"', export.headers["content-disposition"])
        for bad in ("exercise?analysts=99", "exercise?analysts=x", "nope", "sample?approach=nope",
                    "sample?format=html", "exercise/items/NOPE"):
            self.assertEqual(self.calculate(f"capacity/{bad}").status_code, 422, bad)

    def test_experiments_leave_the_database_alone(self):
        self.load(1)
        before = self.database.read_bytes()
        self.assertEqual(self.calculate("experiments/seed-11/comparison").status_code, 200)
        self.assertEqual(self.database.read_bytes(), before)
        self.assertEqual(len(self.client.get("/api/cases").json()["cases"]), 1)


class OperationTests(ApiCase):
    def test_health(self):
        data = self.client.get("/api/health").json()
        self.assertEqual(data["status"], "ok")

    def test_import_statuses(self):
        self.assertEqual(self.load(1).status_code, 201)
        repeat = self.load(1)
        self.assertEqual((repeat.status_code, repeat.json()["status"]), (200, "unchanged"))
        changed = json.dumps({**s.catalog(1), "title": "Other"}).encode()
        conflict = self.client.post("/api/cases", content=changed, headers=HEADERS)
        self.assertEqual(conflict.status_code, 409)
        added = self.client.post("/api/cases?new_version=true", content=changed, headers=HEADERS)
        self.assertEqual(added.json()["version"], 2)

    def test_cli_and_api_agree_on_all_twenty_cases(self):
        for number in range(1, 21):
            self.assertEqual(self.load(number).status_code, 201)
            case_id = f"CASE-{number:02d}"
            case = load_case_file(s.CATALOG / f"{case_id}.json")
            expected = assess(case)
            with self.subTest(case_id):
                got = self.client.post(f"/api/cases/{case_id}/evaluations", headers=HEADERS,
                                       content=b"{}")
                self.assertEqual(got.status_code, 200)
                self.assertEqual(got.json()["decision"], expected.to_dict())
                for name in report.FORMATS:
                    exported = self.client.get(f"/api/cases/{case_id}/report?format={name}")
                    self.assertEqual(exported.text, report.render(build_view(case), name), name)

    def load_lifecycle(self):
        folder = s.CATALOG.parent / "lifecycle"
        paths = sorted(folder.glob("*.json"))
        for path in paths:
            sent = self.client.post("/api/cases", content=path.read_bytes(), headers=HEADERS)
            self.assertEqual(sent.status_code, 201)
        return paths

    def test_approval_boundary_and_rollback(self):
        from .test_exception_replay import early

        self.assertEqual(self.client.post("/api/cases", json=early(), headers=HEADERS).status_code,
                         201)
        path = "/api/cases/EARLY"
        for clock in ("08:30:00", "08:49:59.999999", "08:50:00", "08:30:00"):
            params = {"as_of": s.at(clock)}
            outputs = [
                self.client.get(path, params=params),
                self.client.get(path + "/relationships", params=params),
                self.client.post(path + "/evaluations", params=params, json={}, headers=HEADERS),
                self.client.get(path + "/evaluations", params=params),
                *(self.client.get(path + "/report", params={**params, "format": fmt})
                  for fmt in report.FORMATS),
            ]
            for response in outputs:
                self.assertEqual(response.status_code, 200)
                self.assertEqual("EX-1" in response.text, clock == "08:50:00",
                                 (clock, response.request.url))
            self.assertEqual(len(outputs[0].json()["records"]), 4 if clock == "08:50:00" else 3)
        rejected = self.review("EARLY", as_of=s.at("08:30:00"), cited_refs=["EX-1"])
        self.assertEqual(rejected.status_code, 422)

    def test_cli_and_api_agree_on_lifecycle_cases(self):
        for path in self.load_lifecycle():
            case = load_case_file(path)
            expected = assess(case)
            with self.subTest(path.stem):
                got = self.client.post(f"/api/cases/{path.stem}/evaluations", headers=HEADERS,
                                       content=b"{}").json()["decision"]
                self.assertEqual(got, expected.to_dict())
                self.assertEqual(got["policy_version"], "lifecycle-policy-1.4")
                for name in report.FORMATS:
                    exported = self.client.get(f"/api/cases/{path.stem}/report?format={name}")
                    self.assertEqual(exported.text, report.render(build_view(case), name), name)

    def test_an_outdated_stored_answer_is_only_history(self):
        for number, data in enumerate((GRANT, LEAVER), 1):
            path = f"/api/cases/{data['case_id']}"
            self.assertEqual(self.client.post("/api/cases", json=data, headers=HEADERS).status_code,
                             201)
            now = plain(assess(parse_case(data)))
            with storage.connect(self.database) as db:
                old = keep(db, number, closed(data, now["policy_version"]))
            with self.subTest(data["case_id"]):
                got = self.client.post(f"{path}/evaluations", json={}, headers=HEADERS).json()
                self.assertEqual((got["decision"], got["superseded_by"]), (now, None))
                history = self.client.get(f"{path}/evaluations").json()["evaluations"]
                self.assertEqual([(e["evaluation_id"], e["superseded_by"]) for e in history],
                                 [(old, got["evaluation_id"]), (got["evaluation_id"], None)])
                self.assertEqual(self.client.get(f"{path}/report?format=json").json(), now)

    def test_a_posted_capture_agrees_with_the_command_and_keeps_its_source(self):
        for number in (1, 2, 3):
            folder = s.ROOT / "cases" / "lab" / f"LAB-0{number}"
            got = self.client.post("/api/cases", content=capture_text(folder).encode(),
                                   headers=HEADERS)
            self.assertEqual(got.status_code, 201, got.text)
            view = build_view(load_case_file(folder))
            path = f"/api/cases/LAB-0{number}"
            decision = self.client.post(f"{path}/evaluations", headers=HEADERS,
                                        json={}).json()["decision"]
            self.assertEqual(decision["reason_code"], assess(view.case).reason_code)
            self.assertEqual(self.client.get(f"{path}/report?format=markdown").text,
                             report.render(view, "markdown"))
        self.assertEqual(got.json()["files_also_in"], ["LAB-01", "LAB-02"])
        records = self.client.get("/api/cases/LAB-02").json()["records"]
        event = next(r for r in records if r["ref"] == "SEC-1010:5121")
        self.assertEqual((event["origin"]["file"], event["origin"]["position"]),
                         ("security-1010.xml", 2))

    def test_queue_and_evidence_carry_no_judgment(self):
        for number in range(1, 21):
            self.load(number)
        self.load_lifecycle()
        queue = self.client.get("/api/cases").json()["cases"]
        self.assertEqual(len(queue), 37)
        pages = [json.dumps(queue)]
        pages += [self.client.get(f"/api/cases/{c['case_id']}").text for c in queue]
        for page in pages:
            for word in ("ESCALATE", "VERIFY", "WATCH", "CLOSE", "reason_code", "recommendation",
                         "delay", "summary"):
                self.assertNotIn(word, page)

    def test_relationships_follow_the_cutoff_in_every_format(self):
        self.load(2)
        early = "2026-12-10T09:20:00%2B05:00"
        now = self.client.get("/api/cases/CASE-02/relationships").json()
        then = self.client.get(f"/api/cases/CASE-02/relationships?as_of={early}").json()
        refs = [{ref for k in data["links"] for ref in k["refs"]} for data in (now, then)]
        self.assertEqual(refs[0] - refs[1], {"S28"})
        case = build_view(load_case_file(s.CATALOG / "CASE-02.json"))
        for name in report.GRAPH_FORMATS:
            sent = self.client.get(f"/api/cases/CASE-02/relationships?format={name}")
            self.assertEqual(sent.text, report.render_relationships(case, name))
            self.assertIn("CASE-02-relationships", sent.headers["content-disposition"])
        self.assertEqual(
            self.client.get("/api/cases/CASE-02/relationships?format=html").status_code, 422)
        self.assertEqual(self.client.get("/api/cases/NONE/relationships").status_code, 404)

    def test_unidentified_snapshot_relationships_and_reports_via_api(self):
        scenarios = (
            ("UNID-NO-REM", s.case(snapshots=[s.snapshot(members=[None])], case_id="UNID-NO-REM"),
             True, "E401", "ESSENTIAL_IDENTITY_MISSING"),
            ("UNID-WITH-REM", s.case([s.removal()], [s.snapshot(members=[None])],
                                     case_id="UNID-WITH-REM"),
             False, "R402", "POST_REMOVAL_MEMBERSHIP_UNCERTAIN"),
        )
        for case_id, payload, expect_inferred, latest_ref, expected_reason in scenarios:
            with self.subTest(case_id=case_id):
                posted = self.client.post("/api/cases", json=payload, headers=HEADERS)
                self.assertEqual(posted.status_code, 201)
                graph = self.client.get(f"/api/cases/{case_id}/relationships").json()
                inferred = [k for k in graph["links"] if k["basis"] == "inferred"]
                self.assertEqual(bool(inferred), expect_inferred)
                if expect_inferred:
                    self.assertEqual(inferred[0]["refs"], ["E401"])
                latest_links = [k for k in graph["links"]
                                if k["refs"] == [latest_ref] and k["basis"] == "observed"]
                self.assertEqual({k["state"] for k in latest_links}, {"latest"})
                s28_links = [k for k in graph["links"]
                             if k["refs"] == ["S28"] and k["basis"] == "observed"]
                self.assertEqual({k["state"] for k in s28_links}, {"uncertain"})
                md = self.client.get(f"/api/cases/{case_id}/relationships?format=markdown").text
                html = self.client.get(f"/api/cases/{case_id}/report?format=html").text
                self.assertIn("a listed account is unidentified", md)
                self.assertIn("a listed account is unidentified", html)
                self.assertEqual("has an inferred path" in md, expect_inferred)
                self.assertEqual("has an inferred path" in html, expect_inferred)
                decision = self.client.post(f"/api/cases/{case_id}/evaluations",
                                            headers=HEADERS, json={}).json()["decision"]
                self.assertEqual(decision["recommendation"], "VERIFY")
                self.assertEqual(decision["reason_code"], expected_reason)

    def test_history_and_report_with_analyst_judgment(self):
        self.load(1)
        created = self.review()
        self.assertEqual(created.status_code, 201)
        self.assertEqual(self.review().status_code, 200)
        self.assertEqual(self.review(rationale="Other").status_code, 409)
        history = self.client.get("/api/cases/CASE-01/reviews").json()["reviews"]
        self.assertEqual(len(history), 1)
        markdown = self.client.get("/api/cases/CASE-01/report?format=markdown")
        self.assertIn("Removed in time.", markdown.text)
        self.assertIn("Revision 1", markdown.text)
        self.assertIn('filename="CASE-01-report.md"', markdown.headers["content-disposition"])

    def test_validation_errors_are_structured_and_quiet(self):
        self.load(1)
        cases = [
            (self.client.get("/api/cases/CASE-99"), 404, "not_found"),
            (self.client.get("/api/cases/..%2F..%2Fetc"), 404, "not_found"),
            (self.client.get("/api/cases/bad%20id"), 422, "input_error"),
            (self.client.get("/api/cases/CASE-01?version=abc"), 422, "input_error"),
            (self.client.get("/api/cases/CASE-01?as_of=yesterday"), 422, "input_error"),
            (self.client.get("/api/cases/CASE-01/report?format=exe"), 422, "input_error"),
            (self.client.get("/api/nothing"), 404, "not_found"),
            (self.review(rationale=""), 422, "input_error"),
            (self.client.post("/api/cases", content=b'{"secret-token": 1}', headers=HEADERS),
             422, "input_error"),
        ]
        for response, status, code in cases:
            with self.subTest(url=str(response.url)):
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json()["error"]["code"], code)
                for leak in ("Traceback", str(self.database.parent), "secret-token", "yesterday"):
                    self.assertNotIn(leak, response.text)

    def test_a_version_too_large_to_store_is_not_found(self):
        self.load(1)
        for path in ("", "/step", "/report", "/relationships"):
            with self.subTest(path):
                response = self.client.get(f"/api/cases/CASE-01{path}", params={
                    "version": 2 ** 70, "direction": "next"})
                self.assertEqual((response.status_code, response.json()["error"]["code"]),
                                 (404, "not_found"))
        response = self.client.post("/api/cases/CASE-01/evaluations", content=b"{}",
                                    headers=HEADERS, params={"version": 2 ** 70})
        self.assertEqual(response.status_code, 404)

    def test_unexpected_failure_hides_details(self):
        from unittest import mock

        with mock.patch("overstay.service.list_cases",
                        side_effect=RuntimeError("/home/secret/path")), \
                self.assertLogs("overstay.api", "ERROR") as logs:
            response = self.client.get("/api/cases")
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("secret", response.text + "".join(logs.output))


class ProtectionTests(ApiCase):
    BODY = b"{}"

    def post(self, headers, content=BODY):
        return self.client.post("/api/cases", content=content, headers=headers)

    def test_cross_site_and_rebinding_requests_are_refused(self):
        self.assertEqual(self.post({"Content-Type": "application/json"}).status_code, 403)
        self.assertEqual(
            self.post({**HEADERS, "Origin": "http://evil.example"}).status_code, 403)
        self.assertEqual(
            self.post({**HEADERS, "Content-Type": "text/plain"}).status_code, 415)
        rebound = self.client.get("/api/cases", headers={"Host": "evil.example:8000"})
        self.assertEqual(rebound.status_code, 400)
        same_origin = self.post({**HEADERS, "Origin": "http://127.0.0.1:8000"})
        self.assertEqual(same_origin.status_code, 422)  # accepted, then validated

    def test_no_cross_origin_access_is_offered(self):
        response = self.client.options(
            "/api/cases", headers={"Origin": "http://evil.example",
                                   "Access-Control-Request-Method": "POST"})
        self.assertNotIn("access-control-allow-origin", response.headers)

    def test_size_limit_and_headers(self):
        self.assertEqual(self.post(HEADERS, b" " * (MAX_BYTES + 1)).status_code, 413)
        response = self.client.get("/api/health")
        self.assertIn("frame-ancestors 'none'", response.headers["content-security-policy"])
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_requests_from_other_sites_and_ports_are_refused(self):
        self.load(2)
        report = "/api/cases/CASE-02/report?format=html"
        for site, expected in (("cross-site", 403), ("same-site", 403), ("same-origin", 200),
                               ("none", 200), (None, 200)):
            headers = {"Sec-Fetch-Site": site} if site else {}
            with self.subTest(site):
                self.assertEqual(self.client.get(report, headers=headers).status_code, expected)
        # A link to the workspace itself still opens.
        self.assertNotEqual(
            self.client.get("/", headers={"Sec-Fetch-Site": "cross-site"}).status_code, 403)

    def test_refusals_carry_the_same_headers(self):
        answers = (
            self.client.get("/api/cases", headers={"Host": "evil.example"}),
            self.client.get("/api/cases", headers={"Sec-Fetch-Site": "cross-site"}),
            self.post({**HEADERS, "Origin": "null"}), self.post({}),
            self.client.delete("/api/cases", headers=HEADERS), self.client.get("/api/nothing"))
        for answer in answers:
            with self.subTest(answer.status_code):
                self.assertGreaterEqual(answer.status_code, 400)
                self.assertIn("code", answer.json()["error"])
                for name in ("content-security-policy", "x-content-type-options",
                             "cross-origin-resource-policy"):
                    self.assertIn(name, answer.headers)
                self.assertEqual(answer.headers["cache-control"], "no-store")

    def test_no_answer_may_be_shown_in_a_frame(self):
        """The page and its files, data, refusals and every kind of download."""
        from fastapi.testclient import TestClient

        from overstay.api.app import SECURITY_HEADERS, create_app

        self.load(1)
        page = self.database.parent / "dist"
        page.mkdir()
        (page / "index.html").write_text("<!doctype html><title>Overstay</title>", "utf-8")
        (page / "page.js").write_text("export {};", "utf-8")
        client = TestClient(create_app(self.database, page), base_url="http://127.0.0.1:8000")
        self.addCleanup(client.close)
        report = "/api/cases/CASE-01/report?format="
        formats = ("html", "markdown", "json", "text")
        for path, status, host in (
            ("/", 200, None), ("/page.js", 200, None), ("/none.js", 404, None),
            ("/", 400, "evil.example"), ("/api/health", 200, None),
            *((report + format, 200, None) for format in formats),
        ):
            with self.subTest(path=path, host=host):
                answer = client.get(path, headers={"Host": host} if host else {})
                self.assertEqual(answer.status_code, status)
                for name, value in SECURITY_HEADERS.items():
                    sent = answer.headers[name]
                    if name == "Content-Security-Policy":
                        # A report has a stricter one. The rule about frames is the same.
                        self.assertIn("frame-ancestors 'none'", sent.split("; "))
                    else:
                        self.assertEqual(sent, value)

    def test_interactive_docs_are_off(self):
        for path in ("/docs", "/openapi.json", "/redoc"):
            self.assertEqual(self.client.get(path).status_code, 404)


@unittest.skipUnless(HAS_API, "install requirements-dev.txt to run the API tests")
class EntryPointTests(unittest.TestCase):
    """The documented command, on a real loopback socket."""

    def test_python_m_overstay_api(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        with tempfile.TemporaryDirectory() as folder:
            process = subprocess.Popen(
                [sys.executable, "-m", "overstay.api", "--db", str(Path(folder, "d.db")),
                 "--port", str(port)],
                cwd=s.ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            try:
                base = f"http://127.0.0.1:{port}"
                for _ in range(100):
                    try:
                        urllib.request.urlopen(f"{base}/api/health", timeout=1).read()
                        break
                    except (urllib.error.URLError, ConnectionError):
                        time.sleep(0.05)
                request = urllib.request.Request(
                    f"{base}/api/cases", data=(s.CATALOG / "CASE-02.json").read_bytes(),
                    headers=HEADERS)
                self.assertEqual(urllib.request.urlopen(request, timeout=5).status, 201)
                queue = json.load(urllib.request.urlopen(f"{base}/api/cases", timeout=5))
                self.assertEqual(queue["cases"][0]["case_id"], "CASE-02")
            finally:
                process.terminate()
                process.communicate(timeout=10)


if __name__ == "__main__":
    unittest.main()
