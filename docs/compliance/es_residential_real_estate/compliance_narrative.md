# Cyrenza — Cumplimiento normativo para los actores españoles del mercado inmobiliario residencial (agencias inmobiliarias, agentes, peritos tasadores)

**Estado:** BORRADOR (a revisar por abogado español especializado en
derecho inmobiliario + arrendamientos urbanos + prevención del
blanqueo de capitales antes de su difusión a clientes)
**Fecha:** Mayo de 2026
**Ámbito de aplicación:** Cumplimiento de la plataforma Cyrenza para
los actores españoles del sector inmobiliario residencial — agencias
inmobiliarias inscritas en los registros autonómicos correspondientes
(API Catalunya, AICAT País Valencià, etc.) o no obligatoriamente
inscritas según comunidad ; Agentes Inmobiliarios titulados (API,
GIPE, RAIC) ; administradores de fincas colegiados ; sociedades
de tasación homologadas por el Banco de España (RD 775/1997)
**Destinatarios:** Director / responsable de cumplimiento de la
empresa cliente ; Delegado de Protección de Datos (DPO) ; SEPBLAC
declarante ; auditor externo ; autoridad de tutela (AEPD / Comunidad
Autónoma / SEPBLAC / Ministerio de Vivienda)

---

## 1. Resumen ejecutivo

Este documento describe la postura de cumplimiento de Cyrenza con
respecto a los requisitos normativos y profesionales aplicables a
los actores españoles del mercado inmobiliario residencial que
utilizan una plataforma de IA para la elaboración de servicios de
intermediación, gestión de alquileres, valoración, expedientes
comerciales y documentos de apoyo contractual.

Cyrenza es una plataforma SaaS de IA generativa especializada por
sector. El ámbito Inmobiliario Residencial comprende agentes
especializados en valoración (CMA / Análisis Comparativo de
Mercado), transacción (compraventa + alquiler), gestión de
alquileres, administración de fincas y vigilancia del mercado.

**Marcos regulatorios y profesionales:**

1. **Real Decreto 1294/2007** — regulación de los Colegios
   Profesionales de Agentes de la Propiedad Inmobiliaria (API)
2. **Ley 12/2023, de 24 de mayo, por el derecho a la vivienda**
   — reforma integral del mercado del alquiler ; zonas de mercado
   residencial tensionado ; índice de referencia de precios del
   alquiler
3. **Ley 29/1994, de 24 de noviembre, de Arrendamientos Urbanos
   (LAU)** — régimen de los arrendamientos de vivienda + uso
   distinto de vivienda
4. **Código Civil arts. 1445-1525** — compraventa
5. **Código Civil arts. 1462-1473** — perfeccionamiento de la
   compraventa + transmisión de la propiedad
6. **Real Decreto Hipotecario** + **Ley Hipotecaria** —
   Registro de la Propiedad
7. **Real Decreto Legislativo 1/1992 + Texto Refundido de la Ley
   del Suelo y Rehabilitación Urbana (RDL 7/2015)** — ordenación
   urbanística
8. **Texto Refundido de la Ley del Catastro Inmobiliario (RDL
   1/2004)** — Catastro
9. **Ley 49/1960, de 21 de julio, sobre Propiedad Horizontal
   (LPH)** — régimen de comunidades de propietarios
10. **Real Decreto 235/2013** — Certificado de Eficiencia Energética
    (CEE) obligatorio
11. **Real Decreto 390/2021** — actualización CEE + nuevo
    procedimiento básico
12. **Decreto 141/2012 + similares autonómicos** — Cédula de
    habitabilidad (Catalunya, Comunitat Valenciana, Illes Balears,
    Asturias, Cantabria, Murcia, Navarra, La Rioja)
13. **Ley 10/2010, de 28 de abril, de prevención del blanqueo
    de capitales y de la financiación del terrorismo** — agentes
    inmobiliarios sujetos obligados
14. **Real Decreto 304/2014** — Reglamento PBC/FT
15. **RGPD + Ley Orgánica 3/2018, de 5 de diciembre, de Protección
    de Datos Personales y garantía de los derechos digitales
    (LOPDGDD)** — protección de datos (ver ES Legal Compliance Pack)
16. **Reglamento (UE) 2024/1689 (Reglamento IA)** — ver ES Legal
    Compliance Pack
17. **Orden ECO/805/2003** — normas de valoración de bienes
    inmuebles + RD 775/1997 sociedades de tasación

