# Revisión del borrador: lista validada

> Validada el 2026-12-07 (respuestas de Alfred, por delegación de Joan; ver el final). Son criterios de revisión, no asesoramiento legal ni bancario.

Qué revisa `lc-checker review` sobre un **MT700 en borrador**, desde el lado del vendedor (el trader). Cada punto tiene:

- **Severidad:** **Enmendar** (no aceptar la carta así), **Negociar** (pedir el cambio, pero se puede vivir con él) o **Nota** (tenerlo presente).
- **Detección:** cómo lo encuentra el código, siempre con reglas deterministas y sin LLM.
- **Enmienda propuesta:** el texto en inglés, listo para pedirle al comprador.

## A. Soft clauses: el comprador controla si cobrás

| id | Detecta | Por qué duele | Severidad | Enmienda propuesta |
|---|---|---|---|---|
| A1 `applicant-document` | 46A/47A pide un documento emitido, firmado, refrendado o aprobado por el ordenante ("signed by applicant", "countersigned by applicant", "issued by the buyer") | El comprador decide si cobrás: no firma y la carta no sirve | Enmendar | `DELETE <document>; REPLACE BY <document> ISSUED BY AN INDEPENDENT INSPECTION COMPANY AT THE LOADING PORT.` |
| A2 `applicant-approval` | Pago, aceptación o cumplimiento "subject to" aprobación, aceptación o satisfacción del ordenante (de la mercadería, muestras o documentos) | Lo mismo que A1 por otra vía | Enmendar | `DELETE CLAUSE "<texto>" IN ITS ENTIRETY.` |
| A3 `not-operative` | "Credit not operative until / will become operative upon" (aviso, enmienda, licencia, anticipo) | La carta existe pero no obliga a nadie | Enmendar | `CREDIT IS OPERATIVE FROM ITS DATE OF ISSUE. DELETE CLAUSE "<texto>".` |
| A4 `nomination-by-amendment` | Buque, naviera, inspector o puerto "to be nominated / advised by applicant" o "by amendment" | Hasta que el comprador nomina, no podés cumplir | Enmendar | `VESSEL TO BE NOMINATED BY BENEFICIARY. ANY VESSEL ACCEPTABLE PROVIDED CLASSED 100A1 OR EQUIVALENT.` |
| A5 `import-licence` | Sujeto a licencia o permiso de importación | Riesgo del comprador trasladado al vendedor | Enmendar | `DELETE REFERENCE TO IMPORT LICENCE. IMPORT LICENCE IS APPLICANT'S RESPONSIBILITY.` |
| A6 `payment-on-arrival` | Pago contra arribo, despacho o inspección en destino ("upon arrival", "after customs clearance", "inspection at discharge port") | Convierte una carta a la vista en cobranza contra entrega | Enmendar | `PAYMENT AT SIGHT AGAINST PRESENTATION OF COMPLYING DOCUMENTS.` |
| A7 `non-documentary` | Condición en 47A sin documento que la pruebe (por ejemplo, "vessel not older than 20 years") | El banco la ignora (art. 14(h)), pero si un documento muestra un dato en conflicto, es discrepancia | Nota | `CERTIFICATE FROM CARRIER/MASTER EVIDENCING <condición>` o pedir que se borre |
| A8 `sanctions-discretion` | Cláusula de sanciones que deja pagar o no a discreción del banco ("reserves the right", "internal policy", "may refuse") | Convierte el compromiso del banco en una opción | Nota | `SANCTIONS CLAUSE TO APPLY ONLY TO SANCTIONS LAWS AND REGULATIONS BINDING ON THE ISSUING BANK.` |

## B. Plazos que no cierran

