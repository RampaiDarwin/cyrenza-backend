# Cyrenza — Conformidad para entidades aseguradoras españolas

**Estado:** BORRADOR (a revisar por abogado español especializado en
LCS / LOSSEAR / Solvencia II + RGPD antes de su distribución a
clientes)
**Fecha:** mayo de 2026
**Ámbito:** Conformidad de la plataforma Cyrenza para entidades
aseguradoras españolas bajo supervisión de la DGSFP — aseguradoras
de ramos generales (mixtas + especializadas), aseguradoras de vida,
entidades de salud, reaseguradoras, mediadores de seguros (corredores
y agentes), mutualidades de previsión social
**Público destinatario:** CISO / DPD / Consejo de Administración /
Responsable de Cumplimiento Normativo del despacho cliente; jurista
interno evaluando soluciones de IA; auditor externo; auditor DGSFP

---

## 1. Resumen ejecutivo

El presente documento describe la posición de conformidad de Cyrenza
respecto de los requisitos regulatorios y profesionales aplicables a
las entidades aseguradoras españolas cuando utilizan una plataforma
de IA para la elaboración de sus entregables del sector asegurador.

Cyrenza ofrece una plataforma SaaS de IA generativa con
especialización sectorial (jurídico, finanzas, seguros, inmobiliario
comercial, inmobiliario residencial, consultoría, marketing,
operaciones empresariales) con más de 187 agentes especializados.

**Marcos regulatorios y profesionales de referencia:**

1. **LCS (Ley 50/1980, de 8 de octubre, de Contrato de Seguro)** —
   ley básica del contrato de seguro español
2. **LOSSEAR (Ley 20/2015, de 14 de julio, de Ordenación, Supervisión
   y Solvencia de las Entidades Aseguradoras y Reaseguradoras)** —
   transposición de Solvencia II
3. **ROSSEAR (Real Decreto 1060/2015, Reglamento de Ordenación,
   Supervisión y Solvencia)** — desarrollo reglamentario LOSSEAR
4. **Real Decreto-Ley 3/2020 — sobre la distribución de seguros y
   reaseguros privados** — transposición IDD
5. **Reglamento Delegado (UE) 2015/35 (Solvencia II)** — directamente
   aplicable
6. **Ley de Mediación de Seguros y Reaseguros Privados** — régimen
   de los mediadores
7. **Ley 10/2010 de Prevención del Blanqueo de Capitales** — para
   las obligaciones LCB-FT aplicables a aseguradoras
8. **RGPD + LOPDGDD (Ley Orgánica 3/2018)** — véase pack ES Legal
   Compliance
9. **Reglamento (UE) 2024/1689 (Reglamento de IA)** — véase ES
   Legal + Anexo III §5(c) ALTO RIESGO para tarificación y
   evaluación de riesgos en seguros de vida y salud
10. **DORA (Reglamento (UE) 2022/2554)** — aplicable desde el 17
    de enero de 2025
11. **UNESPA (Asociación Empresarial del Seguro)** — asociación
    profesional ; condicionados-tipo y mejores prácticas
12. **Real Decreto Legislativo 1/2007 (Texto Refundido de la Ley
    General para la Defensa de los Consumidores y Usuarios — TRLGDCU)** —
    régimen general de protección al consumidor

---

## 2. Marco prudencial y de supervisión (DGSFP + LOSSEAR + Solvencia
II)

### 2.1 Supervisión DGSFP

La **DGSFP (Dirección General de Seguros y Fondos de Pensiones)**,
órgano dependiente del Ministerio de Asuntos Económicos y
Transformación Digital, es la autoridad de supervisión de las
entidades aseguradoras españolas.

Ámbito de supervisión DGSFP:

* Entidades aseguradoras (vida, no vida, mixtas)
* Entidades reaseguradoras
* Mutualidades de previsión social
* Sociedades anónimas de seguros
* Mediadores de seguros (en coordinación con las CCAA para
  determinados aspectos)
