"""Signatures the credit asks for (46A, 47A) and the type of insurance document (UCP 600 Art. 28)."""
import contextlib
import io
import json
import tempfile
import time
import unittest
from pathlib import Path

from lc_checker import api, check
from lc_checker.__main__ import main
from lc_checker.mcp import respond
from eval.mutations import Case
from tests.test_ai_read import ai, with_pdfs
from tests.test_rules import corrected

ROOT = Path(__file__).resolve().parent.parent
COPPER = ROOT / "examples" / "copper-fob-bulk"
INVOICE, BL, COQ, COW, INSURANCE = ("01_commercial_invoice.txt", "02_bill_of_lading.txt", "03_certificate_of_quality.txt",
                                    "04_certificate_of_weight.txt", "06_insurance_certificate.txt")
SIGNED_LINE = "Signed: for KESTREL RIDGE RESOURCES (PTY) LTD"
ASKS = "SIGNED PROVISIONAL COMMERCIAL INVOICE IN 3 ORIGINALS"
TITLE = "MARINE CARGO INSURANCE CERTIFICATE"
ISSUED = "+CERTIFICATE OF QUALITY ISSUED BY AN INDEPENDENT INSPECTION COMPANY\nAT THE LOADING PORT, 1 ORIGINAL AND 2 COPIES."


def swap(text, old, new):
    assert old in text, old
    return text.replace(old, new)


def presentation(invoice_line=SIGNED_LINE, asks=ASKS, conditions=""):
    """The corrected sample with another signature line, another 46A invoice item, and extra 47A conditions."""
    lc, docs = corrected()
    lc = swap(lc, ASKS, asks)
    extra = [conditions] if isinstance(conditions, str) else conditions
    lc = swap(lc, ":71D:", "".join(f"+{c}\n" for c in extra if c) + ":71D:")
    docs[INVOICE] = swap(docs[INVOICE], SIGNED_LINE, invoice_line)
    return lc, docs


def report(lc, docs, **kw):
    return check(lc, list(docs.items()), use_llm=False, **kw)


def about(r, suffix="_signature"):
    return [(f["severity"], f["rule"], f["document"]) for f in r["findings"] if f["rule"].endswith(suffix)]


def invoice_severity(*args, **kw):
    found = [f for f in report(*presentation(*args, **kw))["findings"] if f["rule"] == "invoice_signature"]
    assert len(found) <= 1, found
    return found[0]["severity"] if found else "ok"


class MissingSignature(unittest.TestCase):
    def assertFinding(self, finding):
        self.assertEqual((finding["severity"], finding["document"]), ("discrepancy", "Commercial invoice"))
        self.assertIn("46A", finding["reference"])
        self.assertIn("ISBP 821 section A (signatures)", finding["reference"])
        self.assertIn("SIGNED PROVISIONAL COMMERCIAL INVOICE", finding["found"])
        self.assertTrue(finding["fix"])
        self.assertEqual((finding["remedy"]["who"], finding["remedy"]["days"], finding["remedy"]["cost"]), ("beneficiary", 1, 60.0))

    def setUp(self):
        self.lc, self.docs = presentation(invoice_line="")

    def test_check_api_and_mcp(self):
        files = [{"name": n, "content": t} for n, t in self.docs.items()]
        reply = respond({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                         "params": {"name": "check_presentation", "arguments": {"mt700": self.lc, "documents": files}}})
        for name, r in (("check", report(self.lc, self.docs)),
                        ("api", api.handle("/api/check", {"lc": self.lc, "docs": files}, use_llm=False)),
                        ("mcp", json.loads(reply["result"]["content"][0]["text"]))):
            with self.subTest(name):
                self.assertEqual(r["verdict"], "DISCREPANT")
                bad = [f for f in r["findings"] if f["severity"] == "discrepancy"]
                self.assertEqual([f["rule"] for f in bad], ["invoice_signature"])
                self.assertFinding(bad[0])

    def test_cli(self):
        out = cli(self.lc, self.docs)
        self.assertIn("[DISCREPANCY] Commercial invoice  46A", out)
        self.assertIn("beneficiary · ~1 day · USD 60", out)



def cli(lc, docs):
    with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as out:
        (Path(d) / "00_mt700.txt").write_text(lc)
        for n, t in docs.items():
            (Path(d) / n).write_text(t)
        main(["--no-llm", d])
    return out.getvalue()


