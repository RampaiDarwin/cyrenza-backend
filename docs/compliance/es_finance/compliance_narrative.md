# Cyrenza — Cumplimiento para prestadores españoles de servicios financieros (banca de inversión, gestión de activos, PE/VC)

**Estado:** BORRADOR (a validar por abogado español especializado en
derecho bancario y financiero + protección de datos antes de la
distribución a clientes)
**Fecha del borrador:** Mayo de 2026
**Ámbito:** Conformidad de la plataforma Cyrenza para prestadores
españoles de servicios financieros supervisados por la CNMV (Comisión
Nacional del Mercado de Valores) y el Banco de España — bancos de
inversión (empresas de servicios de inversión — ESI), sociedades
gestoras de instituciones de inversión colectiva (SGIIC), sociedades
gestoras de entidades de inversión colectiva de tipo cerrado (SGEIC),
fondos de Private Equity / Venture Capital (entidades de capital-riesgo),
boutiques de M&A, asesores de banca de inversión
**Audiencia objetivo:** RSI / DPD / Consejero Delegado / Responsable
de Cumplimiento (RCN); jurista interno que evalúa soluciones de IA;
auditor de cuentas; inspector de la CNMV / Banco de España

---

## 1. Resumen ejecutivo

Este documento describe la postura de cumplimiento de Cyrenza frente
a las exigencias regulatorias y profesionales aplicables a los
prestadores españoles de servicios financieros que utilicen una
plataforma de inteligencia artificial para la producción de
prestaciones financieras destinadas a sus clientes.

Cyrenza ofrece una plataforma SaaS de IA generativa especializada
por verticales sectoriales (jurídica, financiera, seguros, inmobiliario
comercial, inmobiliario residencial, consultoría, marketing,
operaciones empresariales) con más de 187 agentes especialistas.

**Marcos regulatorios y profesionales de referencia:**

1. **Ley 6/2023, de 17 de marzo, de los Mercados de Valores y de los
   Servicios de Inversión (LMVSI)** — sustituye la antigua LMV
   (Real Decreto Legislativo 4/2015); marco maestro del mercado de
   valores español, transposición de MiFID II + MiFIR
2. **Real Decreto 814/2023, de 8 de noviembre** — desarrolla la LMVSI;
   régimen de empresas de servicios de inversión, conducta de mercado,
   abuso de mercado, requisitos organizativos
3. **Reglamento (UE) 596/2014 (MAR — Reglamento sobre el Abuso del
   Mercado)** — directamente aplicable; LMVSI proporciona la
   superposición nacional
4. **Reglamento (UE) 2017/1129 (Reglamento de Folletos)** —
   directamente aplicable
5. **MiFID II (Directiva 2014/65/UE) + MiFIR (Reglamento (UE) 600/2014)**
   — transposición en derecho español a través de LMVSI + RD 814/2023
6. **Ley 35/2003, de 4 de noviembre, de Instituciones de Inversión
   Colectiva (LIIC)** + **RD 1082/2012** — régimen de IIC + sociedades
   gestoras
7. **Ley 22/2014, de 12 de noviembre, de entidades de capital-riesgo**
   — régimen de fondos PE / VC
8. **Ley 10/2014, de 26 de junio, de ordenación, supervisión y solvencia
   de entidades de crédito (LOSSEC)** + **RD 84/2015** — régimen
   prudencial bancario; supervisión Banco de España + BCE (MUS)
9. **Código de Buen Gobierno de las Sociedades Cotizadas (CNMV, junio
   2020 — actualizado)** — recomendaciones gobierno corporativo;
   principio de cumplir o explicar
10. **Real Decreto-ley 19/2018 + Ley 5/2019** — pagos + crédito
    inmobiliario (relevante para boutiques M&A inmobiliarias)
11. **Ley 10/2010, de 28 de abril, de prevención del blanqueo de
    capitales y de la financiación del terrorismo (LPBC)** + **RD
    304/2014** — antiblanqueo; SEPBLAC; conservación 5 años
12. **Reglamento (UE) 2022/2554 (DORA — Digital Operational Resilience
    Act)** — aplicable desde el 17 de enero de 2025; transposición
    nacional vía CNMV + Banco de España