* Fondos de pensiones (régimen aparte pero supervisión común)

A diferencia de otros países europeos donde la supervisión es
ejercida por una autoridad independiente (ACPR francesa, BaFin
alemana), la DGSFP española es una dirección general dentro del
Ministerio. Existe debate político sobre la creación de una
autoridad independiente.

### 2.2 LOSSEAR — Implementación de Solvencia II en España

La **Ley 20/2015 (LOSSEAR)** transpone Solvencia II al ordenamiento
jurídico español, vigente desde el 1 de enero de 2016. Desarrollada
por el Real Decreto 1060/2015 (ROSSEAR).

**Arquitectura de 3 pilares:**

* **Pilar 1 — Requisitos cuantitativos** — Capital de Solvencia
  Obligatorio (SCR) + Capital Mínimo Obligatorio (MCR); Provisiones
  técnicas Best-Estimate + Margen de Riesgo; clasificación en
  niveles de fondos propios (Tier 1/2/3)
* **Pilar 2 — Gobernanza + ORSA** — Evaluación Interna de Riesgos
  y de Solvencia (ORSA en su acrónimo inglés); funciones clave
  (gestión de riesgos, cumplimiento, auditoría interna, función
  actuarial)
* **Pilar 3 — Información** — SFCR (Informe sobre la Situación
  Financiera y de Solvencia); RSR (Informe Periódico de Supervisión);
  Plantillas de reporte cuantitativo (QRT)

**Modelo interno vs. fórmula estándar:**
Las aseguradoras pueden solicitar autorización DGSFP para utilizar
modelos internos para el cálculo del SCR en lugar de la fórmula
estándar (mayor coste pero mayor sensibilidad al riesgo).

**Reforma actual — Reforma Solvencia II 2024-2026:**
La reforma europea (aplicable 2026/2027) introduce:
* Reducción del Margen de Riesgo
* Ajustes al Volatility Adjustment y Matching Adjustment
* Refuerzo del principio de proporcionalidad para aseguradoras
  pequeñas y medianas

### 2.3 Impacto en el despliegue de Cyrenza

Cyrenza está concebida como plataforma de IA de apoyo a la
producción de entregables profesionales por las entidades
aseguradoras, sin sustituir su responsabilidad regulatoria o
profesional.

**Consideraciones prudenciales esenciales:**

1. **Externalización en el sentido del art. 67 LOSSEAR + art. 124
   ROSSEAR** — el uso de Cyrenza puede calificarse como externalización
   de funciones críticas o importantes. Circular DGSFP sobre
   externalización (en aplicación de las Directrices EIOPA sobre
   externalización a proveedores de servicios cloud) — directamente
   aplicable.
   * Evaluación requerida: ¿el uso de Cyrenza constituye «externalización
     de función crítica o importante» (que activa la notificación
     DGSFP + derechos de auditoría)?
   * Cyrenza proporciona DPA estándar y cláusulas contractuales
     conformes a las exigencias DGSFP + Directrices EIOPA

2. **Registro de externalizaciones** — conforme a las exigencias
   prudenciales, las externalizaciones críticas deben documentarse
   en un registro central. Cyrenza proporciona plantilla de
   registro.

3. **Circulares DGSFP sobre gobernanza de TI** — exigencias
   pertinentes en materia de gobernanza IT para aseguradoras:
   * Estrategia TI y gobernanza TI
   * Seguridad de la información
   * Gestión y calidad de los datos
   * Desarrollo de aplicaciones
   * Operación TI y continuidad de negocio
   * Externalizaciones (en particular cloud)

4. **Conformidad DORA (desde enero 2025)** — DORA se aplica a
   entidades aseguradoras que superen 500 M€ de primas y a
   mediadores por encima de umbrales determinados. Los DPA
   Cyrenza incluyen cláusulas contractuales DORA (artículo 30
   DORA para proveedores externos de TIC, notificación de
   subcontratistas, derechos de auditoría, derecho de salida).