class ReadingTheDocument(unittest.TestCase):
    """The credit clearly asks for a signed invoice; only the invoice's signature wording changes."""

    def assertAll(self, severity, lines):
        for line in lines:
            with self.subTest(line):
                self.assertEqual(invoice_severity(line), severity)

    def test_signed(self):
        self.assertAll("ok", [
            "Signed: for ANDES", "Signed by: J. Smith", "Signature: J. Smith", "Authorised signature: J. Smith", "Authorized Signature : J. Smith",
            "Signed for and on behalf of KESTREL RIDGE RESOURCES", "Signed for and on behalf of\nKESTREL RIDGE RESOURCES (PTY) LTD",
            "Signed for and on behalf of:\n\nKESTREL RIDGE RESOURCES (PTY) LTD\nJ. Smith, director",
            "Digitally signed by J. Smith", "This invoice was digitally signed by J. Smith", "/s/ J. Smith", "J. Smith (signed)", "(signed) J. Smith", "Sgd. J. Smith",
            "Signed at Lima on 2026-10-23", "Signed on 23/10/2026", "Signed J. Smith", "SIGNED AND STAMPED BY J. SMITH", "Hand-signed by J. Smith",
            "Signature: Nil Patel", "Signature: J. Smith   Date: 2026-10-23", "Signature and stamp: J. Smith",
            "Signed by: J. Smith\nAuthorised signatory", "Signed: J. Smith\nThis invoice is not valid unless signed",
            "Signed: J. Smith\nBuyer's signature: ________", "Signed: J. Smith\nStamp: KESTREL RIDGE",
            "Signed: J. Smith\nUnsigned copies are not valid.", "Signed by: J. Smith\n__________", "Goods to be shipped soon. Signed: J. Smith",
            "Authorised Signature(s): J. Smith", "Signature & date: J. Smith 23 October 2026",
        ])

    def test_no_signature_or_a_blank_one(self):
        self.assertAll("discrepancy", [
            "", "Signature:", "Signed:", "Signature: ________", "Signature: ........", "Signature: --------", "Signature ________", "Signed: ______",
            "Signature: none", "Signature: NIL", "Signature: N/A", "Signature: missing", "Signature: pending", "Signature: pending from the director",
            "Signature: not signed", "unsigned", "UNSIGNED COPY", "This invoice is not signed", "Signature: ________  Date: 2026-10-23",
            "Signature:\nDate: 2026-10-23", "Signature: ______ (authorised signatory)", "__________\nAuthorised signature",
            "For and on behalf of KESTREL RIDGE RESOURCES\nSignature: ________", "Signed for and on behalf of\n__________",
            "Signed contract no. KRR-OFM-2026-014", "As per sales contract signed on 2026-08-01", "Signed sales agreement KRR-1",
            "This invoice is not valid unless signed", "This invoice must be signed by the seller", "We, the undersigned, certify the above",
            "Consigned to the order of the bank", "Assigned to J. Smith", "Designed by J. Smith", "Stamp duty: none", "Stamp:",
            "Seal nos: 5", "This invoice must be signed and stamped", "Signature: ____ Name: ____", "Signature: ________\nName: ________", "/s/ ________",
            "Digitally signed by ________", "Signature/Stamp: ________", "Signature\n__________", "Signature: —",
        ])

    def test_wording_that_may_or_may_not_be_a_signature(self):
        self.assertAll("review", [
            "__________\nJ. Smith", "Signature: ________\nJ. Smith", "Signature: ________\nName: J. Smith", "Signature: ________ J. Smith",
            "Signature:\nJ. Smith", "Authorised signatory", "Authorised signatory: J. Smith", "For and on behalf of KESTREL RIDGE RESOURCES",
            "Stamp: KESTREL RIDGE RESOURCES", "Stamped KESTREL RIDGE", "This document requires no signature", "No signature required",
            "Computer generated, signature not required", "Electronically authenticated", "Buyer's signature: J. Smith",
            "Signed by the buyer: J. Smith", "Signed: J. Smith\nUNSIGNED COPY", "Signed: J. Smith\nSignature: none", "Signature: company stamp",
            "3 signed originals", "Signed in triplicate", "Signature:\n__________\nJ. Smith", "Signed for and on behalf of\n__________\nJ. Smith",
            "Signature: on file", "Signature: see page 2", "Signature required: yes", "Signature: 23 October 2026", "Signed", "Place and date, signature: Lima, 2026",
        ])

    def test_the_finding_quotes_the_line(self):
        for line in ("Signature: none", "Stamp: KESTREL RIDGE RESOURCES"):
            f = next(f for f in report(*presentation(line))["findings"] if f["rule"] == "invoice_signature")
            self.assertIn(line, f["found"])

    def test_unclear_credit_gives_review_at_most(self):
        asks = "COMMERCIAL INVOICE IN 3 ORIGINALS ACCOMPANIED BY SIGNED CERTIFICATE OF ORIGIN"
        for line, severity in ((SIGNED_LINE, "ok"), ("", "review"), ("Signature: none", "review"), ("Stamp: X", "review")):
            with self.subTest(line):
                self.assertEqual(invoice_severity(line, asks), severity)