---

## 2. Regulación de agentes inmobiliarios

### 2.1 Marco general — APIs + agentes libres

España presenta un modelo regulatorio **dual**:

* **Agentes de la Propiedad Inmobiliaria (API)** — colegiados ;
  RD 1294/2007 ; titulación y colegiación voluntaria salvo en
  determinadas comunidades autónomas
* **Agentes inmobiliarios libres** — desde RD-Ley 4/2000
  (liberalización Aznar), no es necesaria titulación profesional
  para ejercer en la mayoría de comunidades autónomas

### 2.2 Registros autonómicos obligatorios

Algunas comunidades autónomas exigen **inscripción registral
obligatoria**:

* **Catalunya — AICAT** (Agents Immobiliaris de Catalunya), Decret
  12/2010 + Llei 18/2007 — inscripción obligatoria ; capital +
  garantía + seguro RC ; formación continua
* **País Valencià — Decret 199/2017** — Registre d'Agents
  d'Intermediació Immobiliària
* **Madrid — REIM** (Registro de Agentes Inmobiliarios)
  voluntario
* **Andalucía — RAGIA** (Registro de Agentes Inmobiliarios)
  desde 2024

### 2.3 Garantías profesionales

Para agentes inscritos en registros autonómicos:
* **Garantía financiera** (típicamente 60.000 € – 600.000 €
  según comunidad y volumen)
* **Seguro de responsabilidad civil profesional** (mínimos
  variables)
* **Capacidad profesional acreditada** (titulación o experiencia
  + formación)

### 2.4 Honorarios y mandato

* **Honorarios libres** — sin techo legal nacional (a diferencia
  de Francia)
* **Mandato escrito** recomendado (no obligatorio en todas las
  CCAA)
* **Cataluña — Llei 18/2007 art. 55** — exclusividad limitada en
  el tiempo
* **Información transparente** sobre comisiones obligatoria desde
  Ley 12/2023

### 2.5 Soporte Cyrenza

* Agente `residential-listing-agent` produce contratos de mandato
  conforme a las normas autonómicas aplicables
* Agente `residential-leasing-agent` aplica las normas LAU + Llei
  18/2007 (Cataluña) según el régimen autonómico
* Reviewer-especialista `system-reviewer-residential-re` checklist
  ES marca como bloqueante:
  * Mandatos sin información sobre comisiones
  * Mandatos en Cataluña / Comunitat Valenciana sin alta en
    registros AICAT / RAII

---

## 3. Mecánica de transmisión + adquisición inmobiliaria

### 3.1 Escritura pública — Notariado obligatorio

La **escritura pública** (notarial) es **obligatoria** para:
* Compraventa inmobiliaria — art. 1280.1 CC + art. 633 CC
  (donaciones)
* Constitución / modificación / extinción de derechos reales
  inscribibles
* Constitución de sociedades civiles que aporten inmuebles

Los **contratos privados** de compraventa son **válidos inter
partes** pero no permiten la inscripción en el Registro de la
Propiedad sin elevación a escritura pública.

### 3.2 Transmisión de la propiedad — Sistema de doble título

Sistema **título + modo** (art. 609 CC) :
* **Título** — contrato (compraventa, donación, permuta)
* **Modo** — entrega (traditio) — la entrega de la cosa transmite
  la propiedad

La **inscripción en el Registro de la Propiedad** es **declarativa**
(no constitutiva, salvo hipoteca y otros casos específicos).

### 3.3 Registro de la Propiedad

Sistema regulado por la **Ley Hipotecaria** (Decreto de 8 de
febrero de 1946) y el **Reglamento Hipotecario** (Decreto 14
febrero 1947) :
* Inscripción **declarativa** en general
* **Inscripción constitutiva** para hipoteca, derecho de superficie,
  censo, retracto convencional
* **Principios** : publicidad, legalidad, prioridad temporal,
  legitimación, fe pública registral (art. 34 LH protección del
  tercero hipotecario)
* **Nota simple** y **certificación registral** consultables para
  due diligence

### 3.4 Cédula de habitabilidad (CCAA-específica)

**Obligatoria** en determinadas comunidades autónomas para
transmisión y arrendamiento de viviendas:

| Comunidad | Régimen |
|---|---|
| Catalunya | Decret 141/2012 — obligatoria (vigencia 15-25 años) |
| Comunitat Valenciana | Decret 12/2023 — obligatoria (Licencia Segunda Ocupación) |
| Illes Balears | Decret 145/1997 — obligatoria |
| Asturias | Decreto 39/1998 — obligatoria |
| Cantabria | Decreto 141/1991 — obligatoria |
| Murcia | Orden 1/2007 — obligatoria |
| Navarra | Decreto Foral 142/2004 — obligatoria |
| La Rioja | Decreto 51/2002 — obligatoria |
| Madrid | NO obligatoria — Licencia 1ª Ocupación |
| Andalucía | NO obligatoria — Licencia Ocupación |
| País Vasco | NO obligatoria |

### 3.5 Soporte Cyrenza

* Agente `residential-property-due-diligence` extrae notas simples
  + verifica cédula de habitabilidad por CCAA
* Reviewer marca como bloqueante:
  * Compraventas en Catalunya sin cédula de habitabilidad vigente
  * Arrendamientos en Comunitat Valenciana sin Licencia 2ª Ocupación

---

## 4. Marco fiscal — inmobiliario residencial

### 4.1 Impuesto sobre Transmisiones Patrimoniales (ITP)

Sobre transmisión de inmueble usado (segunda mano) entre
particulares:
* **Tributo cedido** a las Comunidades Autónomas — tipos variables
  6% – 11%

| Comunidad Autónoma | Tipo ITP general |
|---|---|
| Madrid | 6% |
| Andalucía | 7% |
| Cataluña | 10% (hasta 1 M€) / 11% (>1 M€) |
| Comunitat Valenciana | 10% |
| Galicia | 10% |
| Asturias | 8% / 9% / 10% (escalado) |
| País Vasco | 4% (tipo único) |
| Navarra | 6% |
| Illes Balears | 8%/9%/10%/11%/13% (escalado) |
| Canarias | 6,5% |
| Aragón | 8% / 9% / 10% (escalado) |
| Castilla y León | 8% / 10% (>250k) |
| Castilla-La Mancha | 9% |
| Extremadura | 8% / 10% / 11% (escalado) |
| Murcia | 8% |
| La Rioja | 7% |
| Cantabria | 9% (general) / 10% (>300k) |

### 4.2 IVA + AJD (vivienda nueva)

Para vivienda nueva (primera transmisión):
* **IVA reducido 10%** sobre el valor de la vivienda
* **AJD** (Actos Jurídicos Documentados) — 0,5% – 2,5% según CCAA
* **Reducciones** para vivienda protegida (4% IVA) y familias
  numerosas (algunas CCAA)

### 4.3 Fiscalidad del arrendamiento

* **Rendimientos del capital inmobiliario** (IRPF) — base general
  ; reducción 60% sobre rendimiento neto **arrendamiento de vivienda
  habitual** (Ley 12/2023 actualización: reducción aumentada hasta
  90% en zonas tensionadas con rebaja > 5%, 70% para nuevos
  arrendamientos, 60% reducción base)
* **Plusvalía municipal (IIVTNU)** — Impuesto sobre el Incremento
  del Valor de los Terrenos de Naturaleza Urbana ; reformado tras
  STC 182/2021 ; ahora con dos métodos de cálculo (real vs objetivo)
* **Plusvalía IRPF** — ganancia patrimonial 19%-28% (estatal
  + autonómico)
* **Exención** vivienda habitual mayores 65 años + reinversión
  vivienda habitual

### 4.4 IBI + impuestos locales

* **IBI** (Impuesto sobre Bienes Inmuebles) — propietario al 1
  enero ; tipo municipal sobre valor catastral (entre 0,4% y
  1,1% suelo urbano)
* **Tasa de basuras** + **vado** (locales con cochera)
* **Impuesto sobre patrimonio** — patrimonio neto > 700.000 €
  (variable por CCAA — Madrid bonifica al 100% ; Cataluña sin
  bonificación)

---

## 5. Derecho de arrendamientos — LAU + Ley 12/2023

### 5.1 Ley 29/1994 LAU — régimen residencial

La **Ley 29/1994 de Arrendamientos Urbanos (LAU)** regula los
arrendamientos urbanos:

* **Arrendamiento de vivienda** — régimen tuitivo
* **Arrendamiento para uso distinto de vivienda** — régimen más
  flexible (oficinas, locales)

**Vivienda habitual — duración:**
* **Plazo mínimo legal** : 5 años (arrendador persona física) o
  7 años (arrendador persona jurídica) — Ley 12/2023 reforzando
  plazos