5. **Secreto profesional + confidencialidad** — las entidades
   aseguradoras y mediadores están sujetos a obligaciones de
   confidencialidad en relación con asegurados y la información
   sobre riesgos. Los mecanismos Cyrenza apoyan el cumplimiento.

### 2.4 Expectativas DGSFP sobre IA en el sector asegurador

* **Plan Estratégico de Supervisión DGSFP 2024-2026** — incluye
  línea de trabajo sobre supervisión de IA en aseguradoras
* **EIOPA — Lignes directrices sobre gobernanza IA en seguros** —
  en elaboración; consulta abierta
* **Posición UNESPA sobre IA** — compromiso sectorial y mejores
  prácticas

Cyrenza aporta:
* **Gestión del riesgo de modelo** — marcadores de procedencia
  (PROV), agentes de revisión (Reviewer), indicadores de confianza,
  registros de auditoría
* **Explicabilidad** — todas las afirmaciones se vinculan a sus
  fuentes; crítico para usos asegurativos como suscripción y
  evaluación de siniestros
* **Supervisión humana** — ninguna decisión totalmente automatizada
  sobre prestaciones aseguradoras o decisiones de suscripción sin
  validación actuarial

---

## 3. LCS (Ley 50/1980) — Ley de Contrato de Seguro

### 3.1 Estructura de la LCS

La **Ley 50/1980, de Contrato de Seguro (LCS)**, aunque ha
experimentado modificaciones, mantiene la estructura básica
desde su promulgación. Es la norma central del derecho asegurativo
español.

**Artículos esenciales:**

* **Art. 10 LCS — Deber de declaración** — el tomador debe declarar
  al asegurador, antes de la conclusión del contrato y de acuerdo
  con el cuestionario, todas las circunstancias por él conocidas
  que puedan influir en la valoración del riesgo
* **Art. 16 LCS — Obligación de comunicar la agravación del riesgo**
  durante la vigencia del contrato
* **Art. 19 LCS — Falsa declaración** — rescisión del contrato +
  retención de la prima si dolo o culpa grave
* **Art. 23 LCS — Prescripción** — 2 años para acciones derivadas
  del contrato de seguro de daños; 5 años para acciones derivadas
  del contrato de seguro de personas (de modo notable más generosa
  que la francesa de 2 años)
* **Art. 73 LCS — Seguro de responsabilidad civil + claims-made**
  — base temporal de cobertura ; jurisprudencia clave del TS sobre
  cobertura retroactiva en responsabilidad civil profesional
* **Art. 76 LCS — Acción directa** — el perjudicado puede actuar
  directamente contra el asegurador del responsable civil; principio
  fundamental del derecho asegurativo español
* **Art. 76 LEC — Litisconsorcio** — frecuente acumulación procesal
  asegurador + asegurado

### 3.2 Cláusulas limitativas vs. cláusulas delimitadoras del riesgo
— art. 3 LCS

**Distinción jurisprudencial española distintiva:**

El artículo 3 LCS impone formalidades estrictas para las **cláusulas
limitativas** de los derechos del asegurado:

* **Las cláusulas limitativas DEBEN aparecer destacadas DE MODO
  ESPECIAL en la póliza (negrita, tipo distinto)**
* **Las cláusulas limitativas DEBEN ser específicamente aceptadas
  por escrito** por el tomador (firma específica del tomador en
  la cláusula)
* Sin destacado especial + firma específica = cláusula no oponible
  al asegurado (inaplicable)

**Cláusulas delimitadoras del riesgo** (que definen el ámbito
objetivo del seguro, no que limiten derechos) NO están sujetas
al mismo régimen formal estricto.

**Jurisprudencia del Tribunal Supremo:**
La Sala Civil del TS ha desarrollado un cuerpo jurisprudencial
extenso sobre la distinción limitativa vs. delimitadora:
* STS (Sala 1ª) 853/2006, de 11 de septiembre — criterios de
  distinción
