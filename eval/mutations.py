"""The mutator: plants one realistic error in a clean presentation and says what a checker must flag.

Mutations work on document FIELDS ("Port of loading: ..."), not on fixed strings, so the same
mutation runs on every base case that has that document and field; one that does not apply
raises Skip. Each mutation's `expect` lists (rule, document) pairs: the documents the bank
would cite for that error. Rules are lc-checker's rule ids; documents are the names it prints. `expect` may be a function of
the case when the right answer depends on the credit (e.g. containers and Art. 20(c)(ii)).
"""
import json
import re
from datetime import timedelta
from pathlib import Path

from lc_checker.parse import doc_kind, parse_mt700, parse_date

ROOT = Path(__file__).resolve().parent.parent


class Skip(Exception):
    pass


class Case:
    """A base presentation (MT700 + documents) with its clean edits applied, ready to mutate."""

    def __init__(self, base_name):
        base = json.loads((ROOT / "eval" / "bases.json").read_text())[base_name]
        files = sorted((ROOT / base["dir"]).glob("*.txt"))
        self.base = base_name
        self.lc_name = next(p.name for p in files if "mt700" in p.name.lower())
        self.files = {p.name: p.read_text() for p in files}
        for name, old, new in base.get("clean_edits", []):
            assert old in self.files[name], (base_name, name, old)
            self.files[name] = self.files[name].replace(old, new)
        self.lc = parse_mt700(self.files[self.lc_name])

    @property
    def lc_text(self):
        return self.files[self.lc_name]

    def docs(self):
        return [(n, t) for n, t in self.files.items() if n != self.lc_name]

    def name_of(self, kind):
        for n, t in self.files.items():
            if n != self.lc_name and doc_kind(t) == kind:
                return n
        raise Skip(f"no {kind}")

    def _line(self, kind, label):
        return re.compile(rf"^({re.escape(label)})\s*:\s*(.*)$", re.I | re.M), self.name_of(kind)

    def get(self, kind, label):
        rx, n = self._line(kind, label)
        m = rx.search(self.files[n])
        if not m:
            raise Skip(f"{kind} has no '{label}'")
        return m.group(2).strip()

    def set(self, kind, label, value):
        self.get(kind, label)
        rx, n = self._line(kind, label)
        self.files[n] = rx.sub(lambda m: f"{m.group(1)}: {value}", self.files[n], count=1)

    def drop(self, kind, label):
        self.get(kind, label)
        rx, n = self._line(kind, label)
        self.files[n] = rx.sub("", self.files[n], count=1)

    def add(self, kind, line):
        n = self.name_of(kind)
        self.files[n] = self.files[n].rstrip() + "\n" + line + "\n"

    def remove(self, kind):
        del self.files[self.name_of(kind)]

    def replace_in(self, kind, old, new):
        n = self.name_of(kind)
        if old not in self.files[n]:
            raise Skip(f"'{old}' not in {kind}")
        self.files[n] = self.files[n].replace(old, new)

    def shipped(self):
        return parse_date(self.get("bill_of_lading", "Shipped on board date"))


def money(x):
    return f"USD {x:,.2f}"


def bump_number(text, delta):
    m = re.search(r"[\d,]+\.?\d*", text)
    if not m:
        raise Skip("no number")
    raw = m.group(0)
    decimals = len(raw.split(".")[1]) if "." in raw else 0
    val = float(raw.replace(",", "")) + delta
    return text.replace(raw, f"{val:,.{decimals}f}", 1)


# ---------------------------------------------------------------- the mutations

def late_presentation(c):
    c.set("cover_letter", "Presentation date", str(c.shipped() + timedelta(days=c.lc["presentation_days"] + 4)))


def after_expiry(c):
    c.set("cover_letter", "Presentation date", str(c.lc["expiry_date"] + timedelta(days=1)))


def late_shipment(c):
    old = c.get("bill_of_lading", "Shipped on board date")
    new = str(c.lc["latest_shipment"] + timedelta(days=2))
    c.set("bill_of_lading", "Shipped on board date", new)
    inv = c.name_of("commercial_invoice")
    c.files[inv] = c.files[inv].replace(old, new)   # a careful seller updates the invoice's B/L date too


