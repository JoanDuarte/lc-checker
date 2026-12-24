"""Find a word about a signature in a text. This says that the word is there, never that something is signed.

The list is closed and documented in docs/engineering.md (Signature words). Change both together.
"""
import re
import unicodedata
from functools import lru_cache

EXACT = {"SIGN", "SIGNS", "SIGNER", "SIGNERS", "SIG", "SIGS", "SIGD", "SIGND", "SGND", "SGNED", "SGD"}
INSIDE = re.compile(r"SIGNED|SIGNING|SIGNAT|AUTOGRAPH|^SIGNA$|^(?:COUNTER|CO|PRE|HAND|E|DOCU)-?SIGNS?$")
ONE_ERROR = ("SIGNED", "SIGNING", "UNSIGNED")
TWO_ERRORS = ("SIGNATURE", "SIGNATURES", "SIGNATORY", "SIGNATORIES", "COUNTERSIGNED")
OTHER_WORDS = re.compile(r"^(?:RE|UN|NON|PRE|MIS|SUB)?(?:CONSIGN|ASSIGN|DESIGN|RESIGN)|^LIGATURE")
SPLIT = re.compile(r"(?<!CON)SIGN(?:ED|ATUR|ATOR)")
LOOKALIKES = str.maketrans("013456789|!$", "OIEASGTBGIIS")
WORD = re.compile(r"[^\W_]+(?:[|!$][^\W_]+)*")
SINGAPORE_DOLLARS = re.compile(r"\bSGD\s*\d[\d.,']*\d|\d[.,]\d\d\s*SGD\b", re.IGNORECASE)


def within(a, b, errors):
    """Is a at most this many typing errors from b? One error: a letter wrong, missing or extra, or two neighbours swapped."""
    if abs(len(a) - len(b)) > errors:
        return False
    before, row = [], list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        older, before, row = before, row, [i]
        for j, y in enumerate(b, 1):
            best = min(before[j] + 1, row[j - 1] + 1, before[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                best = min(best, older[j - 2] + 1)
            row.append(best)
    return row[-1] <= errors


@lru_cache(maxsize=20_000)
def is_signature_word(word):
    """word: capitals and digits, as printed."""
    letters = word.translate(LOOKALIKES)
    if OTHER_WORDS.search(letters):
        return False
    if word in EXACT or INSIDE.search(letters):
        return True
    if sum(c.isalpha() for c in word) < 3 or len(set("SIGN") & set(letters)) < 3:
        return False
    return any(within(letters, w, 1) for w in ONE_ERROR) or any(within(letters, w, 2) for w in TWO_ERRORS)


def find_signature_word(text):
    """Where the first one starts in text, or None. Also finds one broken by a space, a hyphen or a line end."""
    money = [m.span() for m in SINGAPORE_DOLLARS.finditer(text)]
    joined, places, hits = [], [], []
    previous = ""
    for m in WORD.finditer(text):
        word = "".join(c for c in unicodedata.normalize("NFKD", m[0]).upper() if not unicodedata.combining(c))
        letters = word.translate(LOOKALIKES)
        other = OTHER_WORDS.search(previous + letters if previous == "CON" else letters)  # "CON" + line end + "SIGNED"
        if not other and is_signature_word(word) and not any(a <= m.start() < b for a, b in money):
            hits.append(m.start())
            break
        joined.append("." if other else letters)
        places += [m.start()] * len(joined[-1])
        previous = letters
    if split := SPLIT.search("".join(joined)):
        hits.append(places[split.start()])
    return min(hits, default=None)


def signature_excerpt(text, limit):
    """At most this many characters of text around its first signature word, or None when it has none."""
    text = " ".join(text.split())
    at = find_signature_word(text)
    if at is None:
        return None
    start = 0 if len(text) <= limit else min(max(0, at - limit // 3), len(text) - limit)
    return ("…" if start else "") + text[start:start + limit] + ("…" if start + limit < len(text) else "")
