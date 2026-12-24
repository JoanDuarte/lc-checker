"""What to do about each discrepancy, how long it takes, and what presenting as-is costs.

Every number here is an ASSUMPTION a desk would replace with its own bank tariff and
cost of funds: pass `costs={...}` to override. The report lists the values used.
"""
from datetime import timedelta

from .parse import DOC_NAMES
from .rules import APPLICANT_SIGNS, DISCREPANCY, signature_rule

DEFAULT_COSTS = {
    "discrepancy_fee": 100.0,
    "courier": 60.0,
    "cost_of_funds": 0.075,
    "waiver_days": 10,
}

ISSUER = {
    "Commercial invoice": ("beneficiary", 1),
    "Packing list": ("beneficiary", 1),
    "Cover letter": ("beneficiary", 0),
    "Bill of lading": ("carrier", 5),
    "Insurance certificate": ("insurer", 2),
    "Certificate of quality": ("inspection company", 3),
    "Certificate of weight": ("inspection company", 3),
}

NOT_CURABLE = {
    "presentation_period": "Documents are stale: no new document changes the shipment date.",
    "expiry": "The credit has expired for this presentation.",
    "latest_shipment": "Goods shipped after 44C: the on-board date is a fact, not a typo.",
    "quantity": "The quantity shipped is outside the tolerance.",
    "transhipment": "The goods were transhipped.",
    "bl_clean": "The carrier clausing reflects the cargo's condition.",
    "originals": "The missing originals cannot be recreated.",
}


def applicant_signatures(lc):
    """Rule ids of the signatures only the applicant can give."""
    kinds = {c["kind"] for c in lc["signature_clauses"] if APPLICANT_SIGNS.search(c["text"].upper())}
    return {signature_rule(k) for k in (DOC_NAMES if None in kinds else kinds)}


def remedy(f, deadline_days, costs, from_applicant=()):
    """One discrepancy -> {action, who, days, cost, fits, note}."""
    if f["rule"] in from_applicant:
        return {"action": "waiver", "who": "applicant (via issuing bank)", "days": costs["waiver_days"], "cost": 0.0, "fits": None,
                "note": "Only the applicant can give this signature. Ask the applicant to sign or to waive before presenting, or to amend the credit."}
    if f["rule"] in NOT_CURABLE:
        return {"action": "waiver", "who": "applicant (via issuing bank)", "days": costs["waiver_days"], "cost": 0.0, "fits": None,
                "note": NOT_CURABLE[f["rule"]] + " Ask the applicant to waive before presenting, or to amend the credit."}
    docs = [d.strip() for d in f["document"].split(",")]
    known = [ISSUER[d] for d in docs if d in ISSUER] or [("beneficiary", 1)]
    who = ", ".join(sorted({w for w, _ in known}))
    days = max(d for _, d in known)
    cost = costs["courier"] if days else 0.0
    took = f"about {days} day{'' if days == 1 else 's'}"
    late = deadline_days is not None and deadline_days < 0
    fits = True if deadline_days is None or late else days <= deadline_days
    if late:
        note = (f"Re-issue by the {who} ({took}). The presentation is already past its last day, so a waiver may "
                "be needed anyway; correcting this still leaves the buyer one reason fewer to refuse.")
    elif fits:
        note = f"Re-issue by the {who} ({took})."
    else:
        note = (f"A corrected document takes {took}; only {max(deadline_days, 0)} remain before the last day for "
                "presentation. Present and ask for a waiver instead, or ask for an amendment of 48/31D first.")
    return {"action": "re-issue" if fits else "waiver", "who": who if fits else "applicant (via issuing bank)",
            "days": days if fits else costs["waiver_days"], "cost": cost if fits else 0.0, "fits": fits, "note": note}


def estimate(lc, docs, findings, fee_from_credit=None, costs=None):
    """Attach a remedy to each discrepancy and price two scenarios: present as-is, or fix what can be fixed first."""
    c = {**DEFAULT_COSTS, **(costs or {})}
    if fee_from_credit:
        c["discrepancy_fee"] = fee_from_credit
    bl = next((d for d in docs if d.get("kind") == "bill_of_lading" and d.get("on_board_date")), {})
    cover = next((d for d in docs if d.get("kind") == "cover_letter" and d.get("presentation_date")), {})
    shipped, planned = bl.get("on_board_date"), cover.get("presentation_date")
    last_day = (lc["expiry_date"] if (lc["expiry_date"] - shipped).days <= lc["presentation_days"]
                else shipped + timedelta(days=lc["presentation_days"])) if shipped else lc["expiry_date"]
    deadline_days = (last_day - planned).days if planned else None
    inv_amounts = [d["amount"] for d in docs if d.get("kind") == "commercial_invoice" and (d.get("amount") or 0) > 0]
    payable = sum(inv_amounts) if inv_amounts else lc["amount"]
    per_day = payable * c["cost_of_funds"] / 360

    from_applicant = applicant_signatures(lc)
    bad = [f for f in findings if f["severity"] == DISCREPANCY]
    for f in bad:
        f["remedy"] = remedy(f, deadline_days, c, from_applicant)
    if not bad:
        return {"assumptions": c, "last_day": str(last_day), "as_is": None, "fix_first": None, "payable": payable}

    as_is_days = c["waiver_days"]
    as_is = {"fees": c["discrepancy_fee"], "days_late": as_is_days, "funding": round(per_day * as_is_days, 2),
             "discrepancies": len(bad)}
    as_is["total"] = round(as_is["fees"] + as_is["funding"], 2)

    fixable = [f for f in bad if f["remedy"]["action"] == "re-issue"]
    left = [f for f in bad if f["remedy"]["action"] != "re-issue"]
    fix_days = max((f["remedy"]["days"] for f in fixable), default=0)
    delay = fix_days + (c["waiver_days"] if left else 0)
    fix = {"fees": round(sum(f["remedy"]["cost"] for f in fixable) + (c["discrepancy_fee"] if left else 0), 2),
           "days_late": delay, "funding": round(per_day * delay, 2), "fixed": len(fixable), "still_discrepant": len(left)}
    fix["total"] = round(fix["fees"] + fix["funding"], 2)
    return {"assumptions": c, "last_day": str(last_day), "planned_presentation": str(planned) if planned else None,
            "payable": payable, "as_is": as_is, "fix_first": fix, "exposure_per_pct": round(payable / 100, 2),
            "refusal_risk": "A presentation the bank finds discrepant turns its undertaking into the applicant's option: "
                            "on a falling market the buyer can refuse the documents instead of waiving."}