def wrong_port_of_loading(c):
    c.set("bill_of_lading", "Port of loading", "Richards Bay, South Africa" if "DURBAN" in c.lc["port_of_loading"] else "Matarani, Peru")


def insurance_wrong_discharge(c):
    c.set("insurance", "Port of discharge", "Ningbo, China")


def invoice_currency(c):
    c.set("commercial_invoice", "Currency", "EUR")


def invoice_wrong_buyer(c):
    c.set("commercial_invoice", "Buyer", "NORTHERN FICTIVE TRADING LTD, Hong Kong")


def invoice_wrong_issuer(c):
    c.set("commercial_invoice", "Issued by", "SUNDOWN FICTIVE METALS DMCC, Dubai")


def amount_over_credit(c):
    c.set("commercial_invoice", "Amount payable", money(c.lc["amount"] * (1 + c.lc["tolerance"][0]) * 1.05))


def provisional_percentage(c):
    gross = float(re.sub(r"[^\d.]", "", c.get("commercial_invoice", "Gross provisional value")))
    c.set("commercial_invoice", "Amount payable", money(gross * 0.95))


def invoice_description(c):
    c.set("commercial_invoice", "Description of goods", "BASE METAL CONCENTRATE")


def invoice_quantity_out_of_tolerance(c):
    c.get("commercial_invoice", "Quantity (WMT)")
    c.set("commercial_invoice", "Quantity (WMT)", f"{c.lc['quantity'] * (1 + c.lc['quantity_tol']) * 1.02:,.3f}")


def weight_conflict_packing_list(c):
    c.set("packing_list", "Net wet weight", bump_number(c.get("packing_list", "Net wet weight"), 1.0))


def dry_weight_conflict(c):
    c.set("certificate_of_weight", "Net dry weight", bump_number(c.get("certificate_of_weight", "Net dry weight"), 0.5))


def gross_weight_conflict(c):
    c.set("certificate_of_weight", "Gross weight (kg)", bump_number(c.get("certificate_of_weight", "Gross weight (kg)"), 250))


def container_conflict(c):
    v = c.get("packing_list", "Container nos")
    c.set("packing_list", "Container nos", re.sub(r"(\d)(\d)$", r"\2\1", v.split(",")[0]) + "," + ",".join(v.split(",")[1:]))


def seal_conflict(c):
    v = c.get("certificate_of_weight", "Seal nos")
    c.set("certificate_of_weight", "Seal nos", v.replace(v.split(",")[-1].strip(), "KRS0099999"))


def packages_conflict(c):
    c.set("certificate_of_weight", "Bags", "120 big bags")


def bl_too_few_originals(c):
    c.set("bill_of_lading", "Originals", "2")
    c.set("bill_of_lading", "Number of original B/Ls", "2 (two)")


def missing_certificate_of_quality(c):
    c.remove("certificate_of_quality")


def missing_packing_list(c):
    c.remove("packing_list")


def insurance_not_endorsed(c):
    c.set("insurance", "Endorsement", "none")


def insurance_after_shipment(c):
    c.set("insurance", "Date of issue", str(c.shipped() + timedelta(days=3)))


def insurance_currency(c):
    c.set("insurance", "Insured currency", "EUR")


def insurance_icc_c(c):
    c.set("insurance", "Conditions", "Institute Cargo Clauses (C) 1/1/2009")


def insurance_under_110(c):
    gross = float(re.sub(r"[^\d.]", "", c.get("commercial_invoice", "Gross provisional value")))
    c.set("insurance", "Insured amount", money(gross * 1.05))


def bl_freight_collect(c):
    if "FREIGHT PREPAID" not in " ".join(c.lc_text.upper().split()):
        raise Skip("credit does not require freight prepaid")
    c.set("bill_of_lading", "Freight", "COLLECT")


def bl_claused(c):
    c.add("bill_of_lading", "Remarks: 3 bags torn, contents partly spilled")


def bl_straight_consignee(c):
    c.set("bill_of_lading", "Consignee", c.lc["applicant"])


def bl_notify(c):
    c.set("bill_of_lading", "Notify party", "SAME AS CONSIGNEE")


def bl_received_for_shipment(c):
    old = c.get("bill_of_lading", "Shipped on board date")
    c.replace_in("bill_of_lading", f"Shipped on board date: {old}", f"Received for shipment: {old}")