* **Prórroga obligatoria anual** hasta plazo mínimo
* **Prórroga tácita** : 3 años adicionales (PF) / sin prórroga
  tácita (PJ)
* **Preaviso del arrendatario** : 1 mes (mínimo 6 meses cumplidos)
* **Recuperación por arrendador** : motivos limitados (necesidad
  vivienda propia o familiar de 1er grado, separación / divorcio
  judicialmente acordada)

**Fianza:**
* **1 mensualidad** vivienda + **2 mensualidades** uso distinto
  vivienda (art. 36 LAU)
* Depositada en organismos autonómicos (INCASOL Catalunya, Cámara
  Madrid, etc.)
* Garantías adicionales **limitadas a 2 mensualidades** en
  contratos > 5/7 años (Ley 12/2023)

### 5.2 Ley 12/2023 — derecho a la vivienda

La **Ley 12/2023, de 24 de mayo, por el derecho a la vivienda**
es la reforma más importante del mercado del alquiler:

* **Zonas de mercado residencial tensionado** — declarables por
  las CCAA (criterios: incremento renta + esfuerzo > 30% o
  precio > IPC+3 puntos durante 5 años)
* **Limitación del precio** del alquiler en zonas tensionadas:
  * Para grandes tenedores (≥ 5 viviendas en zona tensionada o
    10 nacional) — índice de referencia
  * Para pequeños tenedores — tope renta del contrato anterior
    + IPC
* **Índice de referencia de precios del alquiler** — gestionado
  por Ministerio de Vivienda
* **Definición de gran tenedor** — ≥ 10 viviendas o ≥ 5 en zona
  tensionada
* **Prohibición de honorarios al arrendatario** (art. 20.1 LAU
  reformado) — gastos de gestión inmobiliaria a cargo del
  arrendador
* **Derecho de prórroga extraordinaria** de 1 año al vencimiento
  para arrendatarios vulnerables en zona tensionada
* **Indexación de rentas** — durante 2024 limitada al 3% anual ;
  desde 2025 nuevo índice de actualización (IRAV)

### 5.3 Comunidades autónomas con normativa propia

* **Catalunya — Llei 11/2020** (rebajada por STC 37/2022) +
  Llei 24/2015 acoso inmobiliario + ocupación
* **País Vasco — Ley 3/2015 vivienda** — derecho subjetivo a la
  vivienda
* **Comunitat Valenciana — Llei 2/2017 funció social vivenda**
* **Aragón — Ley 10/2016 derecho a vivienda**

### 5.4 Soporte Cyrenza

* Agente `residential-leasing-agent` produce contratos de
  arrendamiento conformes LAU + Ley 12/2023
* Reviewer-especialista marca como bloqueante:
  * Contratos en zona tensionada que excedan límite de precio
  * Contratos con honorarios al arrendatario (art. 20.1 LAU
    reformado)
  * Fianzas no depositadas en organismo autonómico
  * Contratos < 5/7 años plazo mínimo

---

## 6. Eficiencia energética + Certificado de Eficiencia Energética

### 6.1 CEE — Certificado de Eficiencia Energética

El **CEE** (RD 235/2013 actualizado por RD 390/2021) es:
* **Obligatorio** para venta + alquiler (también para arrendamiento
  parcial > 4 meses/año)
* **Validez** : 10 años (regla general) ; 5 años para etiqueta G
* **Etiqueta** A (más eficiente) a G (menos eficiente)
* **Mención obligatoria** en anuncios inmobiliarios (RD 235/2013
  art. 12)
* **Sanciones** — Ley 8/2013 — multas de 300 € hasta 6.000 €

### 6.2 RD 390/2021 — actualización procedimiento básico

* **Ampliación** del ámbito de aplicación
* **Edificios de propiedad pública** > 250 m² obligados
* **Información energética en anuncios** reforzada
* **Programa de inspección** obligatorio para CEE
* **Rehabilitación energética** subvencionada (Programa Renove +
  Programa MOVES)

### 6.3 Edificios de Consumo de Energía Casi Nulo (EECN)

Desde 2020, **todos los nuevos edificios** deben ser de Consumo
de Energía Casi Nulo (EECN, transposición directiva 2010/31/UE).

### 6.4 Soporte Cyrenza

* Agente `residential-listing-agent` verifica presencia CEE +
  etiqueta en anuncios
* Reviewer-especialista marca anuncios sin etiqueta CEE como
  bloqueantes

---