13. **RGPD + LOPDGDD (Ley Orgánica 3/2018)** — protección de datos
    (véase pack es_legal)
14. **Reglamento (UE) 2024/1689 (Reglamento de IA)** — véase pack
    es_legal + suplemento finanzas a continuación (Anexo III §5(b)
    crédito + §5(c) seguros)

---

## 2. Marco prudencial — CNMV + Banco de España

### 2.1 Arquitectura de supervisión española

* **CNMV (Comisión Nacional del Mercado de Valores)** — supervisor
  del mercado de valores, ESI, IIC, capital-riesgo, conducta de
  mercado y abuso de mercado
* **Banco de España** — supervisor prudencial bancario; coopera con
  el BCE en el Mecanismo Único de Supervisión (MUS) para entidades
  significativas
* **DGSFP (Dirección General de Seguros y Fondos de Pensiones)** —
  aseguradoras + fondos de pensiones
* **SEPBLAC (Servicio Ejecutivo de la Comisión de Prevención del
  Blanqueo de Capitales)** — Unidad de Inteligencia Financiera
* **AESIA (Agencia Española de Supervisión de Inteligencia Artificial)**
  — primera agencia nacional de IA en la UE; sede en A Coruña;
  competente en materia de IA en sectores no específicamente regulados
* **CNMC (Comisión Nacional de los Mercados y la Competencia)** —
  competencia
* Cooperación CNMV-Banco de España formalizada en intercambios
  regulares; el BCE supervisa entidades de crédito significativas

### 2.2 Implicaciones del despliegue de Cyrenza

Cyrenza se concibe como una plataforma de IA que asiste a los
prestadores financieros en la producción de sus prestaciones
profesionales, sin sustituir su responsabilidad regulatoria o
profesional. Las prestaciones producidas con Cyrenza siguen siendo
las del prestador financiero, que asume la totalidad de la
responsabilidad regulatoria.

**Consideraciones regulatorias principales:**

1. **Externalización (outsourcing) — art. 193 LMVSI + RD 814/2023
   + Circular CNMV** — la utilización de Cyrenza puede calificar
   como externalización de funciones esenciales o importantes según
   el ámbito. La Circular CNMV 7/2008 sobre externalización (con
   actualizaciones) y las EBA Guidelines on Outsourcing Arrangements
   (EBA/GL/2019/02) son los referentes.
   * Evaluación requerida: ¿El uso de Cyrenza constituye
     "externalización de funciones esenciales o importantes"?
   * Si la respuesta es afirmativa, la CNMV / Banco de España disponen
     de derechos de auditoría + notificación previa + examen de los
     contratos
   * Cyrenza ofrece un DPA estandarizado con derechos/obligaciones
     conformes a las exigencias de la CNMV / Banco de España + EBA
     Guidelines

2. **Registro de externalizaciones** — conforme a las EBA Guidelines
   + ESMA + Circular CNMV, todas las externalizaciones materiales
   deben inscribirse en un registro central. Cyrenza facilita una
   plantilla de inscripción + metadatos requeridos.

3. **Marco DORA (desde enero 2025)** — DORA establece exigencias
   uniformes para la resiliencia operativa digital de las entidades
   financieras. Los contratos Cyrenza (DPA) integran las cláusulas
   contractuales obligatorias del art. 30 DORA:
   * Descripción precisa de funciones y servicios TIC prestados
   * Lugar de ejecución de funciones/servicios
   * Condiciones de modificación o resolución
   * Seguridad de la información (integridad, confidencialidad)
   * Disponibilidad, rendimiento, capacidad
   * Cooperación con autoridades competentes
   * Derechos de acceso, inspección, auditoría
   * Notificación de incidentes TIC graves
   * Derecho de resolución + medidas de salida

4. **Confidencialidad + secreto profesional (art. 248 LMVSI — secreto
   sobre las operaciones; art. 82 Ley 10/2014 — secreto bancario)** —
   los prestadores financieros están sujetos a un secreto profesional
   reforzado. Los mecanismos de Cyrenza (aislamiento multi-tenant,
   cifrado, no reutilización de datos para entrenamiento de modelos)
   apoyan el cumplimiento de esta obligación.

### 2.3 Expectativas de la CNMV y del Banco de España sobre la IA

