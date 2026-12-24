"""Apply MT707 amendments, in order, to an MT700 (UCP 600 Art. 10).

The credit in force is the original plus the amendments the beneficiary has
ACCEPTED. Rejected ones are ignored. Pending ones are kept aside: the report
shows what accepting them would change, because presenting documents that
comply only with the amended credit counts as acceptance (Art. 10(c)).
"""
import math
import re

from .parse import mt700_tags, parse_mt700, parse_swift_amount, split_items, tag_blocks

ACCEPTED, REJECTED, PENDING = "accepted", "rejected", "pending"

REPLACE = {"39A": "39A", "39C": "39C", "41A": "41A", "41D": "41D", "42C": "42C", "42A": "42A", "42D": "42D",
           "42M": "42M", "42P": "42P", "43P": "43P", "43T": "43T", "44A": "44A", "44E": "44E", "44F": "44F",
           "44B": "44B", "44C": "44C", "44D": "44D", "48": "48", "49": "49", "71D": "71D", "40E": "40E"}
NARRATIVE = {"45B": "45A", "46B": "46A", "47B": "47A"}


def flat(s):
    return " ".join((s or "").upper().split())


def parse_mt707(text):
    t = mt700_tags(text)
    # The date may start on the next line; any other text there belongs to no field.
    blank = [tag for tag in ("31E", "44C") if tag in t and re.match(r"$|\n\D", t[tag])]
    if blank:
        raise ValueError(f"not a readable MT707: blank date in field(s) {', '.join(blank)}")
    m = re.search(r"BENEFICIARY RESPONSE:\s*(ACCEPTED|REJECTED|PENDING|PARTIAL\w*)", text.upper())
    status = (m.group(1).lower() if m else PENDING)
    num = re.match(r"\s*(\d+)", t.get("26E", ""))
    return {"tags": t, "number": int(num.group(1)) if num else None, "date": t.get("30", "").strip(),
            "status": status, "lc_number": t.get("20", "").strip(), "raw": text}


def swift_amount(ccy, x):
    return f"{ccy}{x:.2f}".replace(".", ",")


def narrative_ops(value):
    """'/ADD/+X\\n/DELETE/+Y' -> [("ADD", "+X"), ("DELETE", "+Y")]."""
    parts = re.split(r"(?m)^\s*/(ADD|DELETE|REPALL)/", "\n" + value)
    return [(parts[i], parts[i + 1].strip()) for i in range(1, len(parts) - 1, 2)]


def apply_narrative(old, ops, is_list):
    """Apply ADD / DELETE / REPALL to a 45A (free text) or 46A/47A (+ items) block. Returns (new, notes)."""
    notes = []
    if not is_list:
        text = old
        for code, val in ops:
            if code == "REPALL":
                text = val
            elif code == "ADD":
                text = (text.rstrip() + "\n" + val).strip()
            elif code == "DELETE":
                if flat(val) in flat(text):
                    text = "\n".join(l for l in text.splitlines() if flat(l) not in flat(val) or not l.strip())
                else:
                    notes.append(f"text to delete not found: \"{val[:60]}\"")
        return text, notes
    items = split_items(old)
    for code, val in ops:
        new_items = split_items(val)
        if code == "REPALL":
            items = new_items
        elif code == "ADD":
            items += new_items
        elif code == "DELETE":
            for d in new_items:
                keep = [i for i in items if not flat(i).startswith(flat(d)[:40])]
                if len(keep) == len(items):
                    notes.append(f"item to delete not found: \"{d[:60]}\"")
                items = keep
    return "\n".join("+" + i for i in items), notes


def render_tags(tags):
    return "\n".join(f":{k}:{v}" for k, v in tags.items()) + "\n"