## 7. Prevención del blanqueo de capitales (Ley 10/2010 + SEPBLAC)

### 7.1 Estatus de sujeto obligado

Los agentes inmobiliarios son **sujetos obligados** en virtud
del **art. 2.1.q Ley 10/2010**:
* Para operaciones de **compraventa de bienes inmuebles**
* Para operaciones de **arrendamiento ≥ 10.000 €/mes** (por
  reforma RD-Ley 7/2021 transposición 5ª directiva AML)

### 7.2 Obligaciones PBC/FT

* **Identificación del cliente** (art. 3-4 Ley 10/2010) :
  * Persona física : DNI / NIE / pasaporte ; nombre y apellidos,
    domicilio, fecha y lugar de nacimiento, nacionalidad
  * Persona jurídica : escritura constitución, NIF, dirección
    social, representante legal
* **Identificación del titular real** (art. 4) — control directo
  o indirecto > 25%
* **Diligencia debida proporcional al riesgo** (art. 7)
* **Diligencia debida reforzada** (art. 11 ss.) :
  * Personas con responsabilidad pública (PRP)
  * Países alto riesgo (lista UE)
  * Operaciones complejas / inhabituales
* **Conservación** : **10 años** (art. 25 Ley 10/2010 — diferente
  de Francia 5 años)
* **Comunicación de operaciones sospechosas** al **SEPBLAC** —
  art. 18 ss.
* **Sanciones** : muy graves hasta 10 millones € o 10% facturación
  (art. 56 Ley 10/2010)

### 7.3 SEPBLAC + autoridad supervisora

* **SEPBLAC** (Servicio Ejecutivo de Prevención del Blanqueo de
  Capitales) — recibe comunicaciones de operaciones sospechosas
* **Autoridad supervisora** : SEPBLAC para sectores no financieros
  (incluidos agentes inmobiliarios)

### 7.4 Soporte Cyrenza PBC/FT

* **KYC / identificación** — agentes `residential-buyer-onboarding`
  y `residential-seller-onboarding` producen expedientes KYC
  estructurados
* **Titular real** — herramientas de cartografía societaria
* **Evaluación del riesgo** — clasificación bajo / estándar / alto
* **Conservación** — configuración automática **10 años**
  (cumpliendo Ley 10/2010 art. 25), bloqueo contra eliminación
  anticipada
* **Filtrado de sanciones** — integración listas consolidadas (UE,
  OFAC, ONU)

**IMPORTANTE:** Cyrenza no sustituye la valoración del declarante
SEPBLAC. La comunicación de operación sospechosa sigue siendo
decisión del declarante.

---

## 8. Protección del consumidor — inmobiliario residencial

### 8.1 Marco general

Aplicable en transacciones residenciales con consumidores:
* **RDL 1/2007 Ley General para la Defensa de los Consumidores
  y Usuarios (TRLGDCU)** — derechos del consumidor general
* **Cláusulas abusivas** (art. 80 ss. TRLGDCU) — declaradas nulas
  de pleno derecho
* **Información precontractual** obligatoria (art. 60 TRLGDCU)
* **Derecho de desistimiento 14 días** en contratos a distancia
  o fuera de establecimiento (art. 102 ss.)

### 8.2 Protección específica inmobiliaria

* **Ley 5/2019 reguladora de los contratos de crédito inmobiliario
  (LCCI)** — protección hipotecante (transposición Directiva
  2014/17/UE)
* **Ley 12/2023 derecho a la vivienda** — prohibición de
  honorarios al arrendatario ; índice de referencia
* **Información precontractual reforzada** en compraventa
  vivienda (RD 515/1989 + actualización)
* **Documento Informativo de la Vivienda** (en algunas CCAA)

### 8.3 Autoridad de control

* **OCU (Organización de Consumidores y Usuarios)** + asociaciones
  consumidores
* **CCAA-específicas** : Direcciones Generales de Consumo
  autonómicas
* **Ministerio de Consumo** + AEPC (Agencia Española de Consumo,
  Seguridad Alimentaria y Nutrición)

### 8.4 Soporte Cyrenza

* Agente `residential-listing-agent` verifica menciones obligatorias
  anuncios (superficie útil + CEE + cargas + lote propiedad
  horizontal)
* Reviewer marca como bloqueante contratos con cláusulas
  inscritas en lista de cláusulas abusivas

---

## 9. Gobernanza IA para proptech

### 9.1 Aplicación del Reglamento IA UE

