"""Clauses of 46A and 47A that mention a signature, and insurance cover notes (UCP 600 Art. 28(c))."""
import contextlib
import io
import json
import re
import tempfile
import time
import unittest
from itertools import islice, permutations
from pathlib import Path
from unittest import mock

from lc_checker import api, check
from lc_checker.__main__ import main
from lc_checker.mcp import respond
from lc_checker.signature_words import CLOSE_MAX, excerpt, signature_mentions, within
from tests.test_ai_read import ai, with_pdfs
from tests.test_rules import corrected

ROOT = Path(__file__).resolve().parent.parent
LIST = json.loads((ROOT / "tests/fixtures/signature_list.json").read_text(encoding="utf-8"))
FILES = {"commercial_invoice": "01_commercial_invoice.txt", "bill_of_lading": "02_bill_of_lading.txt", "certificate_of_quality": "03_certificate_of_quality.txt",
         "certificate_of_weight": "04_certificate_of_weight.txt", "packing_list": "05_packing_list.txt", "insurance": "06_insurance_certificate.txt"}
INVOICE, INSURANCE = FILES["commercial_invoice"], FILES["insurance"]
SIGNED_LINE = "Signed: for KESTREL RIDGE RESOURCES (PTY) LTD"
TITLE = "MARINE CARGO INSURANCE CERTIFICATE"


def swap(text, old, new):
    assert old in text, old
    return text.replace(old, new)


def presentation(*clauses, field="47A", foot=None):
    """A clean presentation whose credit mentions a signature only in the given clauses. foot replaces the last lines of a document."""
    lc, docs = corrected()
    docs[INVOICE] = swap(docs[INVOICE], SIGNED_LINE, "")
    before = {"46A": "+PACKING LIST IN 1 ORIGINAL", "47A": "+ALL DOCUMENTS MUST SHOW THIS CREDIT NUMBER."}[field]
    lc = swap(lc, before, "".join(f"+{c}\n" for c in clauses) + before)
    for kind, text in (foot or {}).items():
        docs[FILES[kind]] += f"\n{text}\n"
    return lc, docs


def report(lc, docs, **kw):
    return check(lc, list(docs.items()), use_llm=False, **kw)


def mentions(r):
    return [f for f in r["findings"] if f["rule"] == "signature_mention"]


