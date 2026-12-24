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
OTHER_WORDS = re.compile(r"^(?:RE|UN|NON|PRE|MIS|SUB)?(?:CON|AS|DE|RE)SIGN(?!ATUR|ATOR(?:Y|IES))|^LIGATURES?$")
SPLIT = re.compile(r"SIGN(?:ED|ATURE|ATOR(?:Y|IES))")
LOOKALIKES = str.maketrans("013456789|!$", "OIEASGTBGIIS")
WORD = re.compile(r"[^\W_]+(?:[|!$][^\W_]+)*")
COPIES = r"(?:ORIGINAL|COP(?:Y|IES)|FOLD|SETS?)"
SINGAPORE_DOLLARS = re.compile(
    rf"\bSGD\s*\d[\d.,']*\d(?![\d.,'])(?!\s*{COPIES})|\bSGD\s*\d(?=\s*(?:PER|EACH|FOR|WILL)\b|\s*/|\W*$)"
    r"|(?:\d[.,]\d{2,3}|\b(?:OF|FEES?|CHARGES?|AMOUNT|PLUS|:)\s*\d{2,})\s*SGD\b(?!\s*(?:BY|AND|IN)\b)", re.IGNORECASE)


def within(a, b, errors):
    """Is a at most this many typing errors from b? One error: a letter wrong, missing or extra, or two neighbours swapped."""
    if abs(len(a) - len(b)) > errors:
        return False
    rows, seen = [list(range(len(b) + 1))], {}
    for i, x in enumerate(a, 1):
        row, match = [i], 0
        for j, y in enumerate(b, 1):
            best = min(rows[-1][j] + 1, row[-1] + 1, rows[-1][j - 1] + (x != y))
            if match and y in seen:
                best = min(best, rows[seen[y] - 1][match - 1] + (i - seen[y] - 1) + 1 + (j - match - 1))
            if x == y:
                match = j
            row.append(best)
        rows.append(row)
        seen[x] = i
    return rows[-1][-1] <= errors


@lru_cache(maxsize=20_000)
def is_signature_word(word):
    """word: capitals and digits, as printed."""
    letters = word.translate(LOOKALIKES)
    if OTHER_WORDS.search(letters):
        return False
    if word in EXACT or INSIDE.search(letters):
        return True
    if sum(c.isalpha() for c in word) < 3 or len(set("SIGN") & set(letters)) < 2:
        return False
    return any(within(letters, w, 1) for w in ONE_ERROR) or any(within(letters, w, 2) for w in TWO_ERRORS)


def find_signature_word(text):
    """Where the first one starts in text, or None. Also finds one broken by a space, a hyphen or a line end."""
    money = [m.span() for m in SINGAPORE_DOLLARS.finditer(text)]
    hits: list[int] = []
    starts: dict[int, tuple[str, int]] = {}  # where each printed word begins in the joined text: its letters, its place in text
    pieces, length, previous = [], 0, ""
    for m in WORD.finditer(text):
        word = "".join(c for c in unicodedata.normalize("NFKD", m[0]).upper() if not unicodedata.combining(c))
        letters = word.translate(LOOKALIKES)
        other = OTHER_WORDS.search(previous + letters if previous == "CON" else letters)  # "CON" + line end + "SIGNED"
        if not other and is_signature_word(word) and not any(a <= m.start() < b for a, b in money):
            hits.append(m.start())
            break
        starts[length] = (letters, m.start())
        pieces.append("." if other or (word.isdigit() and len(word) > 1) else letters)
        length += len(pieces[-1])
        previous = letters
    joined = "".join(pieces)
    for m in SPLIT.finditer(joined):
        # "CONSIG" + "NED" is consigned. "AS" + "SIG" + "NED" is signed: there the prefix is a word of its own.
        if any(joined.startswith(p, m.start() - len(p)) and (w := starts.get(m.start() - len(p))) and (p == "CON" or w[0] != p) for p in ("CON", "AS", "DE", "RE")):
            continue
        begin = m.start()
        while begin not in starts:
            begin -= 1
        hits.append(starts[begin][1])
        break
    return min(hits, default=None)


def signature_excerpt(text, limit):
    """At most this many characters of text around its first signature word, or None when it has none."""
    text = " ".join(text.split())
    at = find_signature_word(text)
    if at is None:
        return None
    start = 0 if len(text) <= limit else min(max(0, at - limit // 3), len(text) - limit)
    return ("…" if start else "") + text[start:start + limit] + ("…" if start + limit < len(text) else "")