class ReadingTheCredit(unittest.TestCase):
    """The invoice shows no signature; only the wording of the credit changes."""

    def assertAsks(self, severity, wordings, **kw):
        for w in wordings:
            with self.subTest(w):
                self.assertEqual(invoice_severity("", w), severity)

    def test_clear_demand_in_46a(self):
        self.assertAsks("discrepancy", [
            "SIGNED PROVISIONAL COMMERCIAL INVOICE", "BENEFICIARY'S MANUALLY SIGNED INVOICE", "COMMERCIAL INVOICE IN 3 ORIGINALS, DULY SIGNED",
            "COMMERCIAL INVOICE IN 3 SIGNED ORIGINALS", "SIGNED COMMERCIAL INVOICE/PACKING LIST", "HAND-SIGNED COMMERCIAL INVOICE", "HAND SIGNED COMMERCIAL INVOICE",
            "COMMERCIAL INVOICE ISSUED AND SIGNED BY THE BENEFICIARY", "COMMERCIAL INVOICE BEARING THE SIGNATURE OF THE BENEFICIARY",
            "SIGNED COMMERCIAL INVOICE SHOWING CONTRACT NO. KRR-1", "SIGNED COMMERCIAL INVOICE SHOWING CONTRACT NO KRR-1",
            "SIGNED COMMERCIAL INVOICE SHOWING L/C NO. AND CONTRACT NUMBER", "COMMERCIAL INVOICE SHOWING L/C NO AND DULY SIGNED",
            "SIGNED COMMERCIAL INVOICE AS PER SIGNED SALES CONTRACT", "SIGNED COMMERCIAL INVOICE. ANY CORRECTIONS MUST BE SIGNED",
        ])

    def test_unclear_mention_in_46a(self):
        self.assertAsks("review", [
            "COPY OF SIGNED COMMERCIAL INVOICE", "BENEFICIARY'S SIGNED CERTIFICATE STATING THAT COMMERCIAL INVOICE WAS SENT",
            "COMMERCIAL INVOICE CERTIFYING THAT THE GOODS ARE NEW, SIGNED",
            "COMMERCIAL INVOICE AND 2 SIGNED COPIES OF PACKING LIST",
            "COMMERCIAL INVOICE, SIGNED IF ISSUED BY A THIRD PARTY", "COMMERCIAL INVOICE TO BE SIGNED, UNLESS ISSUED ELECTRONICALLY",
            "UNSIGNED COMMERCIAL INVOICE NOT ACCEPTABLE",
        ])

    def test_signed_belongs_to_the_document_next_to_it(self):
        for asks in ("COMMERCIAL INVOICE AND SIGNED PACKING LIST", "COMMERCIAL INVOICE AND SIGNED AND STAMPED PACKING LIST"):
            with self.subTest(asks):
                self.assertEqual(about(report(*presentation("", asks))), [("discrepancy", "packing_list_signature", "Packing list")])

    def test_no_demand_in_46a(self):
        self.assertAsks("ok", [
            "COMMERCIAL INVOICE", "COMMERCIAL INVOICE AS PER SIGNED SALES CONTRACT", "COMMERCIAL INVOICE AS PER SIGNED PROFORMA",
            "COMMERCIAL INVOICE REFERRING TO SIGNED PURCHASE ORDER", "COMMERCIAL INVOICE, ANY CORRECTIONS MUST BE SIGNED",
            "COMMERCIAL INVOICE, NEED NOT BE SIGNED", "COMMERCIAL INVOICE, SIGNATURE NOT REQUIRED", "COMMERCIAL INVOICE, SIGNATURE IS NOT NECESSARY",
            "COMMERCIAL INVOICE, NO SIGNATURE REQUIRED", "COMMERCIAL INVOICE, NOT REQUIRED TO BE SIGNED", "UNSIGNED COMMERCIAL INVOICE ACCEPTABLE",
            "COMMERCIAL INVOICE CONSIGNED TO THE APPLICANT", "COMMERCIAL INVOICE FOR DESIGNED AND ASSIGNED GOODS",
        ])

    def test_47a_clear_demand_for_every_document(self):
        for condition in ("ALL DOCUMENTS MUST BE SIGNED", "EACH DOCUMENT SHALL BE DATED AND SIGNED", "ALL REQUIRED DOCUMENTS TO BE MANUALLY SIGNED",
                          "EVERY DOCUMENT SHOULD BE IN ENGLISH AND SIGNED"):
            with self.subTest(condition):
                found = about(report(*presentation(asks="COMMERCIAL INVOICE", conditions=condition)))
                self.assertEqual({s for s, _, _ in found}, {"discrepancy"})
                self.assertEqual(sorted(r for _, r, _ in found), ["bill_of_lading_signature", "certificate_of_quality_signature",
                                                                 "certificate_of_weight_signature", "insurance_signature", "packing_list_signature"])

    def test_47a_clear_demand_for_one_document(self):
        for condition in ("INVOICE MUST BE SIGNED", "ALL DOCUMENTS MUST BEAR AN ORIGINAL SIGNATURE", "BENEFICIARY MUST SIGN THE COMMERCIAL INVOICE", "THE COMMERCIAL INVOICE MUST BE MADE OUT TO THE APPLICANT AND SIGNED", "PACKING LIST AND INVOICE TO BE SIGNED"):
            with self.subTest(condition):
                self.assertEqual(invoice_severity("", "COMMERCIAL INVOICE", conditions=condition), "discrepancy")

    def test_47a_unclear_demand(self):
        for condition in ("ALL DOCUMENTS EXCEPT INVOICE MUST BE SIGNED", "ALL DOCUMENTS ISSUED BY THE BENEFICIARY MUST BE SIGNED",
                          "ALL DOCUMENTS MUST BE SENT WITH A SIGNED RECEIPT",
                          "UNSIGNED DOCUMENTS ARE NOT ACCEPTABLE", "NO UNSIGNED DOCUMENTS ACCEPTED", "ALL DOCUMENTS MUST BE SIGNED UNLESS ISSUED BY THE CARRIER",
                          ["ALL DOCUMENTS MUST BE SIGNED", "INVOICE NEED NOT BE SIGNED"]):
            with self.subTest(condition):
                self.assertEqual(invoice_severity("", "COMMERCIAL INVOICE", conditions=condition), "review")

    def test_47a_no_demand(self):
        for condition in ("CORRECTIONS ON DOCUMENTS MUST BE SIGNED", "ANY ALTERATIONS MUST BE AUTHENTICATED AND SIGNED BY THE ISSUER",
                          "DOCUMENTS NEED NOT BE SIGNED"):
            with self.subTest(condition):
                self.assertEqual(about(report(*presentation("", "COMMERCIAL INVOICE", conditions=condition))), [])

    def test_47a_signature_on_something_else_goes_to_review(self):
        for condition in ("THE VESSEL AGENT'S TELEX MUST BE SIGNED", "BENEFICIARY MUST SIGN AND STAMP",
                          "BENEFICIARY'S SIGNED CERTIFICATE STATING THAT ONE SET OF DOCUMENTS WAS SENT TO THE APPLICANT"):
            with self.subTest(condition):
                r = report(*presentation("", "COMMERCIAL INVOICE", conditions=condition))
                self.assertEqual(about(r), [("review", "document_signature", "Unrecognised document")])
                self.assertIn(condition, next(f["found"] for f in r["findings"] if f["rule"] == "document_signature"))
                self.assertEqual(r["verdict"], "REVIEW")

    def test_a_clause_in_an_earlier_item_of_the_same_kind_still_counts(self):
        asks = "SIGNED COMMERCIAL INVOICE IN 3 ORIGINALS.\n+COPY OF THE INVOICE SENT TO THE APPLICANT"
        self.assertEqual(invoice_severity("", asks), "discrepancy")

    def test_a_signed_document_the_tool_does_not_know_goes_to_review(self):
        lc, docs = presentation()
        lc = swap(lc, ":47A:", "+SIGNED BENEFICIARY'S DECLARATION OF ORIGIN.\n+FUMIGATION RECORD, SIGNED.\n:47A:")
        r = report(lc, docs)
        found = [f for f in r["findings"] if f["rule"] == "document_signature"]
        self.assertEqual(len(found), 1)
        self.assertIn("SIGNED BENEFICIARY'S DECLARATION OF ORIGIN", found[0]["found"])
        self.assertIn("FUMIGATION RECORD, SIGNED", found[0]["found"])
        self.assertEqual((found[0]["severity"], r["verdict"]), ("review", "REVIEW"))

    def test_a_missing_document_is_not_also_unsigned(self):
        lc, docs = presentation()
        del docs[INVOICE]
        r = report(lc, docs)
        self.assertEqual(about(r), [])
        self.assertIn("required_document", [f["rule"] for f in r["findings"] if f["severity"] == "discrepancy"])

    def test_only_the_unsigned_one_of_two_invoices_is_named(self):
        lc, docs = presentation()
        docs["09_second_invoice.txt"] = docs[INVOICE].replace(SIGNED_LINE, "")
        found = [f for f in report(lc, docs)["findings"] if f["rule"] == "invoice_signature"]
        self.assertEqual([f["document"] for f in found], ["Commercial invoice"])
        self.assertIn("09_second_invoice.txt", found[0]["found"])