La CNMV y el Banco de España han formulado expectativas sobre el
uso de la IA en el sector financiero:

* **CNMV — Comunicado sobre la utilización de modelos de inteligencia
  artificial en los mercados de valores (febrero 2024)** — principios
  de gobernanza, validación, supervisión humana, explicabilidad
* **Banco de España — Documentos de trabajo sobre IA + ML** — análisis
  regulatorio y supervisor
* **AESIA — Estrategia Nacional de Inteligencia Artificial (ENIA)** —
  marco general; primer estado miembro UE con autoridad nacional de IA
* **EIOPA + ESMA + EBA Joint Guidelines** sobre IA en el sector
  financiero — en elaboración

Cyrenza apoya:
* **Gestión de riesgos de modelo** — marcadores de provenance (PROV),
  agentes revisores, indicadores de confianza, registros de auditoría
* **Explicabilidad** — todas las afirmaciones se vinculan a sus fuentes
* **Supervisión humana** — sin decisiones puramente automatizadas con
  efectos jurídicos / regulatorios; todas las salidas exigen
  verificación humana

---

## 3. Cumplimiento MAR + abuso de mercado

### 3.1 MAR (Reglamento (UE) 596/2014) directamente aplicable

MAR es directamente aplicable en España; la LMVSI + RD 814/2023
aportan los complementos nacionales.

**Áreas cubiertas:**
* Operaciones de iniciado (art. 14 + 8 MAR)
* Información privilegiada + publicación (art. 17 MAR + art. 226 ss.
  LMVSI + RD 814/2023)
* Manipulación de mercado (art. 12 + 15 MAR)
* Operaciones de directivos (art. 19 MAR + LMVSI)

### 3.2 Implicaciones para el despliegue de Cyrenza

1. **Protección de la información privilegiada** — al utilizar Cyrenza
   para expedientes de fusión-adquisición, OPV, reestructuración, etc.,
   se aplican las normas MAR sobre información privilegiada. Los
   mecanismos Cyrenza (aislamiento multi-tenant, acceso a nivel de
   asunto, barreras de información) apoyan el cumplimiento.

2. **Lista de iniciados (art. 18 MAR)** — los prestadores financieros
   deben mantener listas de iniciados. Los registros de auditoría
   Cyrenza apoyan la documentación del acceso a información
   privilegiada.

3. **Períodos cerrados (closed periods) — art. 19 MAR** — 30 días
   antes de la publicación de cuentas anuales y semestrales. El uso
   de Cyrenza para la preparación de comunicaciones debe tener en
   cuenta estos períodos.

4. **Comunicaciones privilegiadas (Hechos Relevantes / Otra Información
   Relevante) — art. 226 LMVSI** — la CNMV opera a través del BME
   (Bolsas y Mercados Españoles) para la publicación. El uso de
   Cyrenza para preparar comunicaciones debe preservar la
   confidencialidad hasta la publicación.

### 3.3 Barreras de información (murallas chinas)

Cyrenza ofrece mecanismos nativos para la implementación de barreras
de información:

* **Aislamiento multi-tenant** a nivel de plataforma (PostgreSQL
  Row-Level Security + aislamiento por tenant en Weaviate + cifrado
  por tenant)
* **Acceso a nivel de asunto** dentro del mismo tenant — crítico para
  la separación de equipos asesores (p. ej., compradora vs vendedora
  en M&A; aseguradora vs analista en una OPV)
* **Registro de auditoría inmutable** — todos los accesos
  inter-asuntos quedan documentados en un registro inmutable
* **Validación por el Responsable de Cumplimiento** para el
  levantamiento de la barrera

---

## 4. Prevención del blanqueo de capitales (PBC / LPBC)

### 4.1 Ámbito para los prestadores financieros

Los prestadores financieros españoles son "sujetos obligados" en el
sentido del **art. 2.1 Ley 10/2010 LPBC** con obligaciones PBC
exhaustivas:

* Identificación formal del cliente (KYC) — art. 3 LPBC
* Identificación del titular real — art. 4 LPBC
* Diligencia debida + propósito y naturaleza de la relación — art. 5
  LPBC
* Aplicación de medidas reforzadas en relaciones de mayor riesgo —
  art. 11-16 LPBC
