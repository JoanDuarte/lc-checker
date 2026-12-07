# Plan: de "comparar dos papeles" a herramienta de trade ops (7 días)

## La idea en una línea

Hoy lc-checker revisa la presentación cuando los documentos ya existen y el error ya está hecho. La profundidad está en **cubrir todo el ciclo de la carta desde el lado del trader**:

1. revisar el borrador antes de aceptarlo;
2. seguir las enmiendas;
3. chequear el juego completo de documentos;
4. decir qué hacer con cada error y cuánto cuesta;
5. demostrar con números que funciona.

Un Head of AI arma en 10 minutos un "LLM que compara un PDF con otro". Lo que no arma en 10 minutos es el criterio de operaciones de commodities, ni una evaluación que muestre cuándo la herramienta se equivoca.

## Qué sumo, en orden de valor

**1. Revisión del borrador antes de aceptarlo (lo más fuerte).** Entra el MT700 en borrador. Sale una lista de cláusulas peligrosas, cada una con el texto de enmienda propuesto, listo para mandar al comprador o al banco. Revisa:

- **Soft clauses:** certificado de inspección firmado por el comprador; documentos que solo emite el comprador; "operativa tras aviso del ordenante"; pago sujeto a aprobación del comprador.
- **Plazos imposibles:** 44C contra laycan; 44C + 48 contra 31D; vencimiento en el país del comprador.
- **Incoherencias:** seguro pedido en una venta FOB/CFR; B/L consignado al comprador (perdés el control de la carga); charter party B/L prohibido para granel.
- **Riesgos específicos de concentrados:** factura provisional al 90% y final después del ensayo; WMT/DMT y humedad; descripción de 45A tan precisa que el certificado de calidad no puede calzar.

Este módulo muestra que entiendo el negocio, no solo UCP 600.

**2. Enmiendas MT707.** Aplica las enmiendas en orden sobre el MT700 y chequea los documentos contra la carta vigente. Respeta el art. 10: no se acepta una enmienda en parte, y se puede aceptar una y rechazar la siguiente. Es poco código y es justo donde se equivocan las planillas.

**3. Juego completo cruzado.** Agrega a lo que ya existe:

- precintos, marcas y cantidad de bultos iguales en B/L, packing list y certificado de peso;
- notify y consignatario según 46A;
- notación on board con fecha cuando el B/L no es "shipped";
- art. 22 (charter party);
- cantidad seca contra húmeda;
- monto contra factura provisional (art. 18 y 30).

**4. Qué hacer con cada error y cuánto cuesta.** Cada hallazgo trae:

- la acción: reemitir (y quién: naviera, inspector o nosotros), pedir enmienda o pedir waiver;
- días estimados;
- el costo: comisión de discrepancia más el costo financiero de cobrar tarde, calculado como monto × tasa × días / 360.

El reporte cierra con "si presentás así, te cuesta ≈ USD X y Y días". Las tarifas son supuestos configurables y lo digo en la pantalla. Este número es el que entiende un trader.

**5. Evaluación publicada.** Son 25 a 30 casos, cada uno con sus errores esperados etiquetados. Mido precisión y recall por regla y por tipo de error y publico la tabla en el README. Los casos salen de dos fuentes:

- un **mutador** que toma 3 juegos base (plomo/plata CIF, cobre FOB, uno de petróleo con LOI) y planta errores conocidos;
- **8 a 10 casos trampa escritos a mano antes de tocar el código**, para no evaluarme con mis propias reglas: variaciones que ISBP permite (abreviaturas, términos generales, "Shanghai" contra "Shanghai Port, China") y que no deberían marcarse.

Las dos métricas importan: un falso positivo le cuesta credibilidad a ops tanto como un error que se escapa.

**6. PDF con trazabilidad.** Claude extrae los campos usando citations sobre el PDF. Cada dato muestra la página y la frase de donde salió, y se resalta en la vista del documento. Uso la cita en vez de una "confianza" inventada por el modelo, que no está calibrada. Un dato es *verificado* si la cita aparece literal en el texto del PDF y coincide con los otros documentos, y *dudoso* si no. Los mismos casos de la evaluación se corren en versión PDF para medir cuánto pierde la extracción frente al texto.

**7. Diseño y MCP (cierre).**

- **shadcn/ui:** aplico el design system y la maqueta aprobados. Se compila a estático y sigue entrando en el Worker de Cloudflare.
- **MCP:** un servidor chico con tres herramientas: `review_lc_draft`, `apply_amendments` y `check_presentation`. Es medio día y lo muestra usable desde Claude.

## Datos: de dónde salen

- **Reglas:** UCP 600, ISBP 821 y art. 10 para enmiendas. Son de la ICC y tienen copyright: cito artículos y no copio texto.
- **Formatos MT700 y MT707:** los campos están documentados públicamente. Los mensajes de trade (MT7xx) siguen en MT; la migración a ISO 20022 queda afuera.
- **Soft clauses y riesgos de concentrados:** literatura de trade finance y práctica de mercado. **Joan revisa la lista el día 1**: es la parte donde su criterio vale más que el mío.
- **Tarifas:** rangos de tarifarios públicos de bancos (comisión de discrepancia, enmienda) y una tasa de fondeo de referencia. Todo configurable y marcado como supuesto.
- **Casos y PDF:** todos sintéticos. No hay juegos reales públicos porque son confidenciales. Genero los PDF desde los casos (HTML a PDF) y hago además una versión "escaneada" con rotación y ruido, para que la extracción no sea trivial. Si Joan consigue documentos reales anonimizados, entran a la evaluación aparte, sin publicarlos.

## Día por día

| Día | Entrega |
|---|---|
| 1 | Revisión del borrador: reglas de soft clauses, plazos e incoherencias, con texto de enmienda propuesto. Un caso de borrador de ejemplo. Joan valida la lista de cláusulas. |
| 2 | Terminar la revisión del borrador (concentrados, laycan) y sumar MT707: aplicar en orden, art. 10, carta vigente. |
| 3 | Juego completo cruzado: precintos, marcas, bultos, notify/consignatario, on board, charter party, WMT/DMT, factura provisional. |
| 4 | Acción y costo por hallazgo, más el total "si presentás así". Primeros 8 a 10 casos trampa escritos a mano. |
| 5 | Mutador, 25 a 30 casos, script de evaluación y tabla de precisión/recall en el README. Corregir lo que la evaluación encuentre. |
| 6 | PDF: generación (limpio y "escaneado"), extracción con citas, estado verificado/dudoso, evaluación de los casos en PDF. |
| 7 | UI con shadcn según la maqueta (vista de documento con el dato resaltado), MCP, README y guion de video actualizados. |

**Línea de corte:** si algo se atrasa, el día 7 pierde primero el MCP y después la vista de documento resaltada. Los días 1 a 5 no se recortan, porque son la profundidad.

**Necesito de vos:** la maqueta y el design system antes del día 6, y media hora el día 1 para validar las soft clauses.

## Qué queda afuera

- **Otros tipos de crédito:** stand-by (ISP98), URDG, eUCP y documentos electrónicos.
- **Integraciones:** ISO 20022 y MT798 (plataformas banco-corporativo); integración con bancos, ERP o CTRM.
- **Más reglas UCP:** firmas y autenticación; transporte multimodal y aéreo (art. 19, 23 y 24); certificados de origen con requisitos por país.
- **Producto:** usuarios, login y persistencia; OCR de manuscritos.
- **Asesoría legal:** sigue siendo una pre-revisión. Decide el banco.