Reglamento UE 2024/1689 — aplicación a actores inmobiliario
residencial:

* **No clasificación automática alto riesgo** para valoración
  inmobiliaria / intermediación clásica
* **Clasificación alto riesgo posible** si IA usada para:
  * **Scoring de solvencia inquilino / prestatario** (Anexo III
    n° 5(b))
  * **Evaluación discriminatoria** (Anexo III n° 1)
* **Posición Cyrenza:** integrador GPAI (art. 25)
* **Desplegadores** Cyrenza para tenant-screening deben realizar:
  * Evaluación de impacto en derechos fundamentales (FRIA — art.
    27)
  * Supervisión humana (art. 14)
  * Documentación de incidentes graves (art. 73)

### 9.2 No discriminación — Constitución + LISMI + Convención

* **Art. 14 CE** — igualdad ante la ley
* **Ley 15/2022 integral para la igualdad de trato y la no
  discriminación** — anti-discriminación expansión 2022
* **LISMI / texto refundido** — discapacidad
* **Sanción** : multas administrativas y vía penal (art. 510 CP)

Cyrenza-tenant-screening tools **prohíben** uso de características
discriminatorias. Reviewer-especialista verifica logs algorítmicos.

### 9.3 AEPD + autoridades autonómicas

* **AEPD** (Agencia Española de Protección de Datos) — autoridad
  de control RGPD
* **APDCAT** (Cataluña), **AVPD** (País Vasco) — autoridades
  autonómicas

---

## 10. Localización de datos + alojamiento

### 10.1 Regiones disponibles para clientes españoles

* **Madrid** — `eu-south-2` (cuando disponible) o **Frankfurt**
  `eu-central-1` por defecto
* **París** — `eu-west-3` (opción)
* **Dublín** — `eu-west-1` (opción)
* **Madrid + región backup** — opción alta disponibilidad

### 10.2 Transferencia fuera de la UE

Por defecto sin transferencia fuera de la UE. Opciones:
* Tenant opt-in via `cross_border_inference_consent` para
  inferencia IA en proveedores internacionales de modelos
* Cumplimiento Schrems-II completo (TIA realizada ; CCT + medidas
  técnicas adicionales)

### 10.3 Esquema Nacional de Seguridad (ENS)

Cyrenza evalúa la **categorización ENS** (RD 311/2022 esquema
nacional de seguridad) — relevante para clientes sectores públicos
o asociados. Estatus: en exploración, objetivo nivel medio
2027.

### 10.4 Aislamiento multi-tenant

* **Multi-tenant** a nivel plataforma (PostgreSQL Row-Level
  Security + Weaviate por-tenant + cifrado por tenant)
* **Listing- + transaction-level** dentro del mismo tenant
  (`entity_type='listing'` / `'transaction'` en memorias + vault)
* **Audit-log inmutable** documenta los accesos

---

## 11. Certificaciones + auditorías

* **SOC 2 Type II** — auditoría anual ; informe bajo NDA
* **ISO 27001:2022** — vigente
* **ISO 27018:2019** — vigente
* **ENS (Esquema Nacional de Seguridad)** — exploración ; objetivo
  nivel medio 2027
* **Cumplimiento RGPD + LOPDGDD** documentado
* **Adhesión asociaciones profesionales** — API Cataluña, AICAT,
  Consejo General COAPI (compatibilidad-verificada)

---

## 12. Estipulaciones contractuales

En el Master Service Agreement (MSA) para clientes españoles
inmobiliario residencial:

1. **Contrato de encargado del tratamiento art. 28 RGPD** —
   nivel estricto
2. **Derechos de auditoría** — anual cliente + ad-hoc motivo
   serio
3. **Localización de datos** — Madrid/Frankfurt por defecto ;
   compromiso contractual
4. **Cumplimiento conservación PBC/FT** — **10 años** automático
   ; bloqueo contra eliminación anticipada (Ley 10/2010 art. 25)
5. **Auditoría conforme normativa autonómica** — registro de
   actividad de mediación + comisiones
6. **Derechos de resolución** + **portabilidad datos** + **entrega**
   en formatos estándares (JSON, CSV, DOCX, XLSX)
7. **Seguro** — RC profesional + Cyber + Brechas datos a topes
   proporcionados
8. **No re-training** — cláusula explícita: ningún uso de datos
   cliente para entrenamiento de modelos fundacionales
9. **Ley española aplicable** — jurisdicción Tribunales de Madrid