class AMentionAlwaysAsksForAPerson(unittest.TestCase):
    def assertReview(self, r):
        self.assertEqual((r["verdict"], r["counts"]["discrepancy"]), ("REVIEW", 0), [f for f in r["findings"] if f["severity"] == "discrepancy"])
        self.assertTrue(mentions(r))

    def test_every_clause_of_the_list(self):
        """176 clauses written by people who had not seen the rules, 55 of them from public credits and bank forms. One only says CONSIGNED."""
        silent = []
        for field, text in LIST["clauses"]:
            with self.subTest(text):
                r = report(*presentation(text, field=field))
                if mentions(r):
                    self.assertNotEqual(r["verdict"], "COMPLIANT")
                    self.assertEqual({f["severity"] for f in mentions(r)}, {"review"})
                else:
                    silent.append(text)
        self.assertEqual(silent, ["FULL SET OF BILLS OF LADING CONSIGNED TO THE ORDER OF THE ISSUING BANK AND MARKED FREIGHT PREPAID."])

    def test_every_document_ending_of_the_list(self):
        for kind, foot in LIST["documents"]:
            with self.subTest(foot):
                self.assertReview(report(*presentation("ALL DOCUMENTS MUST BE SIGNED.", foot={kind: foot})))
                without = report(*presentation(foot={kind: foot}))
                self.assertEqual((without["verdict"], mentions(without)), ("COMPLIANT", []))

    def test_no_wording_says_that_a_document_is_signed_or_unsigned(self):
        for foot in (SIGNED_LINE, "Signature: ______", "UNSIGNED", ""):
            f = mentions(report(*presentation("COMMERCIAL INVOICE MUST BE SIGNED.", foot={"commercial_invoice": foot})))[0]
            own_words = f["found"].replace("COMMERCIAL INVOICE MUST BE SIGNED", "").replace(foot or "\0", "") + f["fix"]
            self.assertNotRegex(own_words.lower(), r"\b(un)?signed\b")

    def test_shipped_samples(self):
        for sample, passed in (("copper-fob-bulk", 19), ("lead-silver-ore", 16)):
            files = sorted((ROOT / "examples" / sample).glob("*.txt"))
            r = report(files[0].read_text(), {p.name: p.read_text() for p in files[1:]})
            self.assertEqual([f["document"] for f in mentions(r)], ["Commercial invoice"])
            self.assertEqual((r["counts"]["review"], r["counts"]["ok"]), (1, passed))

    def test_a_clause_an_accepted_amendment_adds(self):
        lc, docs = presentation()
        mt707 = ":20:LC-SAMPLE-260914\n:26E:1\n:30:261001\n:47B:/ADD/+PACKING LIST TO BE COUNTERSIGNED BY THE CARRIER.\nBENEFICIARY RESPONSE: ACCEPTED\n"
        self.assertEqual([f["document"] for f in mentions(report(lc, docs, amendments=[mt707]))], ["Packing list"])

    def test_a_field_that_appears_twice(self):
        lc, docs = presentation()
        self.assertReview(report(swap(lc, "\n:47A:", "\n:47A:+INVOICE TO BE SIGNED\n:47A:"), docs))

    def test_a_repeated_field_and_an_amendment(self):
        lc, docs = presentation()
        twice = swap(lc, "\n:47A:", "\n:47A:+INVOICE TO BE SIGNED\n:47A:")
        head, tail = ":20:LC-SAMPLE-260914\n:26E:1\n:30:261001\n", "\nBENEFICIARY RESPONSE: ACCEPTED\n"
        self.assertReview(report(twice, docs, amendments=[f"{head}:72Z:NO OTHER CHANGE{tail}"]))
        self.assertEqual(report(lc, docs, amendments=[f"{head}:72Z:NO OTHER CHANGE{tail}"])["verdict"], "COMPLIANT")
        for text in (":47B:+INVOICE TO BE SIGNED", ":47B:/ADD/+INVOICE TO BE SIGNED\n:47B:/ADD/+NO FAX COPIES", ":47A:/ADD/+INVOICE TO BE SIGNED"):
            with self.subTest(text):
                self.assertReview(report(lc, docs, amendments=[f"{head}{text}{tail}"]))
        rejected = f"{head}:47B:+INVOICE TO BE SIGNED\nBENEFICIARY RESPONSE: REJECTED\n"
        self.assertEqual(report(lc, docs, amendments=[rejected])["verdict"], "COMPLIANT")

    def test_an_amendment_under_the_tag_of_the_credit_changes_no_rule(self):
        lc, docs = presentation()
        lc = re.sub(r"(?ms)^:47A:.*?(?=^:71D:)", "", lc)
        docs[FILES["certificate_of_quality"]] = re.sub(r"(?m)^L/C No:.*\n", "", docs[FILES["certificate_of_quality"]])
        mt707 = (":20:LC-SAMPLE-260914\n:26E:1\n:30:261001\n:47A:/ADD/+ALL DOCUMENTS MUST SHOW THE CREDIT NUMBER AND DATE.\n+DISCREPANCY FEE OF USD 999.00{}\n"
                 "BENEFICIARY RESPONSE: ACCEPTED\n")
        r = report(lc, docs, amendments=[mt707.format("")])
        self.assertEqual((r["verdict"], r["cost"]["assumptions"]["discrepancy_fee"]), ("COMPLIANT", 100.0))
        self.assertReview(report(lc, docs, amendments=[mt707.format("\n+PACKING LIST TO BE SIGNED")]))

    def test_four_interfaces_agree(self):
        lc, docs = presentation("COMMERCIAL INVOICE MUST BE SIGNED.", foot={"commercial_invoice": "Signature: ________"})
        want = mentions(report(lc, docs))
        body = [{"name": n, "content": c} for n, c in docs.items()]
        self.assertEqual(mentions(api.handle("/api/check", {"lc": lc, "docs": body})), want)
        answer = respond({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                          "params": {"name": "check_presentation", "arguments": {"mt700": lc, "documents": body}}})
        self.assertEqual(mentions(json.loads(answer["result"]["content"][0]["text"])), want)
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as out:
            for n, c in {"00_mt700.txt": lc, **docs}.items():
                (Path(d) / n).write_text(c)
            main([d])
        self.assertIn(want[0]["found"], out.getvalue())
        self.assertIn("Verdict: REVIEW", out.getvalue())