* STS 273/2016, de 22 de abril — aplicación en seguros de vida
* STS 1/2024, de 9 de enero — desarrollos recientes

**Importancia práctica:**
El reviewer Cyrenza verifica esta distinción al preparar análisis
de pólizas o redactar opiniones de cobertura.

### 3.3 Impacto en Cyrenza

Para la elaboración de entregables relativos a contratos de seguro
españoles, Cyrenza tiene en cuenta:
* El agente reviewer `system-reviewer-insurance` (con controles
  específicos ES) verifica la consideración de las cláusulas
  limitativas + delimitadoras
* Los modelos de pólizas y condicionados generales tienen en
  cuenta las exigencias del art. 3 LCS
* La información precontractual se genera en español para los
  consumidores españoles

---

## 4. LOSSEAR — Sobreposición de Solvencia II

### 4.1 Estructura específica

La transposición de Solvencia II vía LOSSEAR + ROSSEAR integra
ciertas especificidades españolas:

* **Régimen unificado** — LOSSEAR aplica a aseguradoras y
  reaseguradoras (incluidas mutualidades de previsión social)
* **Mutualidades de previsión social** — régimen específico dentro
  del marco LOSSEAR; previsión social complementaria al sistema
  público
* **Art. 67 LOSSEAR** — régimen de externalización de funciones
  críticas o importantes
* **Art. 65 LOSSEAR** — sistema de gobierno; políticas escritas
  obligatorias
* **Art. 66 LOSSEAR** — cuatro funciones clave

### 4.2 Circulares DGSFP

* **Circular DGSFP 1/2017 sobre control financiero**
* **Circular DGSFP sobre gobernanza** — alineada con expectativas
  EIOPA
* **Resolución DGSFP de 22 de diciembre de 2015** — reglas de
  mercado por categoría
* **Comunicación DGSFP sobre IA** — desarrollo en curso

---

## 5. Gestión de siniestros — Intereses moratorios art. 20 LCS

### 5.1 El régimen DISTINTIVO del art. 20 LCS

**El artículo 20 LCS es el régimen MÁS PUNITIVO de Europa para
el retraso en el pago de siniestros.**

El art. 20 LCS establece intereses de demora a cargo del asegurador
en caso de retraso injustificado en el pago de la indemnización:

* **Primeros dos años desde la fecha del siniestro** — interés
  legal del dinero incrementado en 50 % (por defecto, en torno
  al 4-6 % anual según periodo)
* **A partir del segundo año** — interés del **20 % anual**
  (sustancialmente punitivo)

**Aplicación estricta por el Tribunal Supremo:**
* Aplicación incluso cuando el asegurador ofreció pago con
  diferencias razonables sobre el reclamado (criterio estricto)
* La causa exonerativa sólo aplica si el retraso es debido a causa
  justificada o no imputable al asegurador (interpretación
  restrictiva — STS 251/2007)
* El interés del 20 % aplica sobre la indemnización principal +
  los intereses ya devengados (compounded) — efecto multiplicador
  significativo
* STS (Sala Civil) 234/2018, de 10 de mayo — desarrollos recientes

### 5.2 Exenciones limitadas

Las únicas exenciones admitidas por la jurisprudencia:
* Causas no imputables al asegurador (acción del asegurado
  obstaculizando peritación)
* Necesidad razonable de investigación (interpretación restrictiva)
* Suspensión por consignación judicial

### 5.3 Impacto operativo

El régimen art. 20 LCS hace **crítica** la gestión diligente de
siniestros para los aseguradores españoles. Cyrenza apoya:
* El agente reviewer verifica el cumplimiento del régimen art. 20
  LCS en análisis de siniestros
* Los modelos de comunicaciones a asegurados consideran el plazo
  art. 20 + las consecuencias del retraso
* Los registros de auditoría documentan el historial de gestión
  de siniestros para fundar cualquier defensa de causa justificada

### 5.4 ADR — Servicio de Reclamaciones DGSFP + Defensor del Cliente