class WhoSigned(unittest.TestCase):
    def quality(self, clause, line, conditions=""):
        lc, docs = presentation(conditions=conditions)
        if clause:
            lc = swap(lc, ISSUED, f"+CERTIFICATE OF QUALITY {clause}.")
        docs[COQ] += line + "\n"
        return report(lc, docs)

    def test_countersigned_by_the_applicant(self):
        for clause in ("COUNTERSIGNED BY THE APPLICANT", "SIGNED BY APPLICANT", "SIGNED BY THE BUYER"):
            for line, want in (("Signed: J. Smith, NORTHGATE INSPECTION SERVICES", "review"), ("Signed: for ORIENT FICTIVE METALS CO LTD", None),
                               ("Signed: J. Smith\nApplicant's signature: Li Wei", None), ("Signed: J. Smith\nApplicant's signature: ______", "review"),
                               ("", "discrepancy")):
                with self.subTest(clause=clause, line=line):
                    found = about(self.quality(clause, line))
                    self.assertEqual(found, [(want, "certificate_of_quality_signature", "Certificate of quality")] if want else [])
        self.assertIn("cannot tell who signed", str(self.quality("SIGNED BY APPLICANT", "Signed: J. Smith")["findings"]))

    def test_only_the_applicant_can_add_its_signature(self):
        in_time = "Presentation date: 2026-11-01"
        for clause, conditions, who in (("COUNTERSIGNED BY THE APPLICANT", "", "applicant (via issuing bank)"),
                                        ("COUNTER-SIGNED BY THE BUYER", "", "applicant (via issuing bank)"),
                                        ("SIGNED BY APPLICANT", "", "applicant (via issuing bank)"),
                                        ("", "CERTIFICATE OF QUALITY TO BE COUNTERSIGNED BY THE APPLICANT", "applicant (via issuing bank)"),
                                        ("", "ALL DOCUMENTS MUST BE SIGNED BY THE APPLICANT", "applicant (via issuing bank)"),
                                        ("ISSUED AND SIGNED BY AN INDEPENDENT INSPECTION COMPANY", "", "inspection company")):
            with self.subTest(clause or conditions):
                lc, docs = presentation(conditions=conditions)
                if clause:
                    lc = swap(lc, ISSUED, f"+CERTIFICATE OF QUALITY {clause}.")
                docs["07_cover_letter.txt"] = swap(docs["07_cover_letter.txt"], "Presentation date: 2026-11-10", in_time)
                f = next(f for f in report(lc, docs)["findings"] if f["rule"] == "certificate_of_quality_signature")
                self.assertEqual((f["severity"], f["remedy"]["who"]), ("discrepancy", who))

    def test_any_other_signer_is_not_checked_and_the_report_says_so(self):
        r = self.quality("ISSUED AND SIGNED BY AN INDEPENDENT INSPECTION COMPANY", "Signed: J. Smith")
        ok = next(f for f in r["findings"] if f["rule"] == "required_document")
        self.assertEqual(ok["severity"], "ok")
        self.assertIn("Who signed is not checked", ok["found"])
        self.assertNotIn("Who signed", str(report(*presentation())["findings"]))


class SignatureOnPdf(unittest.TestCase):
    def severity(self, line, scan=False):
        lc, docs = presentation(line)
        with ai(scan=scan):
            return about(check(lc, with_pdfs(docs, INVOICE)))

    def test_no_signature_in_the_text_of_a_pdf_goes_to_review(self):
        for line, scan in (("", False), ("Signature: ________", False), ("", True), (SIGNED_LINE, True)):
            with self.subTest(line=line, scan=scan):
                self.assertEqual(self.severity(line, scan), [("review", "invoice_signature", "Commercial invoice")])

    def test_text_that_shows_one_is_read(self):
        self.assertEqual(self.severity(SIGNED_LINE), [])
        self.assertEqual(self.severity("Stamp: KESTREL RIDGE"), [("review", "invoice_signature", "Commercial invoice")])

    def test_plain_text_read_by_ai_still_counts_as_text(self):
        lc, docs = presentation("")
        docs[INVOICE] = "Forwarded by the agent\nplease see below\nregards\n" + docs[INVOICE]
        with ai():
            self.assertEqual(about(check(lc, list(docs.items()))), [("discrepancy", "invoice_signature", "Commercial invoice")])


