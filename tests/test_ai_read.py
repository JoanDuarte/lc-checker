"""A check never comes out COMPLIANT when an AI supplied any of its values: at most REVIEW. No key, no network."""
import base64
import contextlib
import io
import json
import re
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from lc_checker import api, check, llm
from lc_checker.__main__ import main
from lc_checker.mcp import respond
from lc_checker.parse import doc_kind, parse_document
from lc_checker.web import Handler
from tests.test_rules import corrected, load

BL, INVOICE, PACKING = "02_bill_of_lading.txt", "01_commercial_invoice.txt", "05_packing_list.txt"
NO_TITLE = "Forwarded by the agent\nplease see below\nregards\n"
PENDING = "BENEFICIARY RESPONSE: PENDING\n:20:LC-SAMPLE-260914\n:26E:1\n:30:261001\n:48:30 DAYS AFTER THE DATE OF SHIPMENT\n"


def reads_everything_right(parts, schema):
    """A model that makes no mistake. The fake PDFs here are just their text as bytes."""
    if schema == "conflicts":
        return {"conflicts": []}
    text = parts[0][1].decode() if isinstance(parts[0], tuple) else parts[0].removeprefix("Document:\n")
    cells = {f: {"value": c["value"], "quote": c["quote"], "page": 1} for f, c in parse_document(text)["provenance"].items()}
    return {"kind": doc_kind(text.replace(NO_TITLE, "")), **cells}


def reads_nothing(parts, schema):
    answer = reads_everything_right(parts, schema)
    return answer if schema == "conflicts" else {"kind": answer["kind"]}


@contextlib.contextmanager
def ai(model=reads_everything_right, scan=False):
    with mock.patch.object(llm, "available", return_value=True), mock.patch.object(llm, "_ask", side_effect=model), \
            mock.patch.object(llm, "text_layer", side_effect=lambda pdf: "" if scan else pdf.decode()):
        yield


def with_pdfs(docs, *names):
    return [(n.replace(".txt", ".pdf"), t.encode()) if n in names else (n, t) for n, t in docs.items()]


def ai_read(report):
    return [f for f in report["findings"] if f["rule"] == "ai_read"]


class AiReadTest(unittest.TestCase):
    def post_check(self, request):
        """POST /api/check on a real local web server."""
        srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        srv.daemon_threads = False
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close()))
        req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}/api/check", json.dumps(request).encode(),
                                     {"Content-Type": "application/json"})
        with contextlib.redirect_stdout(io.StringIO()), urllib.request.urlopen(req, timeout=10) as res:
            return json.load(res)

    def assertAiRead(self, report, verdict, document):
        self.assertEqual(report["verdict"], verdict)
        self.assertEqual([(f["severity"], f["document"]) for f in ai_read(report)], [("review", document)])