* **Servicio de Reclamaciones DGSFP** — instancia de queja
  administrativa para asegurados ante la DGSFP
* **Defensor del Cliente del Asegurador** — figura interna en
  cada aseguradora, normado por la Orden ECO/734/2004
* No hay un médiateur sectorial unificado como en Francia
* Vías judiciales civiles + administrativas combinadas

---

## 6. Marco de conducta + acción directa

### 6.1 Acción directa (art. 76 LCS)

España tiene un régimen de **acción directa** del perjudicado
contra el asegurador del responsable civil amplio:

* Aplicable obligatoriamente en:
  * Seguro Obligatorio del Automóvil (SOA)
  * Responsabilidad civil profesional de determinadas profesiones
  * Determinadas pólizas obligatorias
* Aplicable contractualmente en general en seguros de RC
* Litisconsorcio frecuente con el asegurado
* Excepciones del asegurador limitadas (art. 76 LCS — sólo causas
  posteriores al siniestro inoponibles al perjudicado)

Implicación para Cyrenza: los livrables de gestión de siniestros
deben considerar la posibilidad de acción directa y los efectos
prácticos.

### 6.2 SOA — Seguro Obligatorio del Automóvil

* Régimen especial regulado por el Texto Refundido de la Ley sobre
  Responsabilidad Civil y Seguro en la Circulación de Vehículos
  a Motor (Real Decreto Legislativo 8/2004)
* Baremo legal de indemnización por daños personales (Ley 35/2015)
* Ofertas motivadas obligatorias dentro de plazos legales
* Penalizaciones específicas por incumplimiento

### 6.3 Régimen de los mediadores — RD-Ley 3/2020

* Transposición de la IDD a través del RD-Ley 3/2020
* Categorías: corredor de seguros, agente de seguros (exclusivo o
  vinculado), operadores de banca-seguros
* Registro DGSFP + autoridades autonómicas
* Obligaciones precontractuales reforzadas
* Tests de idoneidad para productos complejos

---

## 7. PBC para el sector asegurador

### 7.1 Ámbito de aplicación

Las entidades aseguradoras son **sujetos obligados** en aplicación
de la **Ley 10/2010 de Prevención del Blanqueo de Capitales y de
la Financiación del Terrorismo** para:
* Seguros de vida con elemento de ahorro
* Planes de pensiones
* Capitalización
* Determinados productos de prestación garantizada

Las aseguradoras de ramos generales (no vida) sin componente de
ahorro **no son** en general sujetos obligados.

### 7.2 Obligaciones de diligencia debida

* Identificación del cliente (KYC)
* Análisis de riesgo
* Diligencia debida reforzada para operaciones de mayor riesgo
* Comunicación de operaciones sospechosas al SEPBLAC
* Conservación de datos durante 10 años (art. 25 Ley 10/2010 —
  más extenso que el régimen francés de 5 años)

### 7.3 Aportación Cyrenza

Cyrenza apoya la conformidad PBC de las aseguradoras a través de
flujos KYC estructurados, evaluación de riesgos y filtrado de
sanciones. La comunicación de operaciones sospechosas al SEPBLAC
sigue siendo responsabilidad del Órgano de Control Interno + el
representante ante el SEPBLAC del asegurador.

### 7.4 Conservación

Conforme al art. 25 Ley 10/2010: 10 años de conservación de la
documentación KYC tras la finalización de la relación de negocio.

---

## 8. Reglamento de IA — Especificidades del sector asegurador

### 8.1 Aplicación a las entidades aseguradoras

Reglamento (UE) 2024/1689 de IA — según el ámbito concernido:

* **Aplicación de alto riesgo (Anexo III §5(c))** — sistemas de IA
  destinados a la evaluación del riesgo y a la fijación de precios
  en relación con seguros de vida y de salud: **ALTO RIESGO**
* Las aplicaciones en seguros de daños (tarificación no vida) no
  están en general clasificadas como alto riesgo (salvo si se
  extienden a la tarificación sanitaria)