* Aplicación de medidas simplificadas en bajos riesgos — art. 9-10
  LPBC
* Comunicación al SEPBLAC (Unidad de Inteligencia Financiera
  española) de operaciones sospechosas — art. 18 LPBC
* Análisis de riesgo + manual interno + Órgano de Control Interno
  (OCI) — art. 26-31 LPBC
* Conservación documental — art. 25 LPBC (5 años desde la finalización
  de la relación de negocios; ampliable a 10 años por la CNMV / Banco
  de España)

Autoridad de supervisión: SEPBLAC + CNMV (servicios de inversión +
gestión de activos) + Banco de España (entidades de crédito) +
DGSFP (seguros).

### 4.2 Aportación de Cyrenza al cumplimiento PBC

* **KYC estructurado** — los agentes `legal-client-onboarding` y
  `finance-client-onboarding` producen fichas KYC estructuradas
  con verificaciones estándar (PEP, sanciones, listas consolidadas
  UE + ONU + OFAC)
* **Evaluación de riesgo** — herramientas de análisis para la
  clasificación del riesgo de blanqueo del cliente (bajo / estándar /
  alto)
* **Documentación de las diligencias** — pistas de auditoría
  automáticas para cada diligencia efectuada
* **Filtrado de sanciones** — integración opcional con bases
  consolidadas (UE, OFAC, ONU)

**IMPORTANTE:** Cyrenza no sustituye el juicio del Responsable de
Cumplimiento / Órgano de Control Interno respecto a la calificación
de una situación como sospechosa. La comunicación al SEPBLAC sigue
siendo una decisión interna del prestador.

### 4.3 Conservación de datos PBC

Conforme al **art. 25 LPBC**, los sujetos obligados deben conservar
los documentos de identificación y de transacción durante **5 años**
desde la finalización de la relación de negocios (ampliable a 10
años en supuestos particulares por las autoridades supervisoras).

Cyrenza configura automáticamente un período de retención de 5 años
para fichas KYC + documentos de diligencia PBC, con bloqueo contra
la supresión prematura.

---

## 5. Régimen de OPA — Real Decreto 1066/2007 + LMVSI

Para el uso de Cyrenza en transacciones M&A con objetivos cotizados:

* **Art. 130 LMVSI + RD 1066/2007 — OPA obligatoria** al alcanzar el
  30% del capital con derecho a voto, o por aumento adicional una vez
  alcanzado dicho umbral
* **Art. 5 RD 1066/2007 — OPA voluntaria** — autorización CNMV; folleto
  explicativo
* **Art. 28 RD 1066/2007 — deber de pasividad del consejo durante el
  período de OPA** (frustration rule), con excepciones tasadas
* **Art. 47 LMVSI + RD 1066/2007 — venta forzosa (squeeze-out) +
  derecho de venta (sell-out)** al 90% del capital con derecho de voto
* **Código de Buen Gobierno de las Sociedades Cotizadas (CNMV)** —
  recomendaciones específicas de gobierno corporativo durante OPAs

Cyrenza apoya los workflows de OPA mediante:
* Revisor especializado (`system-reviewer-finance-ma` con contenido
  específico ES)
* Plantillas para folletos CNMV, cartas de compromiso, fairness
  opinions, informes del consejo
* Gestión de información privilegiada vía barreras de información

---

## 6. Reglamento de IA (AI Act) — Especificidades del sector financiero

### 6.1 Aplicación a los prestadores financieros

Reglamento (UE) 2024/1689 — según el ámbito de aplicación:

* **Aplicación de alto riesgo (Anexo III §5(b))** — sistemas de IA
  para evaluar la solvencia o establecer la calificación crediticia
  de personas físicas (excepto sistemas de detección de fraude):
  **ALTO RIESGO**
* **Aplicación de alto riesgo (Anexo III §5(c))** — sistemas de IA
  para evaluación de riesgos + tarificación en seguros de vida + salud:
  **ALTO RIESGO**

Para el despliegue de Cyrenza en el sector financiero:
* **Cyrenza es integrador GPAI (art. 25)** — sin clasificación de alto
  riesgo propia