def bl_charter_party_not_allowed(c):
    if "CHARTER PARTY" in " ".join(c.lc_text.upper().split()):
        raise Skip("credit allows charter party B/Ls")
    c.add("bill_of_lading", "Freight payable as per charter party dated 2026-09-01.")


def credit_number_missing(c):
    c.drop("certificate_of_quality", "L/C No")


def invoice_without_contract_number(c):
    c.drop("commercial_invoice", "Contract No")


def bl_transhipment_port(c):
    if c.get("bill_of_lading", "Port of transhipment").upper() not in ("NONE", "NIL"):
        raise Skip("already transhipped")
    c.set("bill_of_lading", "Port of transhipment", "Port Louis, Mauritius")


INV, BL, INS = "Commercial invoice", "Bill of lading", "Insurance certificate"
COW, PL, COQ, CL = "Certificate of weight", "Packing list", "Certificate of quality", "Cover letter"

MUTATIONS = [
    ("late-presentation", late_presentation, [("presentation_period", CL)]),
    ("after-expiry", after_expiry, [("expiry", CL), ("presentation_period", CL)]),
    ("late-shipment", late_shipment, [("latest_shipment", BL)]),
    ("wrong-port-of-loading", wrong_port_of_loading, [("ports", BL)]),
    ("insurance-wrong-discharge", insurance_wrong_discharge, [("ports", INS)]),
    ("invoice-currency", invoice_currency, [("invoice_currency", INV)]),
    ("invoice-wrong-buyer", invoice_wrong_buyer, [("invoice_party", INV)]),
    ("invoice-wrong-issuer", invoice_wrong_issuer, [("invoice_party", INV)]),
    ("amount-over-credit", amount_over_credit, [("amount", INV), ("provisional_invoice", INV)]),
    ("provisional-percentage", provisional_percentage, [("provisional_invoice", INV)]),
    ("invoice-description", invoice_description, [("invoice_description", INV)]),
    ("invoice-quantity-out-of-tolerance", invoice_quantity_out_of_tolerance, [("quantity", INV), ("consistency", INV)]),
    ("weight-conflict-packing-list", weight_conflict_packing_list, [("consistency", PL)]),
    ("dry-weight-conflict", dry_weight_conflict, [("consistency", COW)]),
    ("gross-weight-conflict", gross_weight_conflict, [("consistency", COW)]),
    ("container-conflict", container_conflict, [("consistency", PL)]),
    ("seal-conflict", seal_conflict, [("consistency", COW)]),
    ("packages-conflict", packages_conflict, [("consistency", COW)]),
    ("bl-too-few-originals", bl_too_few_originals, [("originals", BL)]),
    ("missing-certificate-of-quality", missing_certificate_of_quality, [("required_document", COQ)]),
    ("missing-packing-list", missing_packing_list, [("required_document", PL)]),
    ("insurance-not-endorsed", insurance_not_endorsed, [("insurance_endorsement", INS)]),
    ("insurance-after-shipment", insurance_after_shipment, [("insurance_date", INS)]),
    ("insurance-currency", insurance_currency, [("insurance_currency", INS)]),
    ("insurance-icc-c", insurance_icc_c, [("insurance_cover", INS)]),
    ("insurance-under-110", insurance_under_110, [("insurance_amount", INS)]),
    ("bl-freight-collect", bl_freight_collect, [("bl_freight", BL)]),
    ("bl-claused", bl_claused, [("bl_clean", BL)]),
    ("bl-straight-consignee", bl_straight_consignee, [("bl_consignee", BL)]),
    ("bl-notify", bl_notify, [("notify_party", BL)]),
    ("bl-received-for-shipment", bl_received_for_shipment, [("on_board", BL)]),
    ("bl-charter-party-not-allowed", bl_charter_party_not_allowed, [("charter_party", BL)]),
    ("credit-number-missing", credit_number_missing, [("credit_number", COQ)]),
    ("invoice-without-contract-number", invoice_without_contract_number, [("invoice_references", INV)]),
    # Art. 20(c)(ii): containerised goods may be transhipped even if 43T prohibits it -> no discrepancy there
    ("bl-transhipment-port", bl_transhipment_port,
     lambda c: [] if "CONTAINER" in c.lc["goods"].upper() else [("transhipment", BL)]),
]