Para el despliegue de Cyrenza en el sector asegurador:
* **Cyrenza es integrador GPAI (art. 25)** — sin clasificación de
  alto riesgo propia
* **El responsable del despliegue (entidad aseguradora) de Cyrenza**
  para tarificación vida/salud puede caber clasificación alto
  riesgo — obligaciones adicionales:
  * Evaluación de impacto sobre los derechos fundamentales (FRIA,
    art. 27)
  * Supervisión humana (art. 14)
  * Documentación de incidentes graves (art. 73)
  * Validación actuarial de los modelos

### 8.2 DGSFP como autoridad nacional del Reglamento IA para
aseguradoras

* La DGSFP coordina con las demás autoridades españolas
  competentes (AEPD, AESIA — Agencia Española de Supervisión de
  IA, CNMV)
* Las expectativas específicas DGSFP se desarrollarán mediante
  circulares y consultas (en coherencia con las exigencias
  Solvencia II existentes)

---

## 9. Residencia de datos + alojamiento

### 9.1 Regiones disponibles para aseguradoras españolas

* **Madrid** — `eu-south-2` (opción por defecto para clientes
  españoles cuando esté disponible)
* **París** — `eu-west-3` (opción)
* **Frankfurt** — `eu-central-1` (opción)
* **Dublín** — `eu-west-1` (opción)

### 9.2 Transferencias de datos fuera de la UE

Por defecto, ninguna transferencia de datos fuera de la UE. Opt-in
del tenant posible para inferencia IA en proveedores de modelos
internacionales. Conformidad Schrems II completa.

### 9.3 Categorías de datos específicas del sector asegurador

Las entidades aseguradoras tratan categorías especiales de datos
de carácter personal (art. 9 RGPD):
* Datos de salud (vida, salud, decesos, accidentes)
* Datos genéticos / biométricos (limitado en España)
* Antecedentes penales (evaluación de riesgos)

Los clientes Cyrenza deben asegurar las bases jurídicas adecuadas
(art. 9 RGPD, secreto profesional, autorización AEPD cuando
proceda).

---

## 10. Certificaciones + auditorías

* **SOC 2 Type II** — auditoría anual; informe disponible bajo NDA
* **ISO 27001:2022** — vigente
* **ISO 27018:2019** — vigente
* **ENS (Esquema Nacional de Seguridad — Real Decreto 311/2022)**
  — categoría ALTA en evaluación; objetivo Q4 2026 (relevante
  para tratamiento de datos de aseguradoras españolas críticas)
* **ENS Categoría MEDIA** — disponible
* **Conformidad DORA** (Reglamento (UE) 2022/2554, desde enero
  2025)
* **Conformidad con las Directrices EIOPA sobre externalización al
  cloud** — documentada

---

## 11. Disposiciones contractuales

En el Master Service Agreement (MSA) para aseguradoras españolas:

1. **Contrato de externalización en el sentido del art. 67 LOSSEAR
   + art. 124 ROSSEAR** — si el uso de Cyrenza constituye una
   externalización de funciones críticas o importantes:
   * Apoyo a la notificación DGSFP
   * Derechos de auditoría DGSFP
   * Notificación de subcontratistas
   * Procedimientos de escalado y continuidad
2. **Derechos de auditoría** — anual por el cliente + ad-hoc en
   caso de causa justificada
3. **Localización de datos** — Madrid o UE por defecto;
   compromiso contractual
4. **Cláusulas contractuales conformes DORA** (para aseguradoras
   sujetas a DORA)
5. **Derechos de resolución** + **Portabilidad de datos** +
   **Devolución**
6. **Seguro** — RC profesional + cyber + violaciones de datos con
   límites adaptados al mercado

---

## 12. Lista de verificación para abogado externo especializado en
seguros