---

## 13. Lista de verificación para abogado externo

| # | Punto de verificación | Estatus |
|---|---|---|
| 1 | Exactitud referencias RD 1294/2007 + normativa autonómica APIs | Pendiente |
| 2 | Coherencia con AICAT (Catalunya) + RAII (Comunitat Valenciana) + REIM/RAGIA registros autonómicos | Pendiente |
| 3 | Exactitud reglas escritura pública + Registro de la Propiedad | Pendiente |
| 4 | Coherencia con cédula de habitabilidad (CCAA-específica) | Pendiente |
| 5 | Exactitud tipos ITP (CCAA-específica 6%-11%) + IVA/AJD vivienda nueva | Pendiente |
| 6 | Coherencia con LAU + Ley 12/2023 (zonas tensionadas + grandes tenedores + índice referencia) | Pendiente |
| 7 | Exactitud CEE (RD 235/2013 + RD 390/2021) + obligación etiqueta anuncios | Pendiente |
| 8 | Exactitud obligaciones PBC/FT (Ley 10/2010 + RD 304/2014 + SEPBLAC) | Pendiente |
| 9 | Coherencia con conservación 10 años (art. 25 Ley 10/2010) | Pendiente |
| 10 | Coherencia con Ley 5/2019 LCCI protección hipotecante | Pendiente |
| 11 | Coherencia con prohibición honorarios al arrendatario (art. 20.1 LAU reformado) | Pendiente |
| 12 | Adecuación cumplimiento Reglamento IA (tenant-screening alto riesgo) | Pendiente |
| 13 | Coherencia con normas no discriminación (Ley 15/2022 + art. 14 CE) | Pendiente |
| 14 | Coherencia con Orden ECO/805/2003 metodología valoración + sociedades tasación | Pendiente |
| 15 | Validación estipulaciones MSA (limitación responsabilidad, seguro, localización) | Pendiente |

---

## 14. Anexos

### Anexo A — Glosario

* **AEPD** — Agencia Española de Protección de Datos
* **AICAT** — Agents Immobiliaris de Catalunya
* **AJD** — Actos Jurídicos Documentados
* **API** — Agente de la Propiedad Inmobiliaria
* **APDCAT** — Autoritat Catalana de Protecció de Dades
* **AVPD** — Autoridad Vasca de Protección de Datos
* **CC** — Código Civil
* **CCAA** — Comunidades Autónomas
* **CCT** — Cláusulas Contractuales Tipo
* **CEE** — Certificado de Eficiencia Energética
* **DPO** — Delegado de Protección de Datos
* **EECN** — Edificio de Consumo de Energía Casi Nulo
* **ENS** — Esquema Nacional de Seguridad
* **GAFI / FATF** — Grupo de Acción Financiera Internacional
* **IBI** — Impuesto sobre Bienes Inmuebles
* **IIVTNU** — Impuesto sobre el Incremento del Valor de los
  Terrenos de Naturaleza Urbana (plusvalía municipal)
* **IRAV** — Índice de Referencia para la Actualización Anual
  de los contratos de arrendamiento de Vivienda
* **IRPF** — Impuesto sobre la Renta de las Personas Físicas
* **ITP** — Impuesto sobre Transmisiones Patrimoniales
* **LAU** — Ley de Arrendamientos Urbanos (Ley 29/1994)
* **LCCI** — Ley reguladora de los Contratos de Crédito
  Inmobiliario (Ley 5/2019)
* **LH** — Ley Hipotecaria
* **LOPDGDD** — Ley Orgánica 3/2018 de Protección de Datos
  Personales
* **LPH** — Ley sobre Propiedad Horizontal (Ley 49/1960)
* **PBC/FT** — Prevención del Blanqueo de Capitales y
  Financiación del Terrorismo
* **PRP** — Persona con Responsabilidad Pública
* **REIM** — Registro de Agentes Inmobiliarios de Madrid
* **RGPD** — Reglamento General de Protección de Datos
* **SEPBLAC** — Servicio Ejecutivo de Prevención del Blanqueo
  de Capitales
* **TRLGDCU** — Texto Refundido Ley General para la Defensa de
  los Consumidores y Usuarios

### Anexo B — Contactos

* **DPO Cyrenza** — comunicado en el DPA
* **Equipo de seguridad Cyrenza** — comunicado en el contrato
  marco
* **Procedimiento de incidentes (24/7)** — hotline comunicada
  en el DPA
