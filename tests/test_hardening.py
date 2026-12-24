"""Hostile and malformed input: every fix from the attack pass on the public demo has a test here."""
import asyncio
import contextlib
import io
import json
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from lc_checker.api import handle, loads, sample
from lc_checker.parse import mt700_tags

ROOT = Path(__file__).resolve().parent.parent
S = sample()
LC, DOCS = S["lc"]["content"], S["docs"]


def tag(text, t, value):
    return re.sub(rf"(?m)^(:{t}:).*$", lambda m: m.group(1) + value, text, count=1)


def check(lc=LC, docs=DOCS, **kw):
    return handle("/api/check", {"lc": lc, "docs": docs, **kw}, use_llm=False)


def mt707(body, status="ACCEPTED"):
    return f"BENEFICIARY RESPONSE: {status}\n:20:LC-SAMPLE-260914\n:26E:1\n{body}\n"


class Hardening(unittest.TestCase):
    def test_impossible_document_date_is_a_discrepancy_not_a_crash(self):
        for bad in ("2026-02-31", "31 Feb 2026", "0000-01-01", "12 Okt 2026"):
            docs = [dict(d, content=re.sub(r"(?m)^(Shipped on board date:).*$", r"\1 " + bad, d["content"])) for d in DOCS]
            out = check(docs=docs)
            hit = [f for f in out["findings"] if f["rule"] == "impossible_date"]
            self.assertEqual(len(hit), 1, bad)
            self.assertEqual((hit[0]["severity"], hit[0]["document"]), ("discrepancy", "Bill of lading"))

    def test_huge_numbers_stay_valid_json(self):
        docs = [dict(d, content=re.sub(r"(?mi)^((?:amount payable|gross weight \(kg\)|originals|bags)[^:]*:).*$",
                                       r"\1 " + "9" * 400, d["content"])) for d in DOCS]
        json.dumps(check(docs=docs), default=str, allow_nan=False)

    def test_malformed_mt700_fields_give_a_clear_error(self):
        cases = {("31D", "310230LONDON"): "bad SWIFT date", ("31D", ""): r"missing field\(s\) 31D$", ("44C", "000000"): "bad SWIFT date",
                 ("31D", "   "): r"missing field\(s\) 31D$", ("31C", "261331"): "bad SWIFT date", ("44C", "261331"): "bad SWIFT date",
                 ("32B", "USD" + "9" * 400 + ","): "bad 32B amount", ("39A", "-5/-5"): "bad 39A", ("39A", "999/999"): "bad 39A",
                 ("39A", "abc"): "bad 39A"}
        for (t, v), msg in cases.items():
            with self.assertRaisesRegex(ValueError, msg):
                check(lc=tag(LC, t, v))
        with self.assertRaisesRegex(ValueError, "32B appear more than once"):
            check(lc=LC + "\n:32B:USD1,00\n")
        check(lc=LC + "\n:27:2/2\n:20:LC-SAMPLE-260914\n")

    def test_blank_optional_date_reads_like_an_absent_tag(self):
        for t in ("31C", "44C"):
            absent = re.sub(rf"(?m)^:{t}:.*\n", "", LC)
            self.assertNotEqual(absent, LC)
            for blank in ("", "   "):
                with self.subTest(tag=t, blank=blank):
                    lc = tag(LC, t, blank)
                    self.assertEqual(check(lc=lc), check(lc=absent))
                    self.assertEqual(handle("/api/review", {"draft": lc}), handle("/api/review", {"draft": absent}))

    def test_blank_latest_shipment_is_not_checked(self):
        hit = [f["severity"] for f in check(lc=tag(LC, "44C", ""))["findings"] if f["rule"] == "latest_shipment"]
        self.assertEqual(hit, ["not_checked"])

    def test_blank_date_in_an_amendment_is_rejected_by_name(self):
        for t in ("31E", "44C"):
            for value in ("", "   ", "\n:72Z:NO OTHER CHANGE", "\n-}"):
                for status in ("ACCEPTED", "PENDING", "REJECTED"):
                    with self.subTest(tag=t, value=value, status=status):
                        with self.assertRaisesRegex(ValueError, rf"not a readable MT707: blank date in field\(s\) {t}$"):
                            check(amendments=[mt707(f":{t}:{value}", status)])

    def test_amendment_changes_only_the_dates_it_states(self):
        for body, expiry, shipment in ((":72Z:NO DATES", "2026-11-30", "2026-10-31"), (":31E:261215", "2026-12-15", "2026-10-31"),
                                       (":44C:261115", "2026-11-30", "2026-11-15"), (":44C:\n261115", "2026-11-30", "2026-11-15")):
            with self.subTest(body=body):
                lc = check(amendments=[mt707(body)])["lc"]
                self.assertEqual((lc["expiry_date"], lc["latest_shipment"]), (expiry, shipment))

    def test_cli_reports_a_blank_amendment_date_without_a_traceback(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "mt707.txt"
            for t in ("31E", "44C"):
                with self.subTest(tag=t):
                    path.write_text(mt707(f":{t}:"))
                    r = subprocess.run([sys.executable, "-m", "lc_checker", "--no-llm", "examples/lead-silver-ore", "--amend", str(path)],
                                       cwd=ROOT, capture_output=True, text=True)
                    self.assertEqual((r.returncode, r.stdout, r.stderr),
                                     (2, "", f"lc-checker: error: not a readable MT707: blank date in field(s) {t}\n"))

    def test_cli_reports_an_unreadable_credit_without_a_traceback(self):
        with tempfile.TemporaryDirectory() as d:
            lc = Path(d) / "mt700.txt"
            for value, msg in (("", "missing field(s) 31D"), ("261331", "bad SWIFT date '261331'")):
                lc.write_text(tag(LC, "31D", value))
                for args in (["--no-llm", str(lc)], ["review", str(lc)]):
                    with self.subTest(value=value, args=args[0]):
                        r = subprocess.run([sys.executable, "-m", "lc_checker", *args], cwd=ROOT, capture_output=True, text=True)
                        self.assertEqual((r.returncode, r.stdout), (2, ""))
                        self.assertIn(msg, r.stderr)
                        self.assertNotIn("Traceback", r.stderr)

    def test_empty_port_in_credit_or_amendment(self):
        check(lc=tag(LC, "44F", ""))
        amends = [a["content"] for a in S["amendments"]]
        check(amendments=[tag(amends[0], "44F", "")] + amends[1:])

    def test_huge_port_with_one_typo_is_compared_in_linear_time(self):
        port = "A " * 100_000
        bl = f"BILL OF LADING\nPort of discharge: {port}C\n"
        t = time.time()
        check(lc=tag(LC, "44F", f"{port}B"), docs=[{"name": "bl.txt", "content": bl}])
        self.assertLess(time.time() - t, 2)

    def test_wrong_json_types_are_rejected_by_name(self):
        for req, msg in [({"lc": 5, "docs": []}, "lc must be text"), ({"lc": LC, "docs": "x"}, "docs must be a list"),
                         ({"lc": LC, "docs": [1]}, "each document"), ({"lc": LC, "docs": [{"content": "x"}]}, "document name"),
                         ({"lc": LC, "docs": [{"name": "a.txt", "base64": "!!"}]}, "base64 is not valid"),
                         ({"lc": LC, "docs": [], "amendments": "x"}, "amendments must be a list"), ([], "JSON object")]:
            with self.assertRaisesRegex(ValueError, msg):
                handle("/api/check", req)
        with self.assertRaisesRegex(ValueError, "draft must be text"):
            handle("/api/review", {"draft": None})

    def test_deep_json_is_refused_before_parsing(self):
        t = time.time()
        for text in ("[" * 10000, "[[]" * 100000, '{"a":' * 50):
            with self.assertRaisesRegex(ValueError, "nested too deeply"):
                loads(text)
        with self.assertRaises(ValueError):
            loads('["' + '\\"' * 600000)
        self.assertEqual(loads('{"lc": "[[[[[[[[[[[[[[[[[[[[[[[[[[[[\\"[[[["}')["lc"][:3], "[[[")
        self.assertLess(time.time() - t, 1)
        loads(json.dumps({"lc": LC, "docs": DOCS}))

    def test_many_short_lines_are_linear(self):
        t = time.time()
        tags = mt700_tags(LC + "\n" + "A\n" * 400_000)
        self.assertLess(time.time() - t, 2)
        self.assertEqual(tags["20"], "LC-SAMPLE-260914")

    def test_static_assets_send_security_headers(self):
        subprocess.run([sys.executable, "scripts/build_worker.py"], cwd=ROOT, check=True, capture_output=True)
        headers = (ROOT / "dist" / "site" / "_headers").read_text()
        for h in ("frame-ancestors 'none'", "default-src 'self'", "X-Content-Type-Options: nosniff"):
            self.assertIn(h, headers)


class WorkerEntry(unittest.TestCase):
    """worker/entry.py with a stand-in for the Workers runtime module."""

    @classmethod
    def setUpClass(cls):
        class Response:
            def __init__(self, body, status=200, headers=None):
                self.body, self.status, self.headers = json.loads(body), status, headers
        sys.modules["workers"] = types.SimpleNamespace(Response=Response, WorkerEntrypoint=object)
        sys.modules["js"] = types.SimpleNamespace(Object=types.SimpleNamespace(fromEntries=dict))
        sys.modules["pyodide"] = types.SimpleNamespace()
        sys.modules["pyodide.ffi"] = types.SimpleNamespace(to_js=lambda x, dict_converter=None: x)
        sys.path.insert(0, str(ROOT / "worker"))
        import entry
        cls.entry = entry

    def post(self, body, path="/api/check", length=None, env=None, ip="203.0.113.7"):
        req = types.SimpleNamespace(url="https://x.dev" + path, method="POST",
                                    headers={"Content-Length": str(len(body) if length is None else length), "CF-Connecting-IP": ip})

        async def text():
            return body
        req.text = text
        worker = self.entry.Default()
        worker.env = env or types.SimpleNamespace()
        self.logs = getattr(self, "logs", io.StringIO())
        with contextlib.redirect_stdout(self.logs):
            return asyncio.run(worker.fetch(req))

    def test_rate_limit_per_ip(self):
        class Limiter:
            def __init__(self):
                self.seen = {}

            async def limit(self, opts):
                self.seen[opts["key"]] = self.seen.get(opts["key"], 0) + 1
                return types.SimpleNamespace(success=self.seen[opts["key"]] <= 30)
        env = types.SimpleNamespace(API_LIMITER=Limiter())
        codes = [self.post("{}", env=env).status for _ in range(32)]
        self.assertEqual(codes, [400] * 30 + [429] * 2)
        r = self.post("{}", env=env)
        self.assertIn("too many requests", r.body["error"])
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(self.post("{}", env=env, ip="198.51.100.1").status, 400)
        self.assertIn('name = "API_LIMITER"', (ROOT / "wrangler.toml").read_text())

    def test_errors_never_show_internals(self):
        r = self.post("[" * 10000)
        self.assertEqual((r.status, r.body["error"]), (400, "request JSON is nested too deeply"))
        self.assertEqual(self.post("x", length=3 * 1024 * 1024).status, 413)
        self.assertEqual(self.post("x" * (2 * 1024 * 1024 + 1), length=0).status, 413)
        r = self.post(json.dumps({"lc": 5, "docs": []}))
        self.assertEqual((r.status, r.body["error"]), (400, "lc must be text"))
        orig = self.entry.handle
        self.entry.handle = lambda *a, **k: 1 / 0
        try:
            r = self.post(json.dumps({"lc": LC, "docs": []}))
        finally:
            self.entry.handle = orig
        self.assertEqual(r.status, 500)
        self.assertNotIn("ZeroDivision", r.body["error"])
        self.assertIn("frame-ancestors 'none'", r.headers["Content-Security-Policy"])
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(self.post(json.dumps({"lc": LC, "docs": DOCS})).body["verdict"], "DISCREPANT")

    def test_malformed_inputs_never_return_500(self):
        big_weight = [dict(d, content=d["content"].replace("124,800", "9" * 308)) for d in DOCS]
        r_wt = self.post(json.dumps({"lc": LC, "docs": big_weight}))
        self.assertEqual(r_wt.status, 200)
        json.dumps(r_wt.body, allow_nan=False)

        r_days = self.post(json.dumps({"lc": LC.replace("21 DAYS", "9999999999 DAYS"), "docs": DOCS}))
        self.assertEqual(r_days.status, 400)
        self.assertIn("48", r_days.body["error"])

        far_bl = [dict(d, content=d["content"].replace("Shipped on board date: 2026-10-22", "Shipped on board date: 9999-12-30")) for d in DOCS]
        self.assertEqual(self.post(json.dumps({"lc": LC, "docs": far_bl})).status, 200)

        for cl in ("abc", "-1"):
            self.assertEqual(self.post(json.dumps({"lc": LC, "docs": DOCS}), length=cl).status, 400)
            self.assertEqual(self.post("{}", path="/mcp", length=cl).status, 400)

        no_32b = "\n".join(l for l in LC.splitlines() if not l.startswith(":32B:"))
        r_32b = self.post(json.dumps({"lc": no_32b, "docs": DOCS, "amendments": [S["amendments"][2]["content"]]}))
        self.assertEqual(r_32b.status, 400)
        self.assertIn("32B", r_32b.body["error"])

        r_rev = self.post(json.dumps({"draft": S["draft"]["content"], "contract": "Provisional payment: none\n"}), path="/api/review")
        self.assertEqual(r_rev.status, 200)

    def test_mcp_route_and_metrics(self):
        points = []
        env = types.SimpleNamespace(METRICS=types.SimpleNamespace(writeDataPoint=points.append))
        r = self.post('{"jsonrpc":"2.0","id":1,"method":"tools/list"}', path="/mcp", env=env)
        self.assertEqual(r.status, 503)
        r = self.post(json.dumps({"lc": LC, "docs": DOCS}), env=env)
        logs = self.logs
        self.assertTrue(r.headers["X-Request-Id"])
        self.assertEqual([p["blobs"][:3] for p in points], [["/mcp", "not_configured", "503"], ["/api/check", "ok", "200"]])
        self.assertEqual(points[1]["blobs"][4], "DISCREPANT")
        line = json.loads(logs.getvalue().splitlines()[-1])
        self.assertEqual((line["route"], line["findings"], line["request_id"]), ("/api/check", 4, r.headers["X-Request-Id"]))
        self.assertNotIn(LC[:30], logs.getvalue() + json.dumps(points))

        def broken(_):
            raise RuntimeError("analytics engine down")
        with contextlib.redirect_stderr(io.StringIO()):
            r = self.post(json.dumps({"lc": LC, "docs": DOCS}), env=types.SimpleNamespace(METRICS=types.SimpleNamespace(writeDataPoint=broken)))
        self.assertEqual(r.status, 200)


class WebPostHardening(unittest.TestCase):
    def test_negative_or_invalid_content_length_and_mcp_query_string(self):
        from lc_checker import remote
        from lc_checker.web import Handler
        srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        srv.daemon_threads = False
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close()))
        port = srv.server_address[1]

        def send(raw):
            with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
                sock.sendall(raw)
                sock.shutdown(socket.SHUT_WR)
                out = b""
                while chunk := sock.recv(4096):
                    out += chunk
            head, _, body = out.partition(b"\r\n\r\n")
            return int(head.decode().split()[1]), json.loads(body.decode())

        with mock.patch.dict("os.environ", {}, clear=True), contextlib.redirect_stdout(io.StringIO()):
            code, body = send(b"POST /mcp?x=1 HTTP/1.1\r\nHost: localhost\r\nContent-Length: 2\r\n\r\n{}")
            self.assertEqual((code, body["error"]), (503, remote.DISABLED))

            code, _ = send(f"POST /mcp?x=1 HTTP/1.1\r\nHost: localhost\r\nContent-Length: {remote.MAX_BODY + 1}\r\n\r\n".encode())
            self.assertEqual(code, 413)

            for bad_cl in (b"-1", b"abc"):
                code, body = send(b"POST /api/check HTTP/1.1\r\nHost: localhost\r\nContent-Length: " + bad_cl + b"\r\n\r\n" + b"{}" * 64)
                self.assertEqual((code, body["error"]), (400, "invalid Content-Length"))

            req = json.dumps({"lc": LC, "docs": DOCS}).encode()
            code, body = send(f"POST /api/check?x=1 HTTP/1.1\r\nHost: localhost\r\nContent-Length: {len(req)}\r\n\r\n".encode() + req)
            self.assertEqual((code, body["verdict"]), (200, "DISCREPANT"))