| # | Punto de verificación | Estado |
|---|---|---|
| 1 | Exactitud de las referencias a la LCS y LOSSEAR | A verificar |
| 2 | Conformidad con plazos de prescripción art. 23 LCS (2/5 años) | A verificar |
| 3 | Coherencia con circulares DGSFP sobre externalización + Directrices EIOPA | A verificar |
| 4 | Adecuación de las disposiciones del contrato de externalización (art. 67 LOSSEAR) | A verificar |
| 5 | Conformidad contractual DORA (desde enero 2025; según tamaño del asegurador) | A verificar |
| 6 | Exactitud de los umbrales PBC para aseguradoras (Ley 10/2010) | A verificar |
| 7 | Adecuación de la conformidad al Reglamento IA (clasificación alto riesgo Anexo III §5(c)) | A verificar |
| 8 | Coherencia con posiciones DGSFP sobre IA y futuras Directrices EIOPA | A verificar |
| 9 | Adecuación de las disposiciones de confidencialidad (secreto profesional asegurador) | A verificar |
| 10 | Tratamiento adecuado de cláusulas limitativas vs. delimitadoras (art. 3 LCS) | A verificar |
| 11 | Cobertura régimen art. 20 LCS (intereses moratorios) en flujos de gestión de siniestros | A verificar |
| 12 | Tratamiento de la acción directa (art. 76 LCS) en livrables RC | A verificar |
| 13 | Conformidad de las certificaciones (ENS Alta cible) | A verificar |
| 14 | Validación de las disposiciones contractuales MSA | A verificar |
| 15 | Adecuación del tratamiento de datos de salud (art. 9 RGPD + secreto + ENS) | A verificar |

---

## 13. Anexos

### Anexo A — Glosario

* **DGSFP** — Dirección General de Seguros y Fondos de Pensiones
* **LCS** — Ley 50/1980, de Contrato de Seguro
* **LOSSEAR** — Ley 20/2015 de Ordenación, Supervisión y Solvencia
  de las Entidades Aseguradoras y Reaseguradoras
* **ROSSEAR** — Real Decreto 1060/2015, Reglamento de Ordenación
* **EIOPA** — European Insurance and Occupational Pensions Authority
* **DORA** — Digital Operational Resilience Act (Reglamento (UE)
  2022/2554)
* **UNESPA** — Asociación Empresarial del Seguro
* **IDD** — Insurance Distribution Directive ; transpuesta vía
  RD-Ley 3/2020
* **SEPBLAC** — Servicio Ejecutivo de la Comisión de Prevención
  del Blanqueo de Capitales
* **AEPD** — Agencia Española de Protección de Datos
* **AESIA** — Agencia Española de Supervisión de la Inteligencia
  Artificial
* **DPD** — Delegado de Protección de Datos
* **DPA** — Data Processing Agreement / Contrato de Encargo del
  Tratamiento
* **TIA** — Transfer Impact Assessment
* **ENS** — Esquema Nacional de Seguridad (Real Decreto 311/2022)
* **SOA** — Seguro Obligatorio del Automóvil
* **ORSA** — Own Risk and Solvency Assessment
* **SCR / MCR** — Capital de Solvencia Obligatorio / Capital
  Mínimo Obligatorio
* **TS / TC / AN** — Tribunal Supremo / Tribunal Constitucional /
  Audiencia Nacional

### Anexo B — Contactos

* **DPD Cyrenza** — comunicado en el DPA
* **Equipo de seguridad Cyrenza** — comunicado en el contrato
  marco
* **Procedimientos de emergencia (incidente de seguridad)** —
  hotline 24/7 comunicada en el DPA

---

## English Summary

This document is the Spanish Insurance compliance narrative for
Cyrenza, the AI platform serving Spanish insurance firms supervised
by DGSFP — life + non-life insurers, complementary health
insurers, reinsurers, mutualidades de previsión social (mutual
provident societies), insurance brokers (corredores) and agents
(agentes).

**Frameworks addressed:**

1. **Insurance contract law** — LCS (Ley 50/1980 de Contrato de
   Seguro); Real Decreto Legislativo 8/2004 (compulsory motor);
   TRLGDCU (consumer protection)