| id | Detecta | Por qué duele | Severidad | Enmienda propuesta |
|---|---|---|---|---|
| B1 `expiry-gap` | 31D − 44C menor que el plazo de 48 | Si embarcás el último día, tenés menos días que los que dice 48 | Negociar | `EXTEND EXPIRY DATE TO <44C + 48 días>.` |
| B2 `short-presentation` | Plazo de 48 menor a ⚙ **14 días** (el default del art. 14(c) es 21) | Certificados de inspección más courier de originales: muy justo | Negociar; **Enmendar** si es menor a ⚙ **7 días** | `DOCUMENTS TO BE PRESENTED WITHIN 21 DAYS AFTER SHIPMENT DATE.` |
| B3 `expiry-abroad` | Lugar de vencimiento (31D) fuera del país del beneficiario y 41a disponible solo en el banco emisor | Los originales tienen que llegar físicamente al banco del comprador antes del vencimiento | Negociar | `CREDIT AVAILABLE WITH ANY BANK IN <país> BY NEGOTIATION. EXPIRY PLACE: <país>.` |
| B4 `docs-after-arrival` | 46A pide documentos que solo existen después del arribo (peso o calidad en destino, factura final, outturn report) | No se pueden presentar dentro de 48 días del embarque | Enmendar; **Nota** si la carta tiene dos giros (provisorio del 90–95% contra documentos de carga y saldo contra factura final con su propio plazo de presentación, y el vencimiento deja al menos ese plazo después de 44C) | `CERTIFICATES OF WEIGHT AND QUALITY ISSUED AT LOADING PORT ARE FINAL FOR L/C PURPOSES.` |
| B5 `laycan` (requiere contrato) | 44C anterior al fin del laycan del contrato | Embarque dentro del laycan, pero fuera de la carta | Enmendar | `LATEST SHIPMENT DATE: <fin de laycan>.` |
| B6 `copy-set-deadline` | Certificado del beneficiario de envío de un juego no negociable al ordenante en menos de ⚙ **3 días hábiles** (en horas o días corridos, menos de 5, por el fin de semana) | Un día de atraso hace falso el certificado y la presentación discrepante | Negociar | `NON-NEGOTIABLE DOCUMENTS TO BE SENT TO THE APPLICANT WITHIN 5 BANKING DAYS AFTER SHIPMENT.` |

## C. Incoherencias internas de la carta

| id | Detecta | Por qué duele | Severidad | Enmienda propuesta |
|---|---|---|---|---|
| C1 `tolerance-mismatch` | Tolerancia de cantidad en 45A (por ejemplo ±10%) mayor que la de monto en 39A | Si cargás +10%, no podés cobrar el excedente (art. 30) | Negociar | `AMOUNT TOLERANCE 39A: <x>/<x> TO MATCH QUANTITY TOLERANCE.` |
| C2 `insurance-incoterm` | Certificado de seguro pedido en FOB, CFR, FCA o CPT | Seguro que no está en el precio | Negociar | `DELETE INSURANCE DOCUMENT; INSURANCE COVERED BY APPLICANT.` |
| C3 `bl-to-applicant` | B/L consignado directo al ordenante, o un original enviado directo al ordenante | Perdés el control de la carga antes de cobrar | Enmendar | `B/L MADE OUT TO ORDER OF <banco emisor>. FULL SET TO BE PRESENTED TO BANK.` |
| C4 `charter-party` | Granel ("in bulk") con charter party B/L excluido; **nunca** si la carga va en contenedores | La mayoría del granel viaja con charter party: el documento que vas a tener no sirve | Enmendar | `CHARTER PARTY BILLS OF LADING ACCEPTABLE.` |
| C5 `third-party-docs` | "Third party documents not acceptable" con certificados de inspectores exigidos | Contradicción: el certificado lo emite un tercero | Enmendar | `THIRD PARTY DOCUMENTS ACCEPTABLE EXCEPT INVOICE.` |
| C6 `draft-on-applicant` | 42a: girado contra el ordenante | El art. 6(c) lo prohíbe; el pago depende del comprador | Enmendar | `DRAFTS DRAWN ON ISSUING BANK.` |
| C7 `not-irrevocable-or-ucp` | 40A distinto de IRREVOCABLE, o 40E sin UCP | Sin UCP 600 no aplica nada de lo que chequea el resto | Enmendar | `FORM: IRREVOCABLE. APPLICABLE RULES: UCP LATEST VERSION.` |
| C8 `fees-and-charges` | Comisión de discrepancia en 47A y gastos (71D) a cargo del beneficiario | Alimenta el costo de presentar con errores (día 4) | Nota | — |
| C9 `no-confirmation` | 49 WITHOUT | Riesgo banco y país emisor sin cubrir; depende del banco | Nota | `PLEASE ADD YOUR CONFIRMATION` (o confirmación silenciosa) |
| C10 `partial-shipment` | 43P prohibido con una cantidad que no entra en un buque (⚙ más de 60.000 t) o que carga en varios contenedores o buques | Un embarque partido es discrepancia (varios contenedores en un mismo buque y viaje no lo son, art. 31(b), pero el riesgo es la lectura del banco) | Negociar | `43P: ALLOWED.` |
| C11 `transhipment-containers` | 43T prohibido con carga en contenedores | El art. 20(c)(ii) lo permite si todo el viaje va en un solo B/L, pero conviene pedir que se borre | Negociar | `43T: ALLOWED.` |
| C12 `origin-issuer` | Certificado de origen emitido por una cámara o autoridad que no nombra el país de carga | Puede no existir o no emitir ahí | Nota | `CERTIFICATE OF ORIGIN ISSUED BY A CHAMBER OF COMMERCE OR COMPETENT AUTHORITY IN THE COUNTRY OF LOADING.` |