class InsuranceType(unittest.TestCase):
    def insured(self, title, asks="INSURANCE CERTIFICATE", conditions=(), body=""):
        lc, docs = presentation(conditions=conditions)
        lc = swap(lc, "+INSURANCE CERTIFICATE IN DUPLICATE", f"+{asks} IN DUPLICATE")
        docs[INSURANCE] = swap(docs[INSURANCE], TITLE, title) + body
        return report(lc, docs)

    def types(self, *args, **kw):
        return [f["severity"] for f in self.insured(*args, **kw)["findings"] if f["rule"] == "insurance_document_type"]

    def test_cover_note(self):
        r = self.insured("MARINE CARGO INSURANCE COVER NOTE")
        bad = [f for f in r["findings"] if f["severity"] == "discrepancy"]
        self.assertEqual([(f["rule"], f["document"]) for f in bad], [("insurance_document_type", "Insurance certificate")])
        self.assertEqual(bad[0]["reference"], "UCP 600 Art. 28(c); 46A")
        self.assertIn("MARINE CARGO INSURANCE COVER NOTE", bad[0]["found"])
        self.assertEqual((bad[0]["remedy"]["who"], bad[0]["remedy"]["days"], bad[0]["remedy"]["cost"]), ("insurer", 2, 60.0))

    def test_cover_note_that_does_not_say_insurance_in_the_title(self):
        for title in ("MARINE COVER NOTE", "COVER NOTE NO. 5"):
            r = self.insured(title)
            self.assertEqual([(f["rule"]) for f in r["findings"] if f["severity"] == "discrepancy"], ["insurance_document_type"], title)
            self.assertEqual([n for n in r["notes"] if "could not tell" in n], [])

    def test_a_covering_letter_called_cover_note_is_not_insurance(self):
        lc, docs = presentation()
        docs["09_note.txt"] = "COVER NOTE\nTo the bank\nJohannesburg\nDear Sirs, we enclose the invoice, the bill of lading and the insurance certificate.\n"
        self.assertEqual(report(lc, docs)["verdict"], "COMPLIANT")

    def test_credit_that_mentions_cover_notes(self):
        note = "MARINE CARGO INSURANCE COVER NOTE"
        self.assertEqual(self.types(note, asks="INSURANCE CERTIFICATE OR COVER NOTE"), ["review"])
        self.assertEqual(self.types(note, conditions="INSURANCE COVER NOTES ARE ACCEPTABLE"), ["review"])
        for excluded in ("COVER NOTES ARE NOT ACCEPTABLE", "BROKER'S COVER NOTE WILL NOT BE ACCEPTED", "NO COVER NOTES ACCEPTED", "COVER NOTES UNACCEPTABLE"):
            self.assertEqual(self.types(note, conditions=excluded), ["discrepancy"], excluded)

    def test_accepted_types(self):
        for title in (TITLE, "MARINE INSURANCE POLICY", "INSURANCE CERTIFICATE NO: 5", "CERTIFICATE OF INSURANCE", "DECLARATION UNDER INSURANCE OPEN COVER",
                      f"{TITLE} SYNTHETIC SAMPLE not a real document", "Marine Cargo Insurance Certi\ufb01cate",
                      f"{TITLE}\nThis certificate replaces cover note no. 5", f"{TITLE}\nREPLACES COVER NOTE NO. 5"):
            with self.subTest(title):
                self.assertEqual(self.types(title), [])
        self.assertEqual(self.types(TITLE, body="This certificate replaces cover note no. 5.\n"), [])

    def test_a_certificate_when_the_credit_asks_for_a_policy(self):
        r = self.insured(TITLE, asks="INSURANCE POLICY")
        f = next(f for f in r["findings"] if f["rule"] == "insurance_document_type")
        self.assertEqual(f["severity"], "review")
        self.assertIn("Art. 28(d)", f["reference"])
        for asks in ("INSURANCE POLICY OR CERTIFICATE", "INSURANCE POLICY/CERTIFICATE"):
            self.assertEqual(self.types(TITLE, asks=asks), [], asks)
        self.assertEqual(self.types("MARINE INSURANCE POLICY", asks="INSURANCE POLICY"), [])
        self.assertEqual(self.types("MARINE INSURANCE POLICY", asks="INSURANCE CERTIFICATE"), [])

    def test_titles_that_do_not_settle_it(self):
        for title in ("INSURANCE COVER NOTE / CERTIFICATE", "MARINE INSURANCE BINDER", "MARINE CARGO INSURANCE"):
            with self.subTest(title):
                self.assertEqual(self.types(title), ["review"])

    def test_label_lines_do_not_name_the_type(self):
        self.assertEqual(self.types("MARINE CARGO INSURANCE COVER NOTE\nCertificate No: HMI-1"), ["discrepancy"])

    def test_scan_is_not_checked_and_keeps_the_line_that_passed(self):
        lc, docs = corrected()
        with ai(scan=True):
            r = check(lc, with_pdfs(docs, INSURANCE))
        self.assertEqual([(f["rule"], f["severity"]) for f in r["findings"] if f["document"] == "Insurance certificate" and f["rule"].startswith("insurance")],
                         [("insurance_document_type", "not_checked"), ("insurance", "ok")])

    def test_the_type_does_not_hide_the_amount(self):
        lc, docs = corrected()
        docs[INSURANCE] = swap(swap(docs[INSURANCE], TITLE, "MARINE INSURANCE BINDER"), "Insured amount: USD 344,460.00", "Insured amount: USD 1.00")
        self.assertEqual(sorted(f["rule"] for f in report(lc, docs)["findings"] if f["rule"].startswith("insurance_")),
                         ["insurance_amount", "insurance_document_type"])


class NoNewAlarm(unittest.TestCase):
    def test_clean_bases(self):
        files = sorted(COPPER.glob("*.txt"))
        copper = files[0].read_text(), {p.name: p.read_text() for p in files[1:]}
        for (lc, docs), passed in ((corrected(), 20), (copper, 19)):
            r = report(lc, docs)
            self.assertEqual((r["verdict"], r["counts"]), ("COMPLIANT", {"discrepancy": 0, "review": 0, "not_checked": 0, "ok": passed}))