2. **Insurance supervision** — DGSFP (Dirección General de Seguros
   y Fondos de Pensiones); LOSSEAR (Ley 20/2015) Solvency II
   implementation; ROSSEAR (RD 1060/2015) regulatory development;
   3-pillar Solvency II framework; 2026/2027 Solvency II Reform
   anticipated
3. **Outsourcing** — art. 67 LOSSEAR + art. 124 ROSSEAR; DGSFP
   Circulares; EIOPA Guidelines on outsourcing to cloud service
   providers
4. **DORA** — applicable from January 2025 to insurance firms
   over €500M premiums + intermediaries above thresholds
5. **AML/CFT** — Ley 10/2010 for life insurers, capitalisation
   contracts, retirement products (NOT for non-life-only); 10-year
   retention (longer than France or Germany); SEPBLAC reporting
6. **AI Act compliance** — life-/health-insurance pricing (Annex
   III §5(c)) classified HIGH RISK; FRIA + human oversight +
   actuarial validation required for deployers
7. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO
   27018:2019; ENS High target Q4 2026 (Spanish national security
   scheme — relevant for critical insurer data processing)

**Spain-specific notes:**

* **Article 20 LCS — INTERESES DE DEMORA — most punitive penalty
  framework in Europe for delayed claim payment** — interest at
  +50% statutory rate for first 2 years, 20% per annum thereafter,
  applied with strict TS interpretation; Cyrenza reviewer flags
  any claims-handling artifact that fails to consider art. 20
  exposure
* **Article 3 LCS — cláusulas limitativas vs. delimitadoras del
  riesgo** — limiting clauses must be HIGHLIGHTED in special
  format AND specifically signed by insured; failure renders
  unenforceable; Cyrenza reviewer enforces this distinction in
  policy and coverage analyses
* **Article 76 LCS — acción directa** — broader direct action of
  injured third party against insurer than other jurisdictions;
  mandatory in motor + selected professional indemnity
* **Article 23 LCS — prescription** — 2 years for non-life claims
  (similar to France); 5 years for life claims (more generous than
  France's uniform 2-year)
* **Mutualidades de previsión social** — distinctive Spanish
  cooperative provident structure within LOSSEAR framework
* **Strong autonomous-community considerations** — particularly
  Catalan and Basque insurance brokers + mutuals
* **DGSFP is a Ministry directorate, NOT independent authority** —
  unlike ACPR (FR) or BaFin (DE); ongoing political debate on
  creating independent supervisor
* **No US-style bad-faith damages framework**; art. 20 LCS provides
  the punitive-interest equivalent
* **DGSFP classifies Cyrenza usage as outsourcing** under art. 67
  LOSSEAR; contractual provisions support DGSFP notification +
  audit rights + subprocessor notification + exit strategy
* **DORA contractual provisions (Art. 30) embedded in DPA from
  January 2025** (for DORA-applicable insurers)
* **Special category data (health, biometric)** handled per Art.
  9 GDPR + LOPDGDD + ENS High certification path

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Matter-level isolation + ethical walls for sensitive case
  management
* Default hosting in `eu-south-2` (Madrid) when available, otherwise
  `eu-west-3` (Paris); EU-only by default
* Foundation model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to
  source

**Contractual representations:**

* Outsourcing agreement compliant with art. 67 LOSSEAR + art. 124
  ROSSEAR + DGSFP Circulares + EIOPA Guidelines
* Hosting commitment in chosen region; no transfer outside EU
  without explicit opt-in
* No reuse of tenant data for training (foundation models OR
  Cyrenza)
* DORA-compliant contract clauses for ICT-third-party-provider
  obligations (DORA-applicable insurers)
* Annual client right-to-audit + ad-hoc audit rights for DGSFP
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for breach of
  insurance secrecy + personal data breaches

**Status:** DRAFT — outside Spanish insurance-law counsel review
pending. Verification checklist (15 items) provided in section 12.

**Date:** May 2026
