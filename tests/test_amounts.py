"""How amounts are read: SWIFT fields take a decimal comma only, documents take any notation with one possible reading."""
import itertools
import json
import re
import unittest
from pathlib import Path

from lc_checker.api import handle
from lc_checker.mcp import respond
from lc_checker.parse import parse_mt700

SAMPLES = Path(__file__).resolve().parent.parent / "examples"
FOLDER = SAMPLES / "lead-silver-ore"
LC = (FOLDER / "00_mt700.txt").read_text()
DOCS = [{"name": p.name, "content": p.read_text()} for p in sorted(FOLDER.glob("*.txt")) if "mt700" not in p.name]
DRAFT = (SAMPLES / "lead-silver-ore-draft" / "00_mt700_draft.txt").read_text()
CONTRACT = (SAMPLES / "lead-silver-ore-draft" / "contract.txt").read_text()

# A thousands separator, another number format, or words: none of them is a SWIFT amount.
NOT_SWIFT = ("USD300,000", "USD300.000", "USD300,000.00", "USD300.000,00", "USD1,300,000", "USD1234,567", "USD300 000,00",
             "USD300'000,00", "USD300 MILLION", "USD300K", "KWD300,000", "USD300\nMILLION", "USD300\nmillion", "300000,00", "USD", "USD\n300\n000,00")


def with_32b(value, text=LC):
    return re.sub(r"(?m)^:32B:.*$", lambda _: ":32B:" + value, text)


def with_line(label, value):
    """The sample documents with every 'label: ...' line changed."""
    docs = [dict(d, content=re.sub(rf"(?m)^({re.escape(label)}:).*$", lambda m: f"{m[1]} {value}", d["content"])) for d in DOCS]
    assert docs != DOCS, label
    return docs


def check(lc=LC, docs=DOCS, **kw):
    return handle("/api/check", {"lc": lc, "docs": docs, **kw}, use_llm=False)


def mt707(body):
    return f"BENEFICIARY RESPONSE: ACCEPTED\n:20:LC-SAMPLE-260914\n:26E:1\n{body}\n"


def found(report, rule):
    return [(f["severity"], f["found"]) for f in report["findings"] if f["rule"] == rule]


class SwiftAmount(unittest.TestCase):
    def test_a_decimal_comma_is_read(self):
        for value, amount in (("USD300000,00", "300000.0"), ("USD300000,", "300000.0"), ("USD300000,5", "300000.5"), ("USD 300000,00", "300000.0"),
                              ("USD300000", "300000.0"), ("USD300000.00", "300000.0"), ("JPY300000,", "300000.0"),
                              ("KWD1234,567", "1234.567"), ("KWD0,500", "0.5"), ("KWD300,", "300.0")):
            with self.subTest(value=value):
                self.assertEqual(check(with_32b(value))["lc"]["amount"], amount)

    def test_anything_else_is_refused_with_the_field_the_value_and_the_format(self):
        for value in NOT_SWIFT:
            bodies = {"32B": ("/api/check", {"lc": with_32b(value), "docs": DOCS}),
                      "32B draft": ("/api/review", {"draft": with_32b(value, DRAFT)}),
                      "32B amendment": ("/api/check", {"lc": LC, "docs": DOCS, "amendments": [mt707(":32B:" + value)]}),
                      "33B amendment": ("/api/check", {"lc": LC, "docs": DOCS, "amendments": [mt707(":33B:" + value)]})}
            for where, (path, body) in bodies.items():
                with self.subTest(value=value, where=where):
                    with self.assertRaises(ValueError) as e:
                        handle(path, body, use_llm=False)
                    message = str(e.exception)
                    self.assertIn(f"bad {where[:3]} amount {value!r}", message)
                    self.assertIn("USD300000,00", message)

    def test_an_ai_client_sees_the_message(self):
        reply = respond({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                         "params": {"name": "review_lc_draft", "arguments": {"mt700": with_32b("USD300,000", DRAFT)}}})
        self.assertTrue(reply["result"]["isError"])
        self.assertIn("bad 32B amount 'USD300,000'", json.dumps(reply))