class WhatTheReviewShows(unittest.TestCase):
    def shown(self, clause, field="47A", **kw):
        (f,) = mentions(report(*presentation(clause, field=field, **kw)))
        return f["document"], f["found"]

    def test_the_document_and_the_lines_on_it(self):
        document, found = self.shown("COMMERCIAL INVOICE MUST BE SIGNED.", foot={"commercial_invoice": "Our ref. 7\nSignature: ________"})
        self.assertEqual(document, "Commercial invoice")
        self.assertEqual(found, '47A mentions a signature: "COMMERCIAL INVOICE MUST BE SIGNED". '
                                'Lines with a signature word in the text of the commercial invoice: "Signature: ________".')

    def test_no_line_on_the_document(self):
        self.assertIn("No line in the text of the packing list has a signature word.", self.shown("PACKING LIST TO BE SIGNED")[1])

    def test_several_documents(self):
        self.assertEqual(self.shown("INVOICE AND PACKING LIST TO BE SIGNED")[0], "Commercial invoice, Packing list")
        document, found = self.shown("SIGNED PACKING LIST SHOWING THE B/L NUMBER", field="46A")
        self.assertEqual(document, "Packing list")
        self.assertIn("The clause also names: bill of lading.", found)

    def test_document_not_clear(self):
        for clause in ("ALL DOCUMENTS EXCEPT THE PACKING LIST MUST BE SIGNED", "BENEFICIARY'S SIGNED STATEMENT",
                       "BENEFICIARY'S SIGNED CERTIFICATE STATING THAT A COPY OF THE INVOICE WAS SENT", "SIGNED CERTIFICATE OF ORIGIN SHOWING THE INVOICE NUMBER", "EACH DOCUMENT MUST BEAR A SIGNATURE"):
            document, found = self.shown(clause)
            self.assertEqual(document, "Document not clear")
            self.assertIn(f'"{clause}"', found)
            self.assertIn("does not make clear which document", found)

    def test_document_that_was_not_presented(self):
        lc, docs = presentation("PACKING LIST TO BE SIGNED")
        del docs[FILES["packing_list"]]
        self.assertIn("The presentation has no packing list.", mentions(report(lc, docs))[0]["found"])

    def test_scan(self):
        lc, docs = presentation("COMMERCIAL INVOICE MUST BE SIGNED.")
        with ai(scan=True):
            self.assertIn("scan with no text to search", mentions(check(lc, with_pdfs(docs, INVOICE)))[0]["found"])

    def test_a_long_clause_shows_the_part_with_the_word(self):
        found = self.shown("COMMERCIAL INVOICE " + "SHOWING THE ORIGIN " * 60 + "AND SIGNED BY AN OFFICER " + "OF THE SELLER " * 60)[1]
        self.assertIn("AND SIGNED BY AN OFFICER", found)
        self.assertLess(len(found), 600)

    def test_many_clauses_end_in_a_count(self):
        found = mentions(report(*presentation(*(f"INVOICE {i} MUST BE SIGNED" for i in range(50)))))
        self.assertEqual((len(found), found[-1]["found"]), (21, "30 more clauses mention a signature."))