class McpGarbage(unittest.TestCase):
    def test_bad_lines_do_not_kill_the_server(self):
        lines = ['{"jsonrpc":"2.0","id":1,"method":"tools/call","params":"str"}', "[1,2]", "null", "[" * 100000,
                 '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"review_lc_draft","arguments":[1]}}',
                 '{"jsonrpc":"2.0","id":3,"method":"ping"}']
        out = subprocess.run([sys.executable, "-m", "lc_checker.mcp"], input="\n".join(lines) + "\n", capture_output=True,
                             text=True, cwd=ROOT, timeout=30)
        replies = [json.loads(l) for l in out.stdout.splitlines()]
        self.assertEqual(len(replies), 6, out.stderr)
        self.assertEqual(replies[0]["error"]["code"], -32602)
        self.assertEqual(replies[4]["error"], {"code": -32602, "message": "invalid params: arguments must be an object"})
        self.assertEqual(replies[-1], {"jsonrpc": "2.0", "id": 3, "result": {}})


class McpArgumentTypes(unittest.TestCase):
    def test_wrong_types_get_a_json_rpc_error_naming_the_field(self):
        from lc_checker.mcp import respond

        def call(name, args):
            return respond({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
        cases = [("check_presentation", {"mt700": 5, "documents": []}, "arguments.mt700 must be a string"),
                 ("check_presentation", {"mt700": LC}, "arguments.documents is required"),
                 ("check_presentation", {"mt700": LC, "documents": "x"}, "arguments.documents must be an array"),
                 ("check_presentation", {"mt700": LC, "documents": [{"name": "a", "content": 7}]}, "arguments.documents[0].content must be a string"),
                 ("apply_amendments", {"mt700": LC, "amendments": [None]}, "arguments.amendments[0] must be a string"),
                 ("review_lc_draft", {"mt700": LC, "contract": 5}, "arguments.contract must be a string")]
        for name, args, msg in cases:
            self.assertEqual(call(name, args)["error"], {"code": -32602, "message": "invalid params: " + msg})
        self.assertFalse(call("check_presentation", {"mt700": LC, "documents": DOCS, "amendments": None})["result"]["isError"])


class RuleCount(unittest.TestCase):
    def test_every_surface_states_the_registry_count(self):
        from lc_checker.mcp import TOOLS
        from lc_checker.rules import RULES
        n = len(RULES)
        self.assertIn(f"{n} UCP 600", next(t for t in TOOLS if t["name"] == "check_presentation")["description"])
        readme = (ROOT / "README.md").read_text()
        heading = f"## Reference: the {n} presentation checks"
        self.assertIn(heading, readme)
        section = readme.split(heading)[1].split("\n## ")[0]
        self.assertEqual(len(re.findall(r"(?m)^\| \d+ \|", section)), n)
        self.assertNotRegex(readme, rf"\b(?!{n}\b)\d+ (UCP 600|presentation rules)")
        js = "".join(p.read_text() for p in (ROOT / "lc_checker" / "static" / "assets").glob("*.js"))
        self.assertIn(f"runs `,{n},` UCP", js, "rebuild ui/ with `cd ui && npm run build` after changing lc_checker/rules.py")


if __name__ == "__main__":
    unittest.main()