def apply_one(tags, a):
    """Apply one parsed MT707 to an MT700 tag dict (in place). Returns (changes, warnings)."""
    t, changes, warns = a["tags"], [], []
    if "31E" in t:
        old = tags.get("31D", "")
        place = " ".join(old.split()[1:])
        tags["31D"] = f"{t['31E'].strip()} {place}".strip()
        changes.append(f"31D expiry {old.split()[0] if old else '?'} → {t['31E'].strip()}")
    for inc, sign in (("32B", 1), ("33B", -1)):
        if inc in t:
            if "32B" not in tags:
                raise ValueError("not a readable MT700: missing field(s) 32B")
            ccy, old = parse_swift_amount(tags["32B"])
            dccy, delta = parse_swift_amount(t[inc], inc)
            if dccy != ccy:
                msg = f"{inc} currency {dccy} does not match credit currency {ccy}; amount not changed."
                changes.append(msg)
                warns.append(msg)
                continue
            new = old + sign * delta
            if not math.isfinite(new) or new <= 0:
                msg = f"{inc} amount change ({'+' if sign > 0 else '-'}{dccy} {delta:,.2f}) would leave an invalid credit amount ({ccy} {new:,.2f}); amount not changed."
                changes.append(msg)
                warns.append(msg)
                continue
            tags["32B"] = swift_amount(ccy, new)
            changes.append(f"32B amount {ccy} {old:,.2f} → {ccy} {new:,.2f} ({'+' if sign > 0 else '-'}{delta:,.2f})")
    for f707, f700 in REPLACE.items():
        if f707 in t:
            old = flat(tags.get(f700, "")) or "(none)"
            tags[f700] = t[f707].strip()
            changes.append(f"{f700} {old[:80]} → {flat(t[f707])[:80]}")
    for f707, f700 in NARRATIVE.items():
        if f707 in t:
            ops = narrative_ops(t[f707])
            new, notes = apply_narrative(tags.get(f700, ""), ops, is_list=f700 != "45A")
            tags[f700] = new
            changes.append(f"{f700} " + ", ".join(f"{c.lower()} \"{flat(v)[:80]}\"" for c, v in ops))
            changes += [f"{f700}: {n}" for n in notes]
    return changes, warns


def apply_amendments(lc_text, mt707_texts):
    """MT700 text + MT707 texts -> credit in force, the credit if pending ones are accepted, and a log."""
    parse_mt700(lc_text)
    base = mt700_tags(lc_text)
    amendments = sorted((parse_mt707(x) for x in mt707_texts), key=lambda a: a["number"] or 0)
    in_force, with_pending = dict(base), dict(base)
    log, warnings = [], []
    expected = 1
    for a in amendments:
        n = a["number"]
        if n is None:
            warnings.append("An MT707 has no amendment number (26E); applied in file order.")
        elif n != expected:
            warnings.append(f"Amendment {n} follows {expected - 1}: amendment {expected} is missing. Ask the advising bank for it.")
            expected = n
        expected = (n or expected) + 1
        if a["lc_number"] and flat(a["lc_number"]) != flat(base.get("20", "")):
            warnings.append(f"Amendment {n} refers to credit {a['lc_number']}, not {base.get('20', '').strip()}.")
        if a["status"].startswith("partial"):
            warnings.append(f"Amendment {n}: partial acceptance is not allowed and counts as rejection (UCP 600 Art. 10(e)).")
            a["status"] = REJECTED
        if re.search(r"DEEMED (TO BE )?ACCEPTED|UNLESS REJECTED", flat(a["raw"])):
            warnings.append(f"Amendment {n} says it is deemed accepted unless rejected: that provision is disregarded (UCP 600 Art. 10(f)).")
        changes, extra_warns = apply_one(dict(with_pending), a)
        if a["status"] == ACCEPTED:
            _, w1 = apply_one(in_force, a)
            _, w2 = apply_one(with_pending, a)
            extra_warns += [w for w in w1 + w2 if w not in extra_warns]
        elif a["status"] == PENDING:
            _, w2 = apply_one(with_pending, a)
            extra_warns += [w for w in w2 if w not in extra_warns]
        for w in extra_warns:
            warnings.append(f"Amendment {n}: {w}")
        log.append({"number": n, "date": a["date"], "status": a["status"], "changes": changes})
    return {
        "in_force": render_tags(in_force),
        "with_pending": render_tags(with_pending),
        "has_pending": any(x["status"] == PENDING for x in log),
        "log": log,
        "warnings": warnings,
    }


def left_out(text, amendment):
    """(field, item) of the 46A and 47A text that applying the amendments does not read: a block that a later one replaces,
    or an amendment's text under the tag of the credit or with no /ADD/ code."""
    blocks, out = tag_blocks(text), []
    last = {tag: i for i, (tag, _) in enumerate(blocks)}
    for i, (tag, value) in enumerate(blocks):
        if amendment and tag in NARRATIVE and i == last[tag]:
            value = re.split(r"(?m)^/(?:ADD|DELETE|REPALL)/", value)[0]
        elif not amendment and i == last[tag]:
            continue
        if NARRATIVE.get(tag, tag) in ("46A", "47A"):
            out += [(NARRATIVE.get(tag, tag), item) for item in split_items(value)]
    return out


def unread_clauses(lc_text, mt707_texts):
    """What left_out finds for the credit in force, and for the credit if pending amendments are accepted.
    It changes no rule: a signature it mentions still goes to a person."""
    amendments = [parse_mt707(x) for x in mt707_texts]
    found = {status: [c for a in amendments if a["status"] == status for c in left_out(a["raw"], True)] for status in (ACCEPTED, PENDING)}
    in_force = left_out(lc_text, False) + found[ACCEPTED]
    return in_force, in_force + found[PENDING]