class SignatureWords(unittest.TestCase):
    """The closed list of docs/engineering.md (Signature words)."""

    def test_found(self):
        for text in ("SIGN", "SIGNS", "signed", "SIGNING", "UNSIGNED", "COUNTER-SIGNED", "CO-SIGNED", "HANDSIGNED", "E-SIGNED", "DOCUSIGN", "SIGNATURE(S)",
                     "SIGNATORIES", "UNDERSIGNED", "AUTOGRAPHED", "INVOICE SGD BY", "SGD 3 ORIGINALS", "AUTH. SIG.", "SIGND", "SGND", "SIGNAT.",
                     "DULYSIGNED", "ALLSIGNED", "AS SIGNED", "S I G N E D", "SIG-\nNED", "SIGNA\nTURE", "ARE S I G N E D", "5IGNED", "S1GNED", "SlGNED", "$IGNED",
                     "SIGNE0", "51GNATVRE", "S!GNATURE", "SINGED", "SIGEND", "SIGNTAURE", "SIGNITURE", "SIGANTURES", "ＳＩＧＮＥＤ", "SIG\u00adNED", "CONSIGNED AND SIGNED",
                     "SICMATURE", "SG0INATURE", "SNIATURE", "SILICON S I G N E D", "NO. 4711 SGD BY SELLER", "SGD 10 COPIES", "OF 3 SGD",
                     "SGD 15 DECEMBER 2026 BY MASTER", "50,000 SGD IN CASH", "CHARGES OF SGD 80.00", "SGD80", "150SGD", "B/L SGD15DEC2026", "FEE SGD50K",
                     "SGD150PER SET", "SGD2M", "SGD15TH DECEMBER"):
            with self.subTest(text):
                self.assertTrue(signature_mentions([f"INVOICE {text} IN 3 COPIES"]))

    def test_one_typing_error_in_the_main_words(self):
        for word in ("SIGNED", "UNSIGNED", "SIGNATURE", "SIGNATURES", "SIGNATORY"):
            for i in range(len(word)):
                for typo in (word[:i] + word[i + 1:], word[:i] + word[i + 1:i + 2] + word[i] + word[i + 2:], *(word[:i] + c + word[i + k:] for c in "AEOX01" for k in (0, 1))):
                    self.assertTrue(signature_mentions([typo]), typo)

    def test_other_words(self):
        for text in ("CONSIGNED TO ORDER", "CON\nSIGNED TO ORDER", "CONSIG-\nNED", "CONSIGNEE", "ASSIGNED", "ASSIG\nNED", "UNASSIGNED", "DESIGNED", "DESIGNATED", "RESIGNED", "AT SIGHT", "SIGHTED", "SIGNIFICANT",
                     "SIGNAL", "ALIGNED", "SINGLE", "MV ENSIGN", "HS CODE 516", "BAGS 16 NATURAL RUBBER", "S16 NATURAL", "STAMPED", "EXECUTED", "INITIALLED", "FIRMADO",
                     "SGDBY MASTER", "INVOICESGD"):
            with self.subTest(text):
                self.assertEqual(signature_mentions([text]), [])

    def test_the_first_place_in_each_text(self):
        texts = ["PACKING LIST", "TO BE SIGNED AND SIGNED", "CON", "SIGNED", "SIG", "NED", "Se\u0301 SIGNED"]
        self.assertEqual(signature_mentions(texts), [(1, texts[1], 6), (3, "SIGNED", 0), (4, "SIG", 0), (6, "Se SIGNED", 3)])
        self.assertEqual(signature_mentions([]), [])

    def test_excerpt(self):
        self.assertEqual(excerpt("TO BE SIGNED", 6, 50), "TO BE SIGNED")
        self.assertEqual(excerpt("A" * 50 + "SIGNED" + "B" * 50, 50, 30), "…" + "A" * 10 + "SIGNED" + "B" * 14 + "…")

    def test_long_texts_are_read_in_linear_time(self):
        n = 20_000
        for text in ("SIGNED " * n, "S " * n, "SGD 10 " * n, "SIGNED" * n, "S" + " " * n, "S I G N " * n, "SGD 1" * n, "1" * n, "\n" * n, "TO \n" * n, " ".join(f"PACK{i:X}AGE" for i in range(n)), "+QUIET\n" * n, " ".join(map("".join, islice(permutations("SIGNATURE"), 0, 360_000, 18))), "CON " * n, "CONSIGNED " * n, " ".join(f"SIGNA{i}X" for i in range(n)), "SIGHT DRAFT " * n, "COVER NOTE " * n,
                     "NO " * n + "COVER NOTE", "INSURANCE (" * n, "SIGNED\n+" * n, "SIGNED\n" * n, "INVOICE " * n + "SIGNED"):
            for place in ("46A", "47A", "document"):
                with self.subTest(text=text[:20], place=place):
                    lc, docs = presentation()
                    if place == "document":
                        docs[INSURANCE] = text + "\n" + docs[INSURANCE]
                    else:
                        lc = swap(lc, f"\n:{place}:", f"\n:{place}:+{text}\n")
                    t = time.process_time()
                    report(lc, docs)
                    self.assertLess(time.process_time() - t, 3)

    def assertFast(self, lc, files, limit=3):
        t = time.process_time()
        r = check(lc, files, use_llm=False)
        self.assertLess(time.process_time() - t, limit)
        return r

    def test_thousands_of_documents_are_read_in_linear_time(self):
        """A cost that grows with the square of the number of documents, or with documents times clauses, takes minutes here."""
        n = 8_000
        asked = "+INVOICE, INSURANCE AND PACKING LIST TO BE SIGNED\n"
        for text in ("INVOICE", "INVOICE\nSIGNED", "INSURANCE\nCOVER NOTE", "INSURANCE\nREPLACES COVER NOTE", "COVER NOTE\nASSURED"):
            for extra in (asked, "+COVER NOTE\n" * n, "+QUIET X\n" * n, "+INSURANCE COVER NOTE " + "A " * n + "\n", "+SIGNED INSURANCE COVER NOTE\n" * n):
                with self.subTest(text=text, clauses=extra[:20]):
                    lc, docs = presentation()
                    r = self.assertFast(swap(lc, "\n:47A:", f"\n:47A:{extra}"), [*docs.items(), *[("a", text)] * n])
                    if "SIGNED" in extra:
                        self.assertTrue(mentions(r))

    def test_the_cap_on_compared_words_is_for_the_whole_request(self):
        close = iter("".join(p) for p in permutations("SIGNATUREX", 9))
        words = [" ".join(islice(close, 2_000)) for _ in range(150)]
        lc, docs = presentation("INVOICE TO BE SIGNED")
        files = [*docs.items(), *(("a", f"INVOICE {w}") for w in words[2:])]
        with mock.patch("lc_checker.signature_words.within", side_effect=within) as compare:
            r = check(lc, files, use_llm=False, amendments=[f":20:LC-SAMPLE-260914\n:26E:1\n:47B:/ADD/+{words[0]}\nBENEFICIARY RESPONSE: PENDING\n"])
        self.assertLessEqual(len({c.args[0] for c in compare.call_args_list}), CLOSE_MAX)
        self.assertTrue(mentions(r))
        self.assertNotEqual(r["amendments"]["if_pending_accepted"]["verdict"], "COMPLIANT")

    def test_over_the_cap_a_person_looks(self):
        """No word here is on the list, but nobody compared them."""
        far = [w for w in map("".join, islice(permutations("SIGNATURE"), 0, 360_000, 40)) if not signature_mentions([w])]
        self.assertGreater(len(far), CLOSE_MAX)
        few, many = far[:CLOSE_MAX - 100], far  # the credit has a few close words of its own
        for before in ("", "CON "):
            for words, verdict in ((few, "COMPLIANT"), (many, "REVIEW")):
                with self.subTest(words=len(words), before=before):
                    self.assertEqual(report(*presentation(" X ".join(before + w for w in words)))["verdict"], verdict)


