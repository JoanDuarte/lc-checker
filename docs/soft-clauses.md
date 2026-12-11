# Draft review: the checklist

> Reviewed by Joan Duarte against UCP 600 / ISBP 821; the decisions are at the end. These are review criteria, not legal or banking advice.

What `lc-checker review` checks in a **draft MT700**, from the seller's (the trader's) side. Each item has:

- **Severity:** **Amend** (do not accept the credit as drafted), **Negotiate** (ask for the change, but you can live with it) or **Note** (keep it in mind).
- **Detection:** how the code finds it, always with deterministic rules and no LLM.
- **Proposed amendment:** the text, ready to send to the buyer.

## A. Soft clauses: the buyer controls whether you get paid

| id | Detects | Why it hurts | Severity | Proposed amendment |
|---|---|---|---|---|
| A1 `applicant-document` | 46A/47A asks for a document issued, signed, countersigned or approved by the applicant ("signed by applicant", "countersigned by applicant", "issued by the buyer") | The buyer decides whether you get paid: if they don't sign, the credit is useless | Amend | `DELETE <document>; REPLACE BY <document> ISSUED BY AN INDEPENDENT INSPECTION COMPANY AT THE LOADING PORT.` |
| A2 `applicant-approval` | Payment, acceptance or performance "subject to" the applicant's approval, acceptance or satisfaction (with the goods, samples or documents) | Same as A1 by another route | Amend | `DELETE CLAUSE "<text>" IN ITS ENTIRETY.` |
| A3 `not-operative` | "Credit not operative until / will become operative upon" (an advice, amendment, licence or advance payment) | The credit exists but binds nobody | Amend | `CREDIT IS OPERATIVE FROM ITS DATE OF ISSUE. DELETE CLAUSE "<text>".` |
| A4 `nomination-by-amendment` | Vessel, carrier, inspector or port "to be nominated / advised by applicant" or "by amendment" | Until the buyer nominates, you can't perform | Amend | `VESSEL TO BE NOMINATED BY BENEFICIARY. ANY VESSEL ACCEPTABLE PROVIDED CLASSED 100A1 OR EQUIVALENT.` |
| A5 `import-licence` | Subject to an import licence or permit | The buyer's risk moved onto the seller | Amend | `DELETE REFERENCE TO IMPORT LICENCE. IMPORT LICENCE IS APPLICANT'S RESPONSIBILITY.` |
| A6 `payment-on-arrival` | Payment on arrival, customs clearance or inspection at destination ("upon arrival", "after customs clearance", "inspection at discharge port") | Turns a sight credit into a collection against delivery | Amend | `PAYMENT AT SIGHT AGAINST PRESENTATION OF COMPLYING DOCUMENTS.` |
| A7 `non-documentary` | A 47A condition with no document to evidence it (for example, "vessel not older than 20 years") | The bank disregards it (Art. 14(h)), but if a document shows conflicting data, it is a discrepancy | Note | `CERTIFICATE FROM CARRIER/MASTER EVIDENCING <condition>` or ask for it to be deleted |
| A8 `sanctions-discretion` | A sanctions clause that leaves paying to the bank's discretion ("reserves the right", "internal policy", "may refuse") | Turns the bank's undertaking into an option | Note | `SANCTIONS CLAUSE TO APPLY ONLY TO SANCTIONS LAWS AND REGULATIONS BINDING ON THE ISSUING BANK.` |

## B. Deadlines that don't add up

| id | Detects | Why it hurts | Severity | Proposed amendment |
|---|---|---|---|---|
| B1 `expiry-gap` | 31D − 44C shorter than the field 48 period | If you ship on the last day, you have fewer days than field 48 says | Negotiate | `EXTEND EXPIRY DATE TO <44C + 48 days>.` |
| B2 `short-presentation` | Field 48 period under ⚙ **14 days** (the Art. 14(c) default is 21) | Inspection certificates plus couriering the originals: very tight | Negotiate; **Amend** if under ⚙ **7 days** | `DOCUMENTS TO BE PRESENTED WITHIN 21 DAYS AFTER SHIPMENT DATE.` |
| B3 `expiry-abroad` | Place of expiry (31D) outside the beneficiary's country and 41a available only with the issuing bank | The originals must physically reach the buyer's bank before expiry | Negotiate | `CREDIT AVAILABLE WITH ANY BANK IN <country> BY NEGOTIATION. EXPIRY PLACE: <country>.` |
| B4 `docs-after-arrival` | 46A asks for documents that only exist after arrival (weight or quality at destination, final invoice, outturn report) | They can't be presented within the field 48 days after shipment | Amend; **Note** if the credit has two drawings (a provisional 90–95% against loading documents and the balance against the final invoice with its own presentation period, and the expiry leaves at least that period after 44C) | `CERTIFICATES OF WEIGHT AND QUALITY ISSUED AT LOADING PORT ARE FINAL FOR L/C PURPOSES.` |
| B5 `laycan` (needs the contract) | 44C earlier than the end of the contract laycan | Shipped within the laycan, but outside the credit | Amend | `LATEST SHIPMENT DATE: <end of laycan>.` |
| B6 `copy-set-deadline` | Beneficiary's certificate of sending a non-negotiable set to the applicant within less than ⚙ **3 banking days** (in hours or calendar days, less than 5, because of the weekend) | One day late makes the certificate false and the presentation discrepant | Negotiate | `NON-NEGOTIABLE DOCUMENTS TO BE SENT TO THE APPLICANT WITHIN 5 BANKING DAYS AFTER SHIPMENT.` |

## C. Inconsistencies inside the credit

| id | Detects | Why it hurts | Severity | Proposed amendment |
|---|---|---|---|---|
| C1 `tolerance-mismatch` | Quantity tolerance in 45A (for example ±10%) larger than the amount tolerance in 39A | If you load +10%, you can't draw the excess (Art. 30) | Negotiate | `AMOUNT TOLERANCE 39A: <x>/<x> TO MATCH QUANTITY TOLERANCE.` |
| C2 `insurance-incoterm` | Insurance certificate required under FOB, CFR, FCA or CPT | Insurance that isn't in the price | Negotiate | `DELETE INSURANCE DOCUMENT; INSURANCE COVERED BY APPLICANT.` |
| C3 `bl-to-applicant` | B/L consigned straight to the applicant, or one original sent straight to the applicant | You lose control of the cargo before you are paid | Amend | `B/L MADE OUT TO ORDER OF <issuing bank>. FULL SET TO BE PRESENTED TO BANK.` |
| C4 `charter-party` | Bulk cargo ("in bulk") with charter party B/Ls excluded; **never** if the cargo is containerised | Most bulk moves under a charter party: the document you will have is not acceptable | Amend | `CHARTER PARTY BILLS OF LADING ACCEPTABLE.` |
| C5 `third-party-docs` | "Third party documents not acceptable" with inspection certificates required | Contradiction: the certificate is issued by a third party | Amend | `THIRD PARTY DOCUMENTS ACCEPTABLE EXCEPT INVOICE.` |
| C6 `draft-on-applicant` | 42a: drafts drawn on the applicant | Art. 6(c) forbids it; payment depends on the buyer | Amend | `DRAFTS DRAWN ON ISSUING BANK.` |
| C7 `not-irrevocable-or-ucp` | 40A other than IRREVOCABLE, or 40E without UCP | Without UCP 600, nothing the other checks rely on applies | Amend | `FORM: IRREVOCABLE. APPLICABLE RULES: UCP LATEST VERSION.` |
| C8 `fees-and-charges` | Discrepancy fee in 47A and charges (71D) for the beneficiary's account | Feeds the cost of presenting with discrepancies | Note | — |
| C9 `no-confirmation` | 49 WITHOUT | Issuing bank and country risk not covered; depends on the bank | Note | `PLEASE ADD YOUR CONFIRMATION` (or silent confirmation) |
| C10 `partial-shipment` | 43P prohibited with a quantity that doesn't fit one vessel (⚙ over 60,000 t) or that loads in several containers or vessels | A split shipment is a discrepancy (several containers on the same vessel and voyage are not, Art. 31(b), but the risk is how the bank reads it) | Negotiate | `43P: ALLOWED.` |
| C11 `transhipment-containers` | 43T prohibited with containerised cargo | Art. 20(c)(ii) allows it if the whole voyage is on one B/L, but it is worth asking for the prohibition to be deleted | Negotiate | `43T: ALLOWED.` |
| C12 `origin-issuer` | Certificate of origin issued by a chamber or authority that names neither the country of loading nor the 45A country of origin (origin in transit, such as Malawi via Durban, is normal and does not trigger it) | It may not exist or may not issue there | Note | `CERTIFICATE OF ORIGIN ISSUED BY A CHAMBER OF COMMERCE OR COMPETENT AUTHORITY IN THE COUNTRY OF LOADING.` |

## D. Credit against the contract (when there is a `contract.txt`)

| id | Detects | Severity |
|---|---|---|
| D1 `contract-incoterm` | 45A Incoterm differs from the contract | Amend |
| D2 `contract-ports` | 44E or 44F differ from the contract | Amend |
| D3 `contract-quantity` | 45A quantity or tolerance differs from the contract | Amend |
| D4 `contract-amount` | 32B + 39A doesn't cover provisional % × price × the contract's maximum quantity | Amend |
| D5 `contract-laycan` | Same as B5 | Amend |

## Review decisions (2026-12-07)

Applied in `lc_checker/review.py` (thresholds at the top of the file, configurable) and tested in `tests/test_review.py`.

1. **B2:** the UCP 600 Art. 14(c) default is 21 days. Under 14 is Negotiate; under 7, Amend. Thresholds configurable.
2. **B4:** for concentrates the norm is a provisional invoice for ~90% against weight and assay at loading, and a final invoice after weight and assay at destination. If the credit requires destination documents in the main presentation, it stays Amend. If it is built with two drawings (provisional against loading documents and the balance against the final invoice, with its own period and an expiry that allows it), it is a Note. Detected by a partial drawing of 90–95% plus a balance or final-invoice clause with its own period, and an expiry (31D) that leaves at least that period after the latest shipment date (44C); if it doesn't, it stays Amend.
3. **C4:** applies to bulk only; it never triggers on containers. For bulk, Amend.
4. **C9:** always a Note. A country or bank parameter can come later.
5. **New, all deterministic:** A8, B6, C10, C11 and C12 (in the tables). A letter of indemnity for missing documents is not a clause of the credit, so it is not a check.

Note on the sample: the issued MT700 in `examples/lead-silver-ore` prohibits 43P and 43T with 5 containers, so its review is Negotiate (C10 and C11), not Acceptable.