* **El usuario (deployer) de la plataforma Cyrenza** para evaluación
  crediticia o asesoramiento en inversión puede entrar en la
  clasificación de alto riesgo — entonces se imponen obligaciones
  adicionales:
  * Evaluación de impacto sobre los derechos fundamentales (FRIA,
    art. 27)
  * Supervisión humana (art. 14)
  * Documentación de incidentes graves (art. 73)

### 6.2 AESIA + CNMV + Banco de España como autoridades nacionales del
Reglamento de IA

* **AESIA** es la autoridad coordinadora nacional para el Reglamento
  de IA (primera agencia nacional de IA de la UE; sede A Coruña,
  operativa desde 2024)
* **CNMV + Banco de España** son las autoridades sectoriales para los
  sistemas de IA desplegados en el sector financiero, en coordinación
  con AESIA y la AEPD (protección de datos)
* Comunicaciones conjuntas y guías sectoriales en elaboración

---

## 7. Residencia de datos + alojamiento

### 7.1 Regiones disponibles para los prestadores españoles

* **Madrid** — `eu-south-2` (por defecto para tenants españoles, en
  línea con las expectativas CNMV / Banco de España sobre residencia
  de datos)
* **Madrid AWS Local Zone** — opción
* **París** — `eu-west-3` (opción de respaldo)
* **Frankfurt** — `eu-central-1` (opción)
* **Dublín** — `eu-west-1` (opción para fondos cross-border con
  estructura ICAV / SICAV irlandesa)

### 7.2 Transferencias fuera de la UE

Por defecto, ninguna transferencia fuera de la UE. Opciones:
* **Inferencia transfronteriza** mediante opt-in del tenant
  (`cross_border_inference_consent`) para modelos no disponibles en
  región UE
* Plena conformidad Schrems-II (TIA realizada; CCT + medidas técnicas
  suplementarias)

### 7.3 Riesgo de concentración de proveedores cloud

Exigencias CNMV + Banco de España + EBA para evitar el riesgo de
concentración:
* Estrategia Cyrenza multi-cloud (Google Cloud + AWS + opciones Azure)
* Estrategia de salida documentada en el DPA
* Portabilidad de datos garantizada en formatos estándar (JSON, CSV,
  DOCX, XLSX)

### 7.4 Esquema Nacional de Seguridad (ENS)

El **ENS** (RD 311/2022) es de aplicación a los prestadores que
ofrezcan servicios al sector público español (incluidas las entidades
financieras participadas por el ICO o por administraciones
autonómicas). Cyrenza dispone de hoja de ruta para certificación
ENS Categoría Alta (objetivo Q4 2026).

---

## 8. Certificaciones + auditorías

* **SOC 2 Type II** — auditoría anual; informe disponible bajo NDA
* **ISO 27001:2022** — vigente
* **ISO 27018:2019** — vigente
* **ENS (Esquema Nacional de Seguridad) Categoría Alta** — en
  evaluación; objetivo Q4 2026 (relevante para prestadores que
  trabajan con el sector público español, ICO, FROB)
* **CCN-STIC + Certificación Centro Criptológico Nacional** —
  hoja de ruta 2027
* **Conformidad DORA** (Reglamento (UE) 2022/2554; en vigor enero
  2025)
* **Conformidad EBA GL/2019/02** sobre externalización
* **Pen-test trimestral** — por tercero externo cualificado
* **Auditoría anual ISO 27001 + 27018** — por organismo certificador
  acreditado por ENAC

---

## 9. Disposiciones contractuales

En el Master Service Agreement (MSA) para los prestadores españoles:

1. **Acuerdo de externalización conforme al art. 193 LMVSI + RD
   814/2023 + Circular CNMV** — cuando el uso de Cyrenza constituye
   una externalización material:
   * Apoyo a notificaciones CNMV / Banco de España
   * Derechos de auditoría CNMV + Banco de España + BCE (cuando
     proceda)
   * Notificación de subcontratación posterior
   * Procedimientos de escalada + emergencia
2. **Derechos de auditoría** — anuales por el cliente + ad-hoc por
   motivo legítimo
3. **Localización de datos** — Madrid por defecto; compromiso
   contractual
4. **Cláusulas contractuales conformes a DORA** (para entidades
   financieras)
5. **Derechos de resolución** + **portabilidad de datos** + **transición**
   conforme a las exigencias CNMV / Banco de España / EBA