class DocumentAmount(unittest.TestCase):
    def test_every_notation_with_one_reading_gives_the_same_report(self):
        want = check(docs=with_line("Amount payable", "USD 281,830.68"))
        self.assertEqual(found(want, "amount")[0][0], "ok")
        for value in ("USD 281830.68", "USD 281830,68", "USD 281.830,68", "USD 281'830.68", "USD 281 830,68", "USD 281\u2009830.68", "USD 281\uff0c830.68",
                      "USD 281,830.68.", "USD 2,81,830.68", "281,830.68 USD", "USD 281,830. 68", "USD 281,830 .68", "USD 281,830 . 68", "USD 281 , 830.68", "USD 281 ,830.68",
                      "USD 281 , 830 . 68 (90% of gross provisional value)", "USD 281,830.68 , 100% payable at sight", "USD 281,830.68, 100% payable at sight", "USD 281,830.68 (= 90% of gross provisional value)",
                      "USD 281,830.68 @ 90%", "281,830.68 (after deducting USD 500.00 bank charges)", "USD 281,830.68 due 30.11.2026"):
            with self.subTest(value=value):
                got = check(docs=with_line("Amount payable", value))
                self.assertEqual((got["findings"], got["cost"]), (want["findings"], want["cost"]))

    def test_a_thousands_comma_is_not_a_decimal(self):
        self.assertIn("USD 400,000.00 exceeds", found(check(docs=with_line("Amount payable", "USD 400,000")), "amount")[0][1])

    def test_an_unclear_amount_goes_to_a_person(self):
        for value in ("USD 281.830", "USD 1234,567", "USD 281,8306.8", "USD 1.5 million", "USD 1.5MM", "1.5 Mio. USD", "1.5 M. USD", "3 lacs", "USD 300,000. 90 days", "USD 281K.", "KWD 281,830",
                      "USD 281,830,68", "USD.50", "Rs.281830", "USD 281, 830.68", "USD 281 , 830.68 payable at sight", "USD 281,830 , 100% payable", "USD 1234, 567.89", "USD ,50", "USD 281 83", "USD 281_830", "9" * 400):
            with self.subTest(value=value[:40]):
                report = check(docs=with_line("Amount payable", value))
                (severity, text), = found(report, "unreadable_number")
                self.assertEqual(severity, "review")
                self.assertIn(value.strip()[:80], text)
                (severity, text), = found(report, "amount")
                self.assertEqual(severity, "not_checked")
                self.assertNotIn("No amount", text)
                self.assertEqual(found(report, "provisional_invoice"), [])

    def test_a_comma_in_a_three_decimal_currency_is_unclear_wherever_the_currency_is_named(self):
        docs = with_line("Amount payable", "281,830")
        self.assertEqual(found(check(docs=docs), "unreadable_number"), [])
        for lc, content in ((with_32b("KWD1300000,"), lambda t: re.sub(r"(?m)^Currency:.*\n", "", t)),
                            (LC, lambda t: re.sub(r"(?m)^Currency:.*$", "Currency: Kuwaiti Dinars", t))):
            report = check(lc, [dict(d, content=content(d["content"])) for d in docs])
            self.assertIn("review", [s for s, text in found(report, "unreadable_number") if "281,830" in text])
        self.assertEqual(found(check(docs=with_line("Amount payable", "USD 281,830 FROM RSA")), "unreadable_number"), [])

    def test_an_unclear_weight_is_not_reported_as_agreeing(self):
        report = check(docs=with_line("Gross weight (kg)", "1308,000"))
        self.assertTrue(found(report, "unreadable_number"))
        self.assertNotIn("ok", [s for s, _ in found(report, "consistency")])

    def test_insurance_is_not_priced_on_an_unclear_invoice_value(self):
        report = check(docs=with_line("Gross provisional value", "USD 313.145"))
        self.assertEqual([s for s, _ in found(report, "insurance_amount")], ["not_checked"])

    def test_weights_keep_three_decimals(self):
        for value in ("124.65 WMT", "124.650 M.T.", "124.650 M/T", "124. 65 WMT", "124.650 M TONS", "124.650 WMT (118.168 DMT)"):
            with self.subTest(value=value):
                report = check(docs=with_line("Net wet weight", value))
                self.assertEqual((found(report, "quantity")[0][0], found(report, "unreadable_number")), ("ok", []))

    def test_no_space_around_a_separator_gives_another_number(self):
        lines = {"Amount payable": ("USD 281,830.68", "USD 281.830,68"), "Insured amount": ("USD 344,459.72",), "Provisional price": ("USD 2,650.00 per DMT",),
                 "Net wet weight": ("124.600 WMT",), "Gross weight (kg)": ("124,900",)}
        for label, values in lines.items():
            for value in values:
                want = check(docs=with_line(label, value))["findings"]
                for end, before, after in itertools.product(("", ".", " (90% of gross)", " payable at sight", ", 100% payable", " , 100 PCT payable"), ("", " ", "\u00a0"), ("", " ", "\u2009")):
                    for marks in ("[.,]", "[.]", "[,]"):
                        text = re.sub(rf"(?<=\d)({marks})(?=\d)", rf"{before}\1{after}", value) + end
                        with self.subTest(label=label, text=text):
                            report = check(docs=with_line(label, text))
                            self.assertTrue(found(report, "unreadable_number") or report["findings"] == want)

    def test_no_number_problem_adds_no_finding(self):
        self.assertEqual(found(check(), "unreadable_number"), [])


