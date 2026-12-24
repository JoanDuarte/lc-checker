"""Find a word about a signature in a text. This says that the word is there, never that something is signed.

The list is closed and documented in docs/engineering.md (Signature words). Change both together.
"""
import re
import unicodedata
from bisect import bisect
from itertools import accumulate

EXACT = {"SIGN", "SIGNS", "SIGNER", "SIGNERS", "SIG", "SIGS", "SIGD", "SIGND", "SGND", "SGNED"}
INSIDE = re.compile(r"SIGNED|SIGNING|SIGNAT|AUTOGRAPH|^SIGNA$|^(?:COUNTER|CO|PRE|HAND|E|DOCU)-?SIGNS?$")
ERRORS = {"SIGNED": 1, "SIGNING": 1, "UNSIGNED": 1, "SIGNATURE": 2, "SIGNATURES": 2, "SIGNATORY": 2, "SIGNATORIES": 2, "COUNTERSIGNED": 2}
NEAR = {length: [(w, frozenset(w), n) for w, n in ERRORS.items() if abs(length - len(w)) <= n] for length in range(5, 16)}
OTHER_WORDS = re.compile(r"^(?:RE|UN|NON|PRE|MIS|SUB)?(?:CON|AS|DE|RE)SIGN(?!ATUR|ATOR(?:Y|IES))|^LIGATURES?$")
CLOSE_MAX = 5_000
GAP = r"[\W_]*"  # what may stand between the letters of a broken word
SPLIT = re.compile("|".join(GAP.join(w) for w in ("SIGNED", "SIGNATURE", "SIGNATORY", "SIGNATORIES")))
LOOKALIKES = str.maketrans("013456789|!$", "OIEASGTBGIIS")
WORD = re.compile(r"[^\W_]+(?:[|!$][^\W_]+)*")
SGD = re.compile(r"^\d*SGD(?:\d.*)?$")  # also Singapore dollars: a text rule cannot tell them apart, so a person looks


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


def near(word):
    """The listed words this one could be with a few errors, by its letters alone: one error loses at most one of them."""
    letters = set(word.translate(LOOKALIKES))
    return [w for w, needed, n in NEAR.get(len(word), ()) if len(needed & letters) >= len(needed) - n]


def signature_words(words, compared):
    """(which of these words, in capitals, are on the list, was the cap hit?). compared keeps the answer for each close word
    of one request, so that CLOSE_MAX holds for all its texts together."""
    found, close = set(), []
    for word in words:
        letters = word.translate(LOOKALIKES)
        if OTHER_WORDS.search(letters):
            continue
        if word in EXACT or SGD.search(word) or INSIDE.search(letters):
            found.add(word)
        elif near(word) and sum(c.isalpha() for c in word) >= 3:
            close.append(word)
    new = [word for word in close if word not in compared]
    capped = len(compared) + len(new) > CLOSE_MAX  # no presentation has so many: they all count, so a person looks
    if not capped:
        compared.update((word, any(within(word.translate(LOOKALIKES), w, ERRORS[w]) for w in near(word))) for word in new)
    return found.union(word for word in close if compared.get(word, True)), capped


def capitals(text):
    """The same text in plain capitals, one for one, so that a place in it is a place in text."""
    if text.isascii():
        return text.upper()
    plain = {}
    for c in set(text):
        letters = [x for x in unicodedata.normalize("NFKD", c).upper() if x.isalnum()]
        plain[ord(c)] = letters[0] if letters else c
    return text.translate(plain)


def is_broken_word(text, start, end):
    """Is text[start:end], which spells a signature word over several printed words, that word and not "CONSIG" + "NED"?"""
    words = WORD.findall(text[start:end])
    if len(words) == 1 or any(len(w) > 1 and w.isdigit() for w in words):  # "BAGS 16 NATURE"
        return False
    begin = start
    while begin and text[begin - 1].isalnum():
        begin -= 1
    before = re.search(r"(?<![^\W_])CON[\W_]*$", text[max(0, begin - 10):begin]) if begin == start else None
    return not before and not OTHER_WORDS.search(text[begin:start].translate(LOOKALIKES) + "SIGN")


def signature_mentions(texts, compared=None):
    """[(index, text, place)]: each text that has a signature word, and where the first one starts.
    Also finds one broken by a space, a hyphen or a line end. All texts are read in one pass, because an attacker can send many.
    compared is for signature_words: pass the same dict for every call of one request."""
    marks = {ord(c): None for c in set().union(*texts) if unicodedata.combining(c)}
    texts = [t.translate(marks) for t in texts] if marks else texts
    printed = capitals("\nX\n".join(texts))  # the X keeps a word from running into the next text
    found, capped = signature_words(set(WORD.findall(printed)), {} if compared is None else compared)
    places, previous = [], ""
    for m in WORD.finditer(printed) if found else ():
        if m[0] in found and (capped or not (previous == "CON" and m[0].translate(LOOKALIKES).startswith("SIGN"))):  # "CON" + line end + "SIGNED"
            places.append(m.start())
        previous = m[0]
    places += [m.start() for m in SPLIT.finditer(printed.translate(LOOKALIKES)) if is_broken_word(printed, *m.span())]
    starts = [0, *accumulate(len(t) + 3 for t in texts)]
    first: dict[int, int] = {}
    for place in sorted(places):
        first.setdefault(bisect(starts, place) - 1, place)
    return [(i, texts[i], place - starts[i]) for i, place in first.items()]


def excerpt(text, place, limit):
    """At most this many characters of text, with the place in it."""
    start = 0 if len(text) <= limit else min(max(0, place - limit // 3), len(text) - limit)
    return ("…" if start else "") + text[start:start + limit] + ("…" if start + limit < len(text) else "")