## D. Carta contra contrato (si hay `contract.txt`)

| id | Detecta | Severidad |
|---|---|---|
| D1 `contract-incoterm` | Incoterm de 45A distinto del contrato | Enmendar |
| D2 `contract-ports` | 44E o 44F distintos del contrato | Enmendar |
| D3 `contract-quantity` | Cantidad o tolerancia de 45A distintas del contrato | Enmendar |
| D4 `contract-amount` | 32B + 39A no cubre % provisional × precio × cantidad máxima del contrato | Enmendar |
| D5 `contract-laycan` | Igual que B5 | Enmendar |

## Respuestas (2026-12-07)

Las respondió Alfred, por delegación de Joan. Ya están aplicadas en `lc_checker/review.py` (umbrales arriba de todo, configurables) y con tests en `tests/test_review.py`.

1. **B2:** el default de UCP 600 art. 14(c) es 21 días. Menos de 14 es Negociar; menos de 7, Enmendar. Umbrales configurables.
2. **B4:** en concentrados lo normal es factura provisoria por ~90% contra peso y ensayo en carga, y factura final después del peso y ensayo en destino. Si la carta exige documentos de destino en la presentación principal, queda en Enmendar. Si está armada con dos giros (provisorio contra documentos de carga y saldo contra factura final, con su propio plazo y un vencimiento que lo permita), es Nota. Se detecta por un giro parcial del 90–95% más una cláusula de saldo o factura final con su propio plazo, y un vencimiento (31D) que deja al menos ese plazo después del último embarque (44C); si no lo deja, queda en Enmendar.
3. **C4:** solo aplica a granel; en contenedores no salta. Para granel, Enmendar.
4. **C9:** siempre como Nota. El parámetro de país o banco puede venir después.
5. **Nuevas, todas deterministas:** A8, B6, C10, C11 y C12 (en las tablas). La LOI por documentos faltantes no es una cláusula de la carta: no es un chequeo, solo una línea en el README.

Nota sobre la muestra: el MT700 emitido de `examples/lead-silver-ore` tiene 43P y 43T prohibidos con 5 contenedores, así que la revisión ahora da Negociar (C10 y C11), no Aceptable.

Observación para revisar: C12 sale cuando el emisor no nombra el país de carga. En la muestra, la mercadería es de origen Malawi y carga en Durban (tránsito): un certificado de la cámara de Malawi sería legítimo y aun así sale como Nota. Si conviene, se puede aceptar también el país de origen de 45A.
