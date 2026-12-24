"""Fields 32B and 33B take the SWIFT form only: a decimal comma and no thousands separator."""
import json
import re
import unittest
from pathlib import Path

from lc_checker.api import handle
from lc_checker.mcp import respond

SAMPLES = Path(__file__).resolve().parent.parent / "examples"
FOLDER = SAMPLES / "lead-silver-ore"
LC = (FOLDER / "00_mt700.txt").read_text()
DOCS = [{"name": p.name, "content": p.read_text()} for p in sorted(FOLDER.glob("*.txt")) if "mt700" not in p.name]
DRAFT = (SAMPLES / "lead-silver-ore-draft" / "00_mt700_draft.txt").read_text()

# A thousands separator, another number format, or words: none of them is a SWIFT amount.
NOT_SWIFT = ("USD300,000", "USD300.000", "USD300,000.00", "USD300.000,00", "USD1,300,000", "USD1234,567", "USD300 000,00",
             "USD300'000,00", "USD300 MILLION", "USD300K", "KWD300,000", "USD300\nMILLION", "USD300\nmillion", "300000,00", "USD", "USD\n300\n000,00")


def with_32b(value, text=LC):
    return re.sub(r"(?m)^:32B:.*$", lambda _: ":32B:" + value, text)


def check(lc=LC, docs=DOCS, **kw):
    return handle("/api/check", {"lc": lc, "docs": docs, **kw}, use_llm=False)


def mt707(body):
    return f"BENEFICIARY RESPONSE: ACCEPTED\n:20:LC-SAMPLE-260914\n:26E:1\n{body}\n"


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


if __name__ == "__main__":
    unittest.main()