class CreditAndContractText(unittest.TestCase):
    def test_discrepancy_fee(self):
        def lc(fee):
            text = re.sub(r"DISCREPANCY FEE OF USD [\d.]+", "DISCREPANCY FEE OF " + fee, LC)
            self.assertIn(fee, text)
            return text
        for fee in ("USD 175.00", "USD 175,00", "USD175,"):
            with self.subTest(fee=fee):
                self.assertEqual(check(lc(fee))["cost"]["assumptions"]["discrepancy_fee"], 175.0)
        self.assertEqual(check(lc("USD 1 500.00"))["cost"]["assumptions"]["discrepancy_fee"], 1500.0)
        self.assertEqual(check(lc("USD 175.00 PLUS CABLE CHARGES OF USD 25.00"))["cost"]["assumptions"]["discrepancy_fee"], 175.0)
        for fee in ("USD 175.000", "KWD 50,000", "USD 1.5K", "USD 1 , 500.00"):
            with self.subTest(fee=fee), self.assertRaisesRegex(ValueError, f"bad 47A discrepancy fee '{fee}"):
                check(lc(fee))

    def test_contract_price(self):
        def risks(price):
            text = CONTRACT.replace("USD 2,650.00", price)
            self.assertIn(price, text)
            return handle("/api/review", {"draft": DRAFT, "contract": text})["risks"]
        want = risks("USD 2,650.00")
        self.assertIn("D4 contract-amount", [r["id"] for r in want])
        for price in ("USD 2,650. 00", "USD 2 , 650.00", "USD 2650,00", "USD 2.650,00", "USD 2,650", "2,650.00"):
            with self.subTest(price=price):
                self.assertEqual(risks(price), want)
        self.assertEqual(risks("USD 2,650.00 WMT CIF Shanghai (Incoterms 2020), "), want)
        with self.assertRaisesRegex(ValueError, "bad contract provisional price 'USD 2.650 per"):
            risks("USD 2.650")

    def test_goods_quantity(self):
        self.assertEqual(found(check(LC.replace("125 WMT", "125,00 WMT")), "quantity"), found(check(), "quantity"))
        with self.assertRaisesRegex(ValueError, "bad 45A quantity '1234,567'"):
            check(LC.replace("125 WMT", "1234,567 WMT"))
        self.assertEqual(parse_mt700(LC.replace("125 WMT", "124.650 WMT"))["quantity"], 124.65)

    def test_tolerance(self):
        for text, shown in (("2.5 PCT", "+/-2.5%"), ("10.00%", "+/-10%"), ("10 (TEN) PCT", "+/-10%"), ("10. PCT", "+/-10%"), ("5 PER CENT", "+/-5%")):
            with self.subTest(text=text):
                lc = LC.replace("125 WMT +/- 10 PCT", "125 WMT +/- " + text)
                self.assertNotEqual(lc, LC)
                self.assertIn(shown, found(check(lc), "quantity")[0][1])

    def test_a_tolerance_is_never_taken_from_the_grade_line(self):
        old = "125 WMT +/- 10 PCT"
        self.assertEqual(parse_mt700(LC.replace(old, "125 WMT +/- .5 PCT"))["quantity_tol"], 0.005)
        self.assertEqual(parse_mt700(LC.replace(old, "125 WMT. 10 PCT MORE OR LESS"))["quantity_tol"], 0.1)
        for text in ("2 .5 PCT", "2. 5 PCT", "2 , 5 PCT", "2\u00bd PCT", "TEN PCT", "5 MT"):
            for where in ("45A", "contract"):
                with self.subTest(text=text, where=where), self.assertRaisesRegex(ValueError, f"bad {where} quantity tolerance"):
                    if where == "45A":
                        check(LC.replace(old, "125 WMT +/- " + text))
                    else:
                        handle("/api/review", {"draft": DRAFT, "contract": CONTRACT.replace(old, "125 WMT +/- " + text + ", PB 60 PCT MIN")})

    def test_a_space_between_thousands(self):
        def quantity(text):
            return found(check(LC.replace("QUANTITY: 125 WMT", text)), "quantity")
        self.assertEqual(quantity("QUANTITY: 10 500 WMT"), quantity("QUANTITY: 10,500 WMT"))
        self.assertEqual(quantity("HS CODE 2607, 125 WMT"), quantity("QUANTITY: 125 WMT"))
        self.assertEqual(parse_mt700(LC.replace("125 WMT", ".500 WMT"))["quantity"], 0.5)
        for text in ("10, 000 WMT", "10. 000 WMT", "10 ,000 WMT", "10 , 000 WMT", "10,\n000 WMT"):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "bad 45A quantity '10"):
                quantity("QUANTITY: " + text)
        self.assertEqual(quantity("HS CODE 2607\n125 WMT"), quantity("QUANTITY: 125 WMT"))
        with self.assertRaisesRegex(ValueError, "bad 45A quantity '2 125'"):
            quantity("LOT 2 125 WMT")

        def risks(text):
            return [r["id"] for r in handle("/api/review", {"draft": DRAFT, "contract": CONTRACT.replace("125 WMT", text)})["risks"]]
        for text in ("10 000 WMT", "10\u2009000 WMT"):
            self.assertEqual(risks(text), risks("10,000 WMT"))
        self.assertIn("D3 contract-quantity", risks("10 000 WMT"))


if __name__ == "__main__":
    unittest.main()