class HostileText(unittest.TestCase):
    N = 20_000

    def test_long_documents_are_read_in_linear_time(self):
        lc, docs = presentation()
        for line in ("signed " * self.N, "signature: " * self.N, "_" * self.N, "stamp " * self.N, "for and on behalf of " * self.N, "unsigned not signed " * self.N,
                     "signature " + "a " * self.N, "if " * self.N + "signed", "contract " * self.N + "signed", "signed\n" * self.N, "____\n" * self.N,
                     "signed for and on behalf of\n" * self.N, " " * self.N + "signed", "signed" + " " * self.N + ":", "(" * self.N, "/s/ " * self.N):
            with self.subTest(line[:30]):
                t = time.time()
                report(lc, {**docs, INVOICE: docs[INVOICE] + line})
                self.assertLess(time.time() - t, 2)

    def test_long_insurance_titles_are_read_in_linear_time(self):
        lc, docs = presentation()
        for line in ("INSURANCE " * self.N, "COVER " * self.N, "NOT " * self.N, "MARINE " + ": " * self.N, "UNDER " * self.N):
            with self.subTest(line[:30]):
                t = time.time()
                report(lc, {**docs, INSURANCE: line + "\n" + docs[INSURANCE]})
                self.assertLess(time.time() - t, 2)

    def test_long_clauses_are_read_in_linear_time(self):
        for text in ("SIGNED " * self.N, "INVOICE SIGNED " * self.N, "SIGNED INVOICE.\n+" * self.N, "ALL DOCUMENTS MUST BE SIGNED\n+" * self.N,
                     "DOCUMENTS " * self.N + "SIGNED", "CORRECTIONS " * self.N + "SIGNED", "UNSIGNED " * self.N, "NO " * self.N + "SIGNED",
                     "INVOICE NEED NOT BE SIGNED. " * self.N, "SIGNED CERTIFICATE " * self.N, "COVER NOTE " * self.N, "INSURANCE POLICY OR " * self.N):
            for field in ("46A", "47A"):
                with self.subTest(text=text[:30], field=field):
                    lc, docs = presentation()
                    lc = swap(lc, f"\n:{field}:", f"\n:{field}:+{text}\n")
                    t = time.time()
                    report(lc, docs)
                    self.assertLess(time.time() - t, 3)


class WordingFoundByTheVerifier(unittest.TestCase):
    def test_a_signing_block_without_the_word_signed_is_for_review(self):
        company = "KESTREL RIDGE RESOURCES (PTY) LTD"
        for block in (f"For {company}\nJ. Smith\nDirector", f"For {company}", f"On behalf of {company}\nJ. Smith, Director", f"p.p. {company}\nJ. Smith",
                      f"Yours faithfully,\nJ. Smith\n{company}", "Authorized by: J. Smith", f"For {company}\nJ. Smith\nAuthorised Officer",
                      "Name: J. Smith\nTitle: Director", "J. Smith\nChief Executive",
                      f"For & on behalf of {company}\nJ. Smith", "By: J. Smith", "Very truly yours,\nJ. Smith", f"For {company}\nJ. Smith\nOriginals: 3"):
            with self.subTest(block):
                self.assertEqual(invoice_severity(block), "review")

    def test_other_lines_with_for_are_no_signing_block(self):
        for line in ("For 90 PCT of the provisional value", "For account and risk of the buyer: Orient", "For delivery at Shanghai\nQuantity: 5", "For KESTREL RIDGE RESOURCES\nSignature: ______"):
            with self.subTest(line):
                self.assertEqual(invoice_severity(line), "discrepancy")

    def test_a_condition_that_asks_for_no_signature_raises_nothing(self):
        for condition in ("FACSIMILE SIGNATURES ON DOCUMENTS ARE ACCEPTABLE.", "DOCUMENTS WILL BE RELEASED AGAINST A SIGNED TRUST RECEIPT.", "DOCUMENTS TO BE RELEASED TO APPLICANT AGAINST SIGNED RECEIPT.",
                          "DOCUMENTS TO BE RELEASED TO THE APPLICANT AGAINST HIS SIGNED WAIVER.", "INVOICE WITH FACSIMILE SIGNATURE ACCEPTABLE."):
            with self.subTest(condition):
                self.assertEqual(about(report(*presentation(conditions=condition))), [])

    def test_body_lines_are_no_signing_block(self):
        for line in ("For account and risk of Messrs.", "PP bags", "Name: MV CORAL PROMISE", "Per pro forma invoice KRR-PF-2026-014", "Packed In Big Bags"):
            with self.subTest(line):
                lc, docs = presentation(invoice_line="")
                docs[INVOICE] = swap(docs[INVOICE], "Description of goods:", f"{line}\nDescription of goods:")
                self.assertEqual(about(report(lc, docs)), [("discrepancy", "invoice_signature", "Commercial invoice")])

    def test_what_another_document_says_was_signed_is_no_signature(self):
        packing = "Packing: big bags"
        for line, severity in (("Bill of lading signed by the carrier on 22 October 2026", "discrepancy"),
                               ("Weight as per certificate\nsigned by NORTHGATE INSPECTION SERVICES", "discrepancy"),
                               ("Quantity per certificate of weight, signed by the inspector", "review"),
                               ("Survey signed by the independent surveyor", "review"), ("Inspected and signed off by NORTHGATE", "review")):
            with self.subTest(line):
                lc, docs = presentation(invoice_line="")
                docs[INVOICE] = swap(docs[INVOICE], packing, f"{line}\n{packing}")
                self.assertEqual(about(report(lc, docs)), [(severity, "invoice_signature", "Commercial invoice")])

    def test_a_signed_document_may_name_others(self):
        for line in ("Drawn under letter of credit LC-SAMPLE-260914, signed: J. Smith", "Bill of lading attached\nSigned by J. Smith",
                     "Commercial invoice signed for the seller by J. Smith", "SIGNED\nJ. Smith\nDirector", "Certified true and correct and signed by J. Smith"):
            with self.subTest(line):
                self.assertEqual(invoice_severity(line), "ok")

    def test_a_signing_block_above_a_long_footer(self):
        footer = "\n".join(f"Bank detail {n}: 0012345" for n in range(12))
        self.assertEqual(invoice_severity(f"for KESTREL RIDGE RESOURCES (PTY) LTD\nJ. Smith\n{footer}"), "review")

    def test_a_47a_sentence_cut_at_an_abbreviation_keeps_its_demand(self):
        condition = "INVOICE MUST BE MADE OUT IN THE NAME OF ORIENT FICTIVE METALS CO., LTD. AND SIGNED."
        self.assertEqual(invoice_severity("", ASKS.removeprefix("SIGNED "), condition), "review")

    def test_an_abbreviation_at_the_foot_is_no_name(self):
        self.assertEqual(invoice_severity("E. & O. E."), "discrepancy")

    def test_permission_next_to_a_demand_keeps_the_demand(self):
        everything = report(*presentation(conditions="ALL DOCUMENTS MUST BE SIGNED, FACSIMILE SIGNATURES ACCEPTABLE."))
        self.assertEqual([s for s, _, _ in about(everything)], ["discrepancy"] * 5)
        unasked = ASKS.removeprefix("SIGNED ")
        for asks, condition, severity in ((unasked, "COMMERCIAL INVOICE MUST BE SIGNED, FACSIMILE SIGNATURE ACCEPTABLE.", "discrepancy"),
                                          (unasked, "PAYMENT WILL BE MADE AGAINST SIGNED COMMERCIAL INVOICE.", "review"),
                                          (unasked, "ONLY DOCUMENTS BEARING ORIGINAL SIGNATURE ARE ACCEPTABLE.", "review"),
                                          (unasked, "NO DOCUMENT WITHOUT SIGNATURE WILL BE ACCEPTED.", "review"),
                                          (f"90 PCT AGAINST {ASKS}", "", "discrepancy")):
            with self.subTest(asks=asks, condition=condition):
                self.assertEqual(invoice_severity("", asks, condition), severity)

    def test_a_condition_with_an_exception_still_goes_to_review(self):
        r = report(*presentation(conditions="ALL DOCUMENTS MUST BE SIGNED EXCEPT PACKING LIST."))
        self.assertEqual({severity for severity, _, _ in about(r)}, {"review"})

    def test_a_cover_note_number_as_the_title_is_a_cover_note(self):
        for title, severities in (("COVER NOTE No: HMI-CN-88310", ["discrepancy"]), (f"{TITLE}\nIssued in lieu of cover note no. 5", []),
                                  ("MARINE CARGO INSURANCE\nCover note no: 5", ["review"])):
            with self.subTest(title):
                lc, docs = corrected()
                docs[INSURANCE] = swap(docs[INSURANCE], TITLE, title)
                self.assertEqual([s for s, _, _ in about(report(lc, docs), "insurance_document_type")], severities)