6. **Seguro** — RC profesional + ciber + brecha de datos con límites
   adaptados al mercado

---

## 10. Lista de verificación para abogado-asesor externo

| # | Punto a verificar | Estado |
|---|---|---|
| 1 | Exactitud de las referencias LMVSI + RD 814/2023 + Circular CNMV | A verificar |
| 2 | Coherencia con la práctica reciente de implementación MAR | A verificar |
| 3 | Coherencia con las expectativas CNMV / Banco de España sobre externalización | A verificar |
| 4 | Adecuación de las cláusulas contractuales de externalización (ESI + SGIIC + SGEIC) | A verificar |
| 5 | Conformidad contractual DORA (desde enero 2025) | A verificar |
| 6 | Conformidad con las EBA Guidelines + ESMA sobre externalización | A verificar |
| 7 | Exactitud de los umbrales + plazos LPBC (Ley 10/2010) | A verificar |
| 8 | Adecuación de la conformidad con el Reglamento de IA (clasificación de alto riesgo) | A verificar |
| 9 | Coherencia con las expectativas CNMV + Banco de España sobre IA + AESIA | A verificar |
| 10 | Adecuación de las cláusulas de confidencialidad (art. 248 LMVSI + art. 82 LOSSEC) | A verificar |
| 11 | Mecanismos de barreras de información para conflictos multi-mandato | A verificar |
| 12 | Conformidad de las certificaciones (ENS Categoría Alta + objetivos CCN-STIC) | A verificar |
| 13 | Validación de las cláusulas contractuales del MSA (limitación de responsabilidad, seguro) | A verificar |
| 14 | Adecuación de los procedimientos de reversibilidad (30 días supresión vs exigencias CNMV) | A verificar |
| 15 | Protección de transferencias cross-border (en particular ES-US para proveedores de modelos US) | A verificar |

---

## 11. Anexos

### Anexo A — Glosario

* **CNMV** — Comisión Nacional del Mercado de Valores
* **Banco de España** — supervisor prudencial bancario
* **DGSFP** — Dirección General de Seguros y Fondos de Pensiones
* **SEPBLAC** — Servicio Ejecutivo de la Comisión de Prevención del
  Blanqueo de Capitales (FIU España)
* **AESIA** — Agencia Española de Supervisión de Inteligencia
  Artificial (primera agencia nacional de IA de la UE)
* **AEPD** — Agencia Española de Protección de Datos
* **CNMC** — Comisión Nacional de los Mercados y la Competencia
* **LMVSI** — Ley 6/2023 de los Mercados de Valores y de los Servicios
  de Inversión
* **LIIC** — Ley 35/2003 de Instituciones de Inversión Colectiva
* **LOSSEC** — Ley 10/2014 de ordenación, supervisión y solvencia de
  entidades de crédito
* **LPBC** — Ley 10/2010 de prevención del blanqueo de capitales y de
  la financiación del terrorismo
* **ESI** — Empresa de Servicios de Inversión
* **SGIIC** — Sociedad Gestora de Instituciones de Inversión Colectiva
* **SGEIC** — Sociedad Gestora de Entidades de Inversión Colectiva
  de tipo cerrado
* **MAR** — Reglamento (UE) 596/2014 (Market Abuse Regulation)
* **MiFID II** — Markets in Financial Instruments Directive II
* **DORA** — Digital Operational Resilience Act (Reglamento (UE)
  2022/2554)
* **EBA / ESMA / EIOPA** — European Banking / Securities and Markets /
  Insurance and Occupational Pensions Authority
* **MUS** — Mecanismo Único de Supervisión (BCE)
* **OCI** — Órgano de Control Interno (PBC)
* **RCN** — Responsable de Cumplimiento Normativo
* **DPD** — Delegado de Protección de Datos
* **DPA** — Data Processing Agreement / Acuerdo de Encargo de Tratamiento
* **TIA** — Transfer Impact Assessment
* **ENS** — Esquema Nacional de Seguridad
* **OPV / OPA** — Oferta Pública de Venta / Adquisición
* **ICO** — Instituto de Crédito Oficial
* **FROB** — Fondo de Reestructuración Ordenada Bancaria

### Anexo B — Coordenadas