* **residential-diligence@cyrenza.com** — cumplimiento
  inmobiliario residencial
* **privacy@cyrenza.com** — cuestiones RGPD + LOPDGDD

---

## English Summary

This document is the Spanish Residential Real Estate compliance
narrative for Cyrenza, the AI platform serving Spanish residential
brokerages, real estate agents (APIs and free agents), property
managers (administradores de fincas colegiados), and certified
real estate valuers (sociedades de tasación under RD 775/1997).

**Frameworks addressed:**

1. **Broker regulation** — RD 1294/2007 (APIs colegiados); free
   agent model since RD-Ley 4/2000 liberalisation; mandatory
   autonomous-community registries: AICAT (Catalonia), RAII
   (Valencia), REIM (Madrid voluntary), RAGIA (Andalusia 2024)
2. **Property transfer mechanics** — escritura pública (notarial
   deed) mandatory for compraventa (art. 1280 CC); Registro de la
   Propiedad declarative inscription (constitutive for hipoteca);
   título + modo system (art. 609 CC); cédula de habitabilidad
   mandatory in Catalonia + Valencia + Balears + Asturias +
   Cantabria + Murcia + Navarra + La Rioja
3. **Tax** — ITP (transfer tax) variable by autonomous community
   (Madrid 6% / Catalonia 10-11% / Asturias 8-10% scaled / Balears
   8-13% scaled); IVA 10% + AJD on new builds; rental income IRPF
   with 60% reduction (90% in tensioned zones with rent reduction
   > 5%); plusvalía municipal reformed post-STC 182/2021
4. **Tenant protection (LAU + Ley 12/2023)** — minimum 5-year (PF)
   / 7-year (PJ) lease; tacit prorogation 3 years; rent control in
   tensioned zones (declared by autonomous communities); large
   tenants ≥ 10 properties or ≥ 5 in tensioned zone; broker fees
   to tenant prohibited (art. 20.1 LAU as amended)
5. **Energy + CEE** — RD 235/2013 + RD 390/2021 update; CEE
   mandatory at sale + lease (10-year validity, 5-year for G);
   listing-disclosure obligations; sanctions 300-6000 €
6. **AML (Ley 10/2010 + SEPBLAC)** — agents are obliged entities;
   sale activities + rental ≥ 10,000 €/month; **10-year retention**
   (art. 25 Ley 10/2010 — different from France 5 years); SEPBLAC
   suspicious operation reports; up to 10 M€ penalty
7. **Consumer protection** — TRLGDCU general consumer protection;
   Ley 5/2019 LCCI mortgage borrower protection (transposing
   Directive 2014/17/EU); Ley 15/2022 anti-discrimination
8. **AI Act compliance** — tenant-screening / credit-scoring use
   classified HIGH RISK (Annex III §5(b)); FRIA + human oversight
   required for deployers
9. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO
   27018:2019; ENS (Esquema Nacional de Seguridad) target medium
   level 2027

**Spain-specific notes:**

* Spain has dual broker regulation: APIs (colegiados under RD
  1294/2007) and free agents (since RD-Ley 4/2000 liberalisation);
  Catalonia (AICAT) + Valencia (RAII) require mandatory autonomous-
  community registration with capital + insurance + continuing
  training
* Cédula de habitabilidad (Catalonia + Valencia + 6 other CCAA)
  reviewer-blocking on transactions
* Ley 12/2023 (Right to Housing) is the headline residential-
  reform: tensioned zones, rent caps for large landlords, IRAV
  index 2025+, prohibition of broker fees to tenant
* AML retention is **10 years** under art. 25 Ley 10/2010 —
  longer than France's 5 years; configured as default in
  Cyrenza tenant settings
* Madrid (`eu-south-2` when available) or Frankfurt (`eu-central-1`)
  are default regions; cross-border to US blocked by default;
  ENS medium level target 2027 for sensitive-sector clients

**Contractual representations:**

* Article 28 GDPR processor agreement
* 10-year AML retention (Ley 10/2010 art. 25)
* Audit trail of broker activity per autonomous-community norms
* Hosting in Madrid/Frankfurt with no transfer outside EU without
  explicit opt-in
* No reuse of tenant data for training
* Annual right-to-audit
* Spanish law applicable; Madrid courts jurisdiction

**Status:** DRAFT — outside Spanish real-estate-law counsel
review pending. Verification checklist (15 items) provided in
section 13.

**Date:** May 2026
