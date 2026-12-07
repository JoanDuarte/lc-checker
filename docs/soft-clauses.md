# Revisión del borrador: lista para validar (día 1)

Qué revisa `lc-checker review` sobre un **MT700 en borrador**, desde el lado del vendedor (el trader). Cada punto tiene:

- **Severidad:** **Enmendar** (no aceptar la carta así), **Negociar** (pedir el cambio, pero se puede vivir con él) o **Nota** (tenerlo presente).
- **Detección:** cómo lo encuentra el código, siempre con reglas deterministas y sin LLM.
- **Enmienda propuesta:** el texto en inglés, listo para pedirle al comprador.

**Qué necesito de Joan (media hora):**

1. Tachar lo que sobra y sumar lo que falte.
2. Corregir severidades.
3. Ajustar los umbrales marcados con ⚙.
4. Corregir la redacción de las enmiendas.

Opcional: un archivo `contract.txt` con los términos del contrato (Incoterm, laycan, cantidad y tolerancia, precio, % provisional, puertos). Si existe, se suman los chequeos de la sección D, **carta contra contrato**, que es donde más plata se pierde.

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

## B. Plazos que no cierran

| id | Detecta | Por qué duele | Severidad | Enmienda propuesta |
|---|---|---|---|---|
| B1 `expiry-gap` | 31D − 44C menor que el plazo de 48 | Si embarcás el último día, tenés menos días que los que dice 48 | Negociar | `EXTEND EXPIRY DATE TO <44C + 48 días>.` |
| B2 `short-presentation` | Plazo de 48 menor a ⚙ **10 días** | Certificados de inspección más courier de originales: muy justo | Negociar | `DOCUMENTS TO BE PRESENTED WITHIN 21 DAYS AFTER SHIPMENT DATE.` |
| B3 `expiry-abroad` | Lugar de vencimiento (31D) fuera del país del beneficiario y 41a disponible solo en el banco emisor | Los originales tienen que llegar físicamente al banco del comprador antes del vencimiento | Negociar | `CREDIT AVAILABLE WITH ANY BANK IN <país> BY NEGOTIATION. EXPIRY PLACE: <país>.` |
| B4 `docs-after-arrival` | 46A pide documentos que solo existen después del arribo (peso o calidad en destino, factura final, outturn report) | No se pueden presentar dentro de 48 días del embarque | Enmendar | `CERTIFICATES OF WEIGHT AND QUALITY ISSUED AT LOADING PORT ARE FINAL FOR L/C PURPOSES.` |
| B5 `laycan` (requiere contrato) | 44C anterior al fin del laycan del contrato | Embarque dentro del laycan, pero fuera de la carta | Enmendar | `LATEST SHIPMENT DATE: <fin de laycan>.` |

## C. Incoherencias internas de la carta

| id | Detecta | Por qué duele | Severidad | Enmienda propuesta |
|---|---|---|---|---|
| C1 `tolerance-mismatch` | Tolerancia de cantidad en 45A (por ejemplo ±10%) mayor que la de monto en 39A | Si cargás +10%, no podés cobrar el excedente (art. 30) | Negociar | `AMOUNT TOLERANCE 39A: <x>/<x> TO MATCH QUANTITY TOLERANCE.` |
| C2 `insurance-incoterm` | Certificado de seguro pedido en FOB, CFR, FCA o CPT | Seguro que no está en el precio | Negociar | `DELETE INSURANCE DOCUMENT; INSURANCE COVERED BY APPLICANT.` |
| C3 `bl-to-applicant` | B/L consignado directo al ordenante, o un original enviado directo al ordenante | Perdés el control de la carga antes de cobrar | Enmendar | `B/L MADE OUT TO ORDER OF <banco emisor>. FULL SET TO BE PRESENTED TO BANK.` |
| C4 `charter-party` | Granel ("in bulk") con charter party B/L excluido | La mayoría del granel viaja con charter party: el documento que vas a tener no sirve | Enmendar | `CHARTER PARTY BILLS OF LADING ACCEPTABLE.` |
| C5 `third-party-docs` | "Third party documents not acceptable" con certificados de inspectores exigidos | Contradicción: el certificado lo emite un tercero | Enmendar | `THIRD PARTY DOCUMENTS ACCEPTABLE EXCEPT INVOICE.` |
| C6 `draft-on-applicant` | 42a: girado contra el ordenante | El art. 6(c) lo prohíbe; el pago depende del comprador | Enmendar | `DRAFTS DRAWN ON ISSUING BANK.` |
| C7 `not-irrevocable-or-ucp` | 40A distinto de IRREVOCABLE, o 40E sin UCP | Sin UCP 600 no aplica nada de lo que chequea el resto | Enmendar | `FORM: IRREVOCABLE. APPLICABLE RULES: UCP LATEST VERSION.` |
| C8 `fees-and-charges` | Comisión de discrepancia en 47A y gastos (71D) a cargo del beneficiario | Alimenta el costo de presentar con errores (día 4) | Nota | — |
| C9 `no-confirmation` | 49 WITHOUT | Riesgo banco y país emisor sin cubrir; depende del banco | Nota | `PLEASE ADD YOUR CONFIRMATION` (o confirmación silenciosa) |

## D. Carta contra contrato (si hay `contract.txt`)

| id | Detecta | Severidad |
|---|---|---|
| D1 `contract-incoterm` | Incoterm de 45A distinto del contrato | Enmendar |
| D2 `contract-ports` | 44E o 44F distintos del contrato | Enmendar |
| D3 `contract-quantity` | Cantidad o tolerancia de 45A distintas del contrato | Enmendar |
| D4 `contract-amount` | 32B + 39A no cubre % provisional × precio × cantidad máxima del contrato | Enmendar |
| D5 `contract-laycan` | Igual que B5 | Enmendar |

## Preguntas puntuales para Joan

1. ⚙ B2: ¿10 días es el piso razonable para concentrados embarcados en Durban?
2. B4: ¿la factura final y el peso y la calidad en destino aparecen en cartas reales de concentrados, o la práctica siempre es carga = final para fines de la carta?
3. C4: ¿lo dejamos en Enmendar, o en Negociar cuando la carga es en contenedores?
4. C9: ¿lo mostramos siempre o solo con un parámetro de país o banco?
5. ¿Falta alguna cláusula que hayas visto en cartas de Trafigura o de pares (por ejemplo, la LOI para documentos faltantes o el certificado de origen de cámara específica)?