class CoverNote(unittest.TestCase):
    def insured(self, title, *conditions, body=""):
        lc, docs = presentation(*conditions)
        docs[INSURANCE] = swap(docs[INSURANCE], TITLE, title) + body
        return report(lc, docs)

    def types(self, *args, **kw):
        return [f["severity"] for f in self.insured(*args, **kw)["findings"] if f["rule"] == "insurance_document_type"]

    def test_in_the_title(self):
        r = self.insured("MARINE CARGO INSURANCE COVER NOTE")
        (bad,) = [f for f in r["findings"] if f["severity"] == "discrepancy"]
        self.assertEqual((bad["rule"], bad["document"], bad["reference"]), ("insurance_document_type", "Insurance certificate", "UCP 600 Art. 28(c); 46A"))
        self.assertIn("MARINE CARGO INSURANCE COVER NOTE", bad["found"])
        self.assertEqual((bad["remedy"]["who"], bad["remedy"]["days"], bad["remedy"]["cost"]), ("insurer", 2, 60.0))
        for title in ("MARINE COVER NOTE", "COVER NOTE NO. 5", "COVERNOTE", "Cover note No.: 5\nCertificate No: HMI-1", "INSURANCE COVER NOTE No. 5 (certificate to follow)",
                      "HARBOURLINE MARINE INSURANCE\nTEMPORARY COVER NOTE\nPending issue of the policy"):
            with self.subTest(title):
                self.assertEqual(self.types(title), ["discrepancy"])

    def test_anywhere_else(self):
        for title in ("INSURANCE COVER NOTE / CERTIFICATE", "HARBOURLINE MARINE INSURANCE\nDocument type: COVER NOTE", f"{TITLE}\nReplaces cover note no. 5",
                      f"{TITLE}\nCOVER NOTE NO. 5", "MARINE INSURANCE\nThis cover note is evidence of insurance"):
            with self.subTest(title):
                self.assertEqual(self.types(title), ["review"])
        self.assertEqual(self.types(TITLE, body="Issued in lieu of cover note 5.\n"), ["review"])

    def test_every_title_of_the_list(self):
        for title, truth in LIST["insurance"]:
            with self.subTest(title):
                r = self.insured(title)
                if truth == "cover_note":
                    self.assertNotEqual(r["verdict"], "COMPLIANT")
                else:
                    self.assertEqual(r["counts"]["discrepancy"], 0)

    def test_no_cover_note(self):
        for title in (TITLE, "MARINE INSURANCE POLICY", "DECLARATION UNDER INSURANCE OPEN COVER"):
            self.assertEqual(self.types(title), [], title)

    def test_credit_that_mentions_cover_notes(self):
        note = "MARINE CARGO INSURANCE COVER NOTE"
        self.assertEqual(self.types(note, "INSURANCE COVER NOTES ARE ACCEPTABLE"), ["review"])
        for excluded in ("COVER NOTES ARE NOT ACCEPTABLE", "BROKER'S COVER NOTE WILL NOT BE ACCEPTED", "NO COVER NOTES ACCEPTED", "COVER NOTES UNACCEPTABLE"):
            self.assertEqual(self.types(note, excluded), ["discrepancy"], excluded)

    def test_a_covering_letter_called_cover_note_is_not_insurance(self):
        lc, docs = presentation()
        docs["09_note.txt"] = "COVER NOTE\nTo the bank\nJohannesburg\nDear Sirs, we enclose the invoice, the bill of lading and the insurance certificate.\n"
        self.assertEqual(report(lc, docs)["verdict"], "COMPLIANT")

    def test_a_letter_that_lists_the_insurance_certificate_is_not_insurance(self):
        for letter in ("COVER NOTE\nTo: ZETA FICTIONAL BANK\nRef: LC\nPlease find attached the invoice and the insurance certificate.\n",
                       "COVER NOTE\nZETA FICTIONAL BANK\nLC\nInvoice, bill of lading, insurance certificate\n"):
            lc, docs = presentation()
            self.assertEqual(report(lc, {**docs, "09_note.txt": letter})["verdict"], "COMPLIANT")

    def test_scan_is_not_checked_and_keeps_the_line_that_passed(self):
        lc, docs = presentation()
        with ai(scan=True):
            r = check(lc, with_pdfs(docs, INSURANCE))
        self.assertEqual([(f["rule"], f["severity"]) for f in r["findings"] if f["document"] == "Insurance certificate" and f["rule"].startswith("insurance")],
                         [("insurance_document_type", "not_checked"), ("insurance", "ok")])


if __name__ == "__main__":
    unittest.main()