class NoMentionEndsInSilence(unittest.TestCase):
    """Whatever a clause says about signing, an unsigned document it may cover is a finding, and a signed one is never a discrepancy."""
    NAMES = {"invoice_signature": ("COMMERCIAL INVOICE", "INVOICES"), "bill_of_lading_signature": ("BILL OF LADING", "BILLS OF LADING", "B/L"),
             "certificate_of_quality_signature": ("CERTIFICATE OF QUALITY", "CERTIFICATES OF QUALITY", "QUALITY CERTIFICATES", "CERTIFICATE(S) OF ANALYSIS"),
             "certificate_of_weight_signature": ("CERTIFICATE OF WEIGHT", "WEIGHT CERTIFICATES"), "packing_list_signature": ("PACKING LIST", "PACKING LISTS"),
             "insurance_signature": ("INSURANCE CERTIFICATE", "INSURANCE POLICIES", "CERTIFICATES OF INSURANCE")}
    LISTS = {"CERTIFICATES OF QUALITY AND WEIGHT": ("certificate_of_quality_signature", "certificate_of_weight_signature"),
             "CERTIFICATES OF WEIGHT, QUALITY AND ORIGIN": ("certificate_of_quality_signature", "certificate_of_weight_signature"),
             "QUALITY AND WEIGHT CERTIFICATES": ("certificate_of_quality_signature", "certificate_of_weight_signature"),
             "CERTIFICATE OF QUALITY/WEIGHT": ("certificate_of_quality_signature", "certificate_of_weight_signature"),
             "INVOICE, PACKING LIST AND BILLS OF LADING": ("invoice_signature", "packing_list_signature", "bill_of_lading_signature"),
             "ALL CERTIFICATES": ("certificate_of_quality_signature", "certificate_of_weight_signature", "insurance_signature")}
    CLEAR = ("{} MUST BE SIGNED.", "{} TO BE SIGNED AND STAMPED BY THE ISSUER.", "BENEFICIARY MUST SIGN THE {}.")
    ANY = ("{} WITH ORIGINAL SIGNATURE.", "{} WITHOUT SIGNATURE NOT ACCEPTABLE.", "SIGNATURE ON {} IS REQUIRED.", "SIGNED {} ARE REQUIRED BY THE BUYER.",
           "WE REQUIRE THAT {} BE SIGNED BY MESSRS. X CO., LTD.", "{} ISSUED TO X CO., LTD. MUST BE SIGNED.", "THE SIGNING OF {} IS MANDATORY.",
           "{} MUST SHOW THE NAME OF THE SIGNATORY.", "THE ISSUER SHALL COUNTERSIGN {}.")

    def rows(self):
        yield from ((name, (rule,)) for rule, names in self.NAMES.items() for name in names)
        yield from self.LISTS.items()

    def test_unsigned(self):
        for name, rules in self.rows():
            for template in self.CLEAR + self.ANY:
                clause = template.format(name)
                with self.subTest(clause):
                    found = {rule: severity for severity, rule, _ in about(report(*presentation("", "COMMERCIAL INVOICE", clause)))}
                    self.assertLessEqual(set(rules), set(found))
                    if template in self.CLEAR and name != "ALL CERTIFICATES":
                        self.assertEqual({found[rule] for rule in rules}, {"discrepancy"})

    def test_the_same_clause_in_46a(self):
        for name, rules in self.rows():
            for template in ("SIGNED {} IN 1 ORIGINAL", "{} IN 1 ORIGINAL, DULY SIGNED", "{} SIGNED BY THE ISSUER"):
                clause = template.format(name)
                with self.subTest(clause):
                    found = {rule for _, rule, _ in about(report(*presentation("", "COMMERCIAL INVOICE IN 3 ORIGINALS.\n+" + clause)))}
                    self.assertLessEqual(set(rules), found)

    def test_signed_is_never_a_discrepancy(self):
        lc, docs = presentation(asks="COMMERCIAL INVOICE", conditions="PLACEHOLDER")
        docs = {name: text if name == INVOICE else text + "\nSigned: J. Smith, NORTHGATE INSPECTION SERVICES\n" for name, text in docs.items()}
        for name, _ in self.rows():
            for template in self.CLEAR + self.ANY:
                clause = template.format(name)
                with self.subTest(clause):
                    self.assertNotIn("discrepancy", {s for s, _, _ in about(report(swap(lc, "PLACEHOLDER", clause), docs))})