* **DPD Cyrenza** — comunicado en el DPA
* **Equipo de seguridad Cyrenza** — comunicado en el contrato marco
* **Procedimiento de emergencia (incidente de seguridad)** — línea
  directa 24/7 comunicada en el DPA

---

## English Summary

This document is the Spanish Finance compliance narrative for Cyrenza,
the AI platform serving Spanish financial-services firms supervised
by CNMV (Comisión Nacional del Mercado de Valores) and Banco de
España — investment banks, asset managers (SGIIC, SGEIC), PE/VC
firms, M&A advisers, corporate-finance boutiques.

**Frameworks addressed:**

1. **Securities + investment-services law** — Ley 6/2023 LMVSI
   (Securities Markets and Investment Services Act, replacing former
   LMV); RD 814/2023 implementing regulation; Ley 35/2003 LIIC
   (Collective Investment); Ley 22/2014 (Capital-Risk Entities);
   Ley 10/2014 LOSSEC (Banking)
2. **Market conduct** — MAR (EU 596/2014) + LMVSI national overlay;
   MiFID II + MiFIR; insider information; ad-hoc disclosure (Hechos
   Relevantes via BME); chinese walls; closed periods
3. **Outsourcing** — art. 193 LMVSI + RD 814/2023; CNMV Circular
   7/2008 (with updates); EBA Outsourcing Guidelines 2019/02; DORA
   (in force 17 January 2025) for digital operational resilience
4. **Corporate governance** — Código de Buen Gobierno de las
   Sociedades Cotizadas (CNMV, June 2020 — updated); comply-or-explain
5. **AML** — Ley 10/2010 LPBC; SEPBLAC reporting; 5-year retention
   (extendable to 10 by supervisory authorities)
6. **Takeovers** — RD 1066/2007 + LMVSI; 30% mandatory bid;
   90% squeeze-out / sell-out; passivity rule during bid period
7. **AI Act compliance** — credit-scoring (Annex III §5(b)) + life-/
   health-insurance pricing (Annex III §5(c)) classified HIGH RISK;
   FRIA + human oversight + serious-incident documentation required
   for deployers
8. **AI sectoral oversight** — Spain hosts AESIA, the first national
   AI agency in the EU (A Coruña); financial-sector AI applications
   coordinated between AESIA, CNMV, Banco de España, AEPD
9. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO 27018:2019;
   ENS (National Security Framework) Categoría Alta target Q4 2026
   (critical for public-sector-adjacent finance entities); CCN-STIC
   roadmap 2027

**Spain-specific notes:**

* CNMV + Banco de España classify Cyrenza usage as outsourcing per
  LMVSI art. 193 / RD 814/2023; contractual provisions support CNMV
  + Banco de España + ECB (when applicable) audit rights, subprocessor
  notification, exit strategy
* DORA contractual provisions (Art. 30 — ICT third-party providers,
  subcontractor notification, audit rights, exit right) embedded in
  DPA from January 2025
* Madrid (`eu-south-2`) is default region for Spanish tenants;
  cross-border to US blocked by default; opt-in via tenant parameter
* AESIA, the first national AI authority in the EU, coordinates with
  CNMV + Banco de España for sector-specific AI applications
* ENS Categoría Alta is on the 2026 roadmap, particularly relevant
  for finance entities serving the Spanish public sector (ICO, FROB,
  autonomous-region agencies)

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Matter-level isolation + Information Barriers (Chinese walls) for
  conflict-of-interest management — critical for sell-side / buy-side /
  underwriter / researcher separation
* Default hosting in `eu-south-2` (Madrid); EU-only by default
* Foundation model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to source

**Contractual representations:**

* Outsourcing agreement compliant with art. 193 LMVSI + RD 814/2023
  + CNMV Circulars
* Hosting commitment in chosen region; no transfer outside EU without
  explicit opt-in
* No reuse of tenant data for training (foundation models OR Cyrenza)
* DORA-compliant contract clauses for ICT-third-party-provider
  obligations
* Annual client right-to-audit + ad-hoc audit rights for CNMV +
  Banco de España + ECB
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for breach of
  banking secrecy + personal data breaches

**Status:** DRAFT — outside Spanish banking-law counsel review pending.
Verification checklist (15 items) provided in section 10.

**Date:** May 2026