class Check(AiReadTest):
    def setUp(self):
        self.lc, self.docs = corrected()

    def test_pdf_read_without_a_mistake_is_still_review(self):
        for scan in (False, True):
            with self.subTest(scan=scan), ai(scan=scan):
                self.assertAiRead(check(self.lc, with_pdfs(self.docs, BL)), "REVIEW", "Bill of lading")

    def test_text_the_parser_cannot_classify(self):
        self.docs[BL] = NO_TITLE + self.docs[BL]
        with ai():
            self.assertAiRead(check(self.lc, list(self.docs.items())), "REVIEW", "Bill of lading")

    def test_model_that_returned_no_value_still_counts(self):
        with ai(model=reads_nothing):
            self.assertAiRead(check(self.lc, with_pdfs(self.docs, PACKING)), "REVIEW", "Packing list")

    def test_one_finding_names_each_kind_once_and_leads_the_reviews(self):
        files = with_pdfs(self.docs, INVOICE, BL) + [("second_bl.pdf", self.docs[BL].encode())]
        with ai():
            r = check(self.lc, files)
        self.assertEqual([f["document"] for f in ai_read(r)], ["Commercial invoice, Bill of lading"])
        self.assertIn("3 of 8 documents", ai_read(r)[0]["found"])
        self.assertEqual(next(f["rule"] for f in r["findings"] if f["severity"] == "review"), "ai_read")

    def test_real_discrepancy_is_still_discrepant(self):
        self.docs[BL] = load()[1][BL]
        with ai():
            r = check(self.lc, with_pdfs(self.docs, BL))
        self.assertAiRead(r, "DISCREPANT", "Bill of lading")
        self.assertIn(("ports", "Bill of lading"), [(f["rule"], f["document"]) for f in r["findings"] if f["severity"] == "discrepancy"])

    def test_accepting_a_pending_amendment_obeys_the_same_rule(self):
        def if_accepted(files):
            return check(self.lc, files, amendments=[PENDING])["amendments"]["if_pending_accepted"]["verdict"]
        with ai():
            self.assertEqual(if_accepted(list(self.docs.items())), "COMPLIANT")
            self.assertEqual(if_accepted(with_pdfs(self.docs, BL)), "REVIEW")

    def test_plain_text_no_model_read_is_compliant(self):
        for use_llm in (False, True):
            with self.subTest(use_llm=use_llm), ai():
                r = check(self.lc, list(self.docs.items()), use_llm=use_llm)
                self.assertEqual((r["verdict"], ai_read(r)), ("COMPLIANT", []))


class Surfaces(AiReadTest):
    def setUp(self):
        self.lc, self.docs = corrected()

    def request(self, *pdfs):
        return {"lc": self.lc, "docs": [{"name": n, "base64": base64.b64encode(c).decode()} if isinstance(c, bytes) else {"name": n, "content": c}
                                        for n, c in with_pdfs(self.docs, *pdfs)]}

    def test_cli(self):
        def run(*pdfs):
            with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as out, ai():
                (Path(d) / "00_mt700.txt").write_text(self.lc)
                for n, c in with_pdfs(self.docs, *pdfs):
                    (Path(d) / n).write_bytes(c if isinstance(c, bytes) else c.encode())
                main([d])
            return out.getvalue()
        self.assertIn("Verdict: COMPLIANT", run())
        out = run(BL)
        self.assertIn("Verdict: REVIEW", out)
        self.assertIn("1. [REVIEW] Bill of lading  AI extraction", out)

    def test_api(self):
        with ai():
            self.assertEqual(api.handle("/api/check", self.request())["verdict"], "COMPLIANT")
            self.assertAiRead(api.handle("/api/check", self.request(BL)), "REVIEW", "Bill of lading")

    def test_web_server(self):
        with ai():
            self.assertAiRead(self.post_check(self.request(BL)), "REVIEW", "Bill of lading")


class Mcp(AiReadTest):
    """The caller is an AI that typed the text, so every result needs a person."""

    def call(self, lc, docs, **extra):
        reply = respond({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "check_presentation", "arguments": {
            "mt700": lc, "documents": [{"name": n, "content": t} for n, t in docs.items()], **extra}}})
        return json.loads(reply["result"]["content"][0]["text"])

    def test_clean_set_is_review(self):
        self.assertAiRead(self.call(*corrected()), "REVIEW", "All")

    def test_discrepant_set_is_discrepant(self):
        self.assertAiRead(self.call(*load()), "DISCREPANT", "All")

    def test_accepting_a_pending_amendment_is_review(self):
        self.assertEqual(self.call(*corrected(), amendments=[PENDING])["amendments"]["if_pending_accepted"]["verdict"], "REVIEW")

    def test_no_usable_documents(self):
        # This credit asks for no document the rules know, so nothing else holds the verdict back.
        lc = re.sub(r"(?ms)^:46A:.*?(?=^:\d\d)", ":46A:+AS PER CONTRACT\n", corrected()[0])
        for docs in ({}, {"note.txt": "hello"}):
            with self.subTest(docs=docs):
                self.assertAiRead(self.call(lc, docs), "REVIEW", "All")


if __name__ == "__main__":
    unittest.main()