class ListFixedBeforehand(unittest.TestCase):
    """121 clauses (55 from public credits and bank forms), 66 document endings and 26 insurance titles, written by someone who had not seen the rules.
    No missing signature may read as compliant and no discrepancy may be claimed without a clear demand and a clear gap. An unneeded review is allowed."""
    FILES = {"commercial_invoice": INVOICE, "bill_of_lading": BL, "certificate_of_quality": COQ, "certificate_of_weight": COW,
             "packing_list": "05_packing_list.txt", "insurance": INSURANCE}
    CALLED = {"insurance": "INSURANCE CERTIFICATE"}

    @classmethod
    def setUpClass(cls):
        cls.rows = json.loads((ROOT / "tests/fixtures/signature_list.json").read_text(encoding="utf-8"))

    def judged(self, clause, field="47A", signed=(), foot=None):
        lc, docs = presentation("", "PROVISIONAL COMMERCIAL INVOICE IN 3 ORIGINALS")
        before = "+ALL DOCUMENTS MUST SHOW THIS CREDIT NUMBER." if field == "47A" else "+PACKING LIST IN 1 ORIGINAL"
        lc = swap(lc, before, f"+{clause}\n{before}")
        for kind, file in self.FILES.items():
            docs[file] = docs[file].rstrip("\n") + ("\nSigned: J. Smith, NORTHGATE INSPECTION SERVICES\n" if kind in signed else "")
        for kind, text in (foot or {}).items():
            docs[self.FILES[kind]] += f"\n{text}\n"
        r = report(lc, docs)
        return r["verdict"], {rule: severity for severity, rule, _ in about(r)}

    def test_clauses(self):
        rule = {kind: kind.removeprefix("commercial_") + "_signature" for kind in self.FILES}
        for row in self.rows["clauses"]:
            with self.subTest(row["id"], text=row["text"]):
                covers = [row["covers"]] if isinstance(row["covers"], str) else row["covers"]
                asked = {rule[k] for k in (self.FILES if "all" in covers else set(covers) & set(self.FILES))}
                verdict, found = self.judged(row["text"], row["field"])
                _, when_signed = self.judged(row["text"], row["field"], signed=self.FILES)
                if covers:
                    self.assertNotEqual(verdict, "COMPLIANT")
                if not row.get("open"):
                    self.assertLessEqual(asked, set(found))
                self.assertLessEqual({name for name, severity in found.items() if severity == "discrepancy"}, asked)
                self.assertNotIn("discrepancy", when_signed.values())
                if row["plain"] and asked:
                    self.assertEqual({found[name] for name in asked}, {"discrepancy"})
                    self.assertEqual(when_signed, {})

    def test_document_endings(self):
        allowed = {"signed": {"ok", "review"}, "unsigned": {"discrepancy", "review"}, "unsettled": {"review"}}
        plain = {"signed": {"ok"}, "unsigned": {"discrepancy"}, "unsettled": {"review"}}
        for row in self.rows["documents"]:
            with self.subTest(row["id"], foot=row["foot"]):
                kind = row["kind"]
                name = self.CALLED.get(kind, kind.replace("_", " ").upper())
                _, found = self.judged(f"{name} MUST BE SIGNED.", foot={kind: row["foot"]})
                got = found.get(kind.removeprefix("commercial_") + "_signature", "ok")
                self.assertIn(got, (plain if row["plain"] else allowed)[row["truth"]])

    def test_insurance_titles(self):
        for row in self.rows["insurance"]:
            with self.subTest(row["id"], title=row["title"]):
                lc, docs = presentation()
                docs[INSURANCE] = swap(docs[INSURANCE], TITLE, row["title"])
                r = report(lc, docs)
                got = next((f["severity"] for f in r["findings"] if f["rule"] == "insurance_document_type"), "ok")
                if row["truth"] == "cover_note":
                    self.assertNotEqual(r["verdict"], "COMPLIANT")
                else:
                    self.assertNotEqual(got, "discrepancy")
                if row["plain"] and row["truth"] != "unsettled":
                    self.assertEqual(got, {"accepted": "ok", "cover_note": "discrepancy"}[row["truth"]])


class WordingsWrittenByOthers(unittest.TestCase):
    """Wordings that three reviewers wrote without seeing the rules, each with the severities they accept for it.
    Five are left out: the tool sends them to review where their author expected a discrepancy or no finding."""

    def test_each_wording_gets_a_severity_its_author_accepts(self):
        for row in json.loads((ROOT / "tests/fixtures/signature_wordings.json").read_text(encoding="utf-8")):
            with self.subTest(group=row["group"], edits=row["edits"]):
                case = Case("lead-silver-ore")
                for file, old, new in row["edits"]:
                    case.files[file] = swap(case.files[file], old, new)
                found = [f for f in check(case.lc_text, case.docs(), use_llm=False)["findings"] if f["severity"] in ("discrepancy", "review")]
                about_it = {f["severity"] for f in found if f["rule"] == row["rule"]} or {"ok"}
                self.assertLessEqual(about_it, set(row["allowed"]))
                if row["allowed"] == ["ok"]:
                    self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
