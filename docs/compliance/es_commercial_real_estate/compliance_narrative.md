> **QUARANTINED — NOT CUSTOMER-READY OR ASSURANCE EVIDENCE.**

# Cyrenza — Conformidad para los actores españoles del sector inmobiliario terciario / comercial (inversores, gestoras, agentes inmobiliarios, administradores)

**Estado:** BORRADOR (a revisar antes de la distribución a clientes
por abogado español especializado en derecho inmobiliario + derecho
fiscal + protección de datos)
**Fecha:** Mayo de 2026
**Ámbito de aplicación:** Conformidad de la plataforma Cyrenza para
los actores españoles del sector inmobiliario terciario y comercial
(commercial real estate) — inversores institucionales (SOCIMI;
fondos inmobiliarios; vehículos PE/RE); sociedades gestoras (SGIIC
sujetas a la CNMV); agentes de la propiedad inmobiliaria (API +
operadores no colegiados); administradores de fincas; promotores;
patrimonialistas
**Público objetivo:** CISO / Delegado de Protección de Datos (DPD) /
Consejo de Administración / Director de Cumplimiento / Responsable
PBC-FT del cliente; jurista interno que evalúa soluciones de IA;
auditor externo; auditor CNMV (para vehículos regulados)

---

## 1. Resumen

Este documento describe la posición de conformidad de Cyrenza
respecto de las obligaciones regulatorias, fiscales y profesionales
aplicables a los actores españoles del sector inmobiliario
terciario y comercial al utilizar una plataforma de IA para la
producción de memorandos de inversión, modelos de underwriting,
análisis de arrendamientos comerciales, informes de due diligence
y demás entregables profesionales.

Cyrenza ofrece una plataforma SaaS de IA generativa con
especialización sectorial — el ámbito inmobiliario comercial se
cubre con diez agentes especializados (CRE Acquisition, CRE
Underwriting, CRE Asset Management, Investment Memorandum, Lease
Abstraction, Tenant Credit Analysis, Property Valuation, Market
Analysis, Capital Markets Advisory, Portfolio Strategy), bajo
supervisión del agente revisor especializado
`cre-professional-output-review`.

**Marcos regulatorios y profesionales:**

1. **Código Civil (CC)** — derechos reales (arts. 348 ss.);
   contrato de compraventa (arts. 1445 ss.); arrendamientos
   (arts. 1542 ss.); forma escritura pública (art. 1280)
2. **Ley Hipotecaria + Reglamento Hipotecario** — Registro de la
   Propiedad y procedimiento registral
3. **Ley 29/1994 de Arrendamientos Urbanos (LAU)** — arrendamientos
   urbanos (residencial + comercial — arrendamiento para uso
   distinto del de vivienda)
4. **Real Decreto Legislativo 1/1993 (TR Ley ITP-AJD)** + leyes
   autonómicas — Impuesto sobre Transmisiones Patrimoniales y
   Actos Jurídicos Documentados
5. **Real Decreto Legislativo 7/2015 (TR Ley del Suelo y
   Rehabilitación Urbana)** + leyes autonómicas + ordenanzas
   municipales — urbanismo
6. **Ley 26/2007 de Responsabilidad Medioambiental** + RD 9/2005
   sobre suelos contaminados — medio ambiente
7. **Ley 11/2009 (modificada por la Ley 16/2012, etc.)** — régimen
   SOCIMI (REIT español)
8. **Ley 35/2003 de Instituciones de Inversión Colectiva (LIIC)** +
   Ley 22/2014 de Capital-Riesgo y otras IIC cerradas — fondos
   inmobiliarios
9. **Ley 10/2010 de prevención del blanqueo de capitales y
   financiación del terrorismo (PBC-FT)** + Real Decreto 304/2014
10. **Ley 19/2003 sobre régimen jurídico de los movimientos de
    capitales** + RD-Ley 8/2020 (mecanismo de control de
    inversiones extranjeras directas — IED)
11. **Reglamento (UE) 2016/679 (RGPD)** + LOPDGDD — protección de
    datos (véase ES Legal Compliance Pack)
12. **Reglamento (UE) 2024/1689 (Reglamento IA)** — véase ES Legal
    Compliance Pack

---

## 2. Marco jurídico de la propiedad y la transmisión inmobiliaria

### 2.1 Escritura pública obligatoria — art. 1280 CC

El **art. 1280 CC** exige escritura pública para:

* Los actos y contratos que tengan por objeto la creación,
  transmisión, modificación o extinción de derechos reales sobre
  bienes inmuebles (apartado 1)
* La constitución, transmisión, modificación o extinción de
  derechos reales de hipoteca (art. 1875 CC)
* Las donaciones de bienes inmuebles (art. 633 CC)
* Las cesiones, repudios y renuncias de derechos hereditarios

Aunque el art. 1279 CC permite la perfección del contrato de
compraventa por mero consentimiento (art. 1450 CC), la **escritura
pública es necesaria para acceder al Registro de la Propiedad** y
para obtener oponibilidad frente a terceros.

### 2.2 Registro de la Propiedad — Ley Hipotecaria

* **Registro de la Propiedad** — organizado por demarcaciones
  registrales; Decreto de 8 febrero 1946 (Ley Hipotecaria
  vigente, con modificaciones)
* **Calificación registral** — control de legalidad por el
  Registrador (art. 18 LH)
* **Asiento de presentación → calificación → inscripción**
* **Fe pública registral (art. 34 LH)** — el tercero de buena
  fe que adquiere a título oneroso de quien aparezca como
  titular registral queda protegido aun cuando el transmitente
  no fuera el verdadero titular — la **title insurance no es
  por tanto habitual** en España, sustituida funcionalmente por
  la fe pública registral

### 2.3 Catastro

* **Catastro Inmobiliario** — registro administrativo distinto
  del Registro de la Propiedad
* Mantiene parcelas + valor catastral (base imponible IBI + ITP)
* No es título de propiedad; coordinado con el Registro
  desde Ley 13/2015 + RD 1093/1997 (coordinación gráfica)

### 2.4 Cyrenza — preparación documental

Los agentes Cyrenza producen:
* Borradores de contratos privados de compraventa
* Borradores de promesas de compraventa
* LOI / term sheets
* Memorandos de estructura de adquisición

**IMPORTANTE:** Cyrenza es una herramienta de **preparación
documental**. La redacción definitiva de la escritura pública,
su otorgamiento ante notario y su inscripción permanecen como
competencia exclusiva del notario y, en su caso, del Registrador.
El revisor especializado `cre-professional-output-review` marca
como **incidencia bloqueante** todo memorando que omita la
exigencia de escritura pública.

---

## 3. ITP y AJD + Estructuración de operaciones

### 3.1 Asset deal — ITP / AJD por Comunidad Autónoma

El **Impuesto sobre Transmisiones Patrimoniales (ITP)** se aplica
a las transmisiones onerosas de inmuebles **usados** (segunda
transmisión y posteriores) y se cede a las **Comunidades Autónomas**:

| Comunidad Autónoma | Tipo ITP general |
|---|---|
| Madrid | 6 % |
| País Vasco | 4 % |
| Navarra | 6 % |
| Andalucía | 7 % |
| Castilla y León, Galicia, Asturias | 8-10 % |
| Cataluña | 10 % (escalado: 10 % > 1 M€; se ha endurecido) |
| Comunidad Valenciana, Murcia, Aragón, Extremadura | 8-11 % |

(Tipos a verificar anualmente — competencia autonómica.)

El **Impuesto de Actos Jurídicos Documentados (AJD)** se aplica
a las escrituras notariales (cuota gradual del 0,5 % al 1,5 %
según Comunidad).

### 3.2 IVA o ITP — opción

* **IVA 21 %** + **AJD** — primera transmisión de edificación
  nueva (terminada) hecha por el promotor, o transmisiones
  posteriores de inmueble afecto a actividad empresarial con
  **renuncia a la exención** (art. 20.Dos LIVA)
* **ITP** — segundas y ulteriores transmisiones cuando no hay
  renuncia a la exención del IVA
* **IVA 10 %** — primera entrega de vivienda nueva (no comercial)

La **renuncia a la exención de IVA** es una decisión estructurante
en operaciones CRE entre operadores IVA — permite recuperación
del IVA soportado.

### 3.3 Share deal — art. 314 LMVSI (anteriormente art. 108 LMV)

**Art. 314 del TR Ley del Mercado de Valores e Instrumentos
Financieros (RDLeg 4/2015)** — anti-elusión:

ITP queda gravada la transmisión de valores cuando se cumplan
**TRES requisitos acumulativos**:

1. **Test del activo (≥ 50 %)** — el activo de la sociedad está
   compuesto en al menos un 50 % por inmuebles situados en España
   no afectos a actividades empresariales
2. **Test de control** — el adquirente obtiene una posición que le
   permite ejercer el control sobre la sociedad
3. **Test de motivo elusorio** — la operación tiene como motivo
   principal la elusión del ITP que habría correspondido a la
   transmisión directa

Cumplidos los tres, ITP se aplica como si se hubiera transmitido
directamente el inmueble. **Memo silencioso** sobre art. 314 LMVSI
en una operación share-deal sobre activo inmobiliario español =
**incidencia mayor** señalada por el revisor.

### 3.4 Plusvalía municipal (IIVTNU)

* **Impuesto sobre el Incremento de Valor de los Terrenos de
  Naturaleza Urbana (IIVTNU)** — municipal
* **STC 182/2021** declaró inconstitucional el método objetivo
  pre-2021
* **RD-Ley 26/2021** — reformó el cálculo (objetivo + opción real)
* Tipo máximo 30 % sobre la base imponible (variable por municipio)

### 3.5 Aranceles notariales y registrales

Costes materiales en operaciones CRE:
* Aranceles notariales — Decreto 1426/1989 (escala progresiva)
* Aranceles registrales — Decreto 1427/1989 (escala progresiva)

---

## 4. Arrendamientos comerciales — LAU (Ley 29/1994)

### 4.1 Marco general — arrendamiento para uso distinto del de vivienda

La **Ley 29/1994 de Arrendamientos Urbanos (LAU)** distingue:

* **Arrendamiento de vivienda** (Título II) — fuertemente
  protegido; reformado por Ley 12/2023 de Vivienda
* **Arrendamiento para uso distinto del de vivienda** (Título III,
  arts. 29-35 LAU) — **principio de libertad de pactos** entre
  las partes; régimen contractual

### 4.2 Régimen contractual del arrendamiento comercial

Conforme al **art. 4.3 LAU**, los arrendamientos para uso distinto
del de vivienda se rigen por:

1. La voluntad de las partes (libertad contractual)
2. El Título III de la LAU (régimen supletorio mínimo)
3. El Código Civil (gap-filling)

**No existe un régimen protector análogo al statut des baux
commerciaux francés** — España carece de:
* Plazo mínimo legal de arrendamiento comercial
* Indemnización por clientela equivalente a la indemnité
  d'éviction francesa (la indemnización por clientela del
  art. 34 LAU es muy limitada y procede solo en supuestos
  específicos — locales de negocio donde se ejerza actividad
  comercial de venta al público y el arrendador no quiera
  renovar)
* Plafonnement del incremento de renta a la renovación

### 4.3 Indexación de rentas

* **Histórico** — IPC general (art. 18 LAU)
* **Ley 12/2023 de Vivienda** — restringe IPC para arrendamientos
  de vivienda (límite 3 % en 2024; transición); el comercial
  queda en régimen contractual libre
* **Indices alternativos** — IGC (Índice de Garantía de
  Competitividad), índice negociado entre partes

### 4.4 Traspaso (cesión del contrato)

* **Cesión del contrato** — art. 32 LAU; condicional al consentimiento
  del arrendador, salvo pacto en contrario
* **Subarriendo** — art. 32 LAU; análogo
* **Locales con actividad** — el traspaso del fondo de comercio
  está regulado por Real Decreto-Ley 2/1985

### 4.5 Rentas antiguas (régimen transitorio)

Los arrendamientos celebrados antes del 9 de mayo de 1985 (Decreto
Boyer) están sometidos a las **disposiciones transitorias** de la
LAU — régimen de prórroga forzosa con renta congelada o limitada.
Stock significativo en cascos urbanos históricos (Madrid centro,
Barcelona Eixample, Sevilla casco antiguo, etc.); impacto material
en valoración de activos retail prime.

### 4.6 Cyrenza — exigencias del revisor

Todo memorando de lease abstraction o underwriting sobre inmueble
comercial español debe explicitar:
* La calificación: ¿arrendamiento de vivienda o uso distinto?
* El plazo + cláusulas de prórroga
* La indexación aplicable + IPC histórico vs. nuevos índices
* La existencia o no de traspaso/cesión + condiciones
* El régimen transitorio (rentas antiguas) cuando proceda

El silencio sobre estos puntos constituye una **incidencia mayor**
(modifica la valoración del activo).

---

## 5. Marco fiscal recurrente

### 5.1 Impuesto sobre Bienes Inmuebles (IBI)

* **IBI** — municipal; sobre la titularidad de derechos reales sobre
  inmuebles
* Base imponible — valor catastral
* Tipos — variable por municipio (0,4 % - 1,1 % típico para
  inmuebles urbanos)

### 5.2 Impuesto sobre Sociedades

* **IS** — tipo general 25 %
* **Régimen patrimonial** — sociedades dedicadas mayoritariamente
  al arrendamiento de inmuebles pueden quedar bajo régimen
  diferenciado

### 5.3 IVA recurrente

* **Arrendamiento de locales comerciales** — sujeto y no exento de
  IVA al 21 %
* **Arrendamiento de vivienda** — exento de IVA

### 5.4 Régimen SOCIMI

**Ley 11/2009 (modificada por Ley 16/2012 y Ley 22/2021)** — régimen
español del REIT:

* **Forma SA** + **cotización en mercado regulado** español o
  alternativo (BME Growth) o de la UE/EEE
* **Capital mínimo 5 M€**
* **Activos** — al menos 80 % de los activos invertidos en bienes
  inmuebles urbanos (3 años mínimo de mantenimiento)
* **Ingresos** — al menos 80 % de las rentas procedentes del
  arrendamiento de inmuebles
* **Distribución** — 80 % de las rentas + 50 % de las plusvalías
* **Concentración accionarial** — > 50 % del capital no concentrado
  en accionistas individuales con > 5 % del capital
* **Tributación** — 0 % IS; **15 % de gravamen especial sobre
  beneficios no distribuidos** (introducido por Ley 22/2021;
  Ley 38/2022 introdujo provisiones transitorias)
* **Principales SOCIMI** — Merlin Properties, Inmobiliaria
  Colonial, Lar España, Árima

### 5.5 Fondos inmobiliarios

* **FII (Fondo de Inversión Inmobiliaria)** — Ley 35/2003 LIIC
* **SOCIMI** (citada arriba)
* **Vehículos de capital-riesgo inmobiliario** — Ley 22/2014 +
  Reglamento (UE) 2015/760 (ELTIF)

---

## 6. Urbanismo y medio ambiente

### 6.1 Marco urbanístico

* **RDLeg 7/2015 (TRLSRU — Ley del Suelo y Rehabilitación Urbana)**
  — base estatal
* **Comunidades Autónomas** — competencia urbanística sustancial;
  legislación propia (Cataluña LU; Madrid LSCM; Andalucía LISTA;
  etc.)
* **Plan General de Ordenación Urbana (PGOU)** — instrumento
  general municipal
* **Plan Parcial / Plan Especial** — instrumentos sub-áreas
* **Licencia urbanística + Licencia de obras + Licencia de
  actividad** — autorizaciones de uso

### 6.2 Calificación urbanística del suelo

* **Suelo Urbano** — consolidado / no consolidado
* **Suelo Urbanizable** — sectorizado / no sectorizado
* **Suelo No Urbanizable** — protegido o común

### 6.3 Aprovechamiento urbanístico + cesiones obligatorias

* **Aprovechamiento medio + edificabilidad**
* **Cesiones obligatorias** — 10 % del aprovechamiento medio +
  reservas para equipamientos + sistemas generales

### 6.4 Medio ambiente

* **Ley 26/2007 de Responsabilidad Medioambiental** — responsabilidad
  objetiva por daños ambientales
* **Real Decreto 9/2005** — actividades potencialmente contaminantes
  del suelo + Inventario Estatal de Suelos Contaminados
* **Declaración del estado del suelo** — obligación al transmitir
  inmuebles con actividades potencialmente contaminantes

### 6.5 Eficiencia energética

* **Real Decreto 235/2013** — Certificado de Eficiencia Energética
  (CEE); obligatorio en venta + alquiler
* **Directiva (UE) 2018/844 EPBD recast** + transposición — objetivos
  de descarbonización del parque inmobiliario
* **Ley 7/2021 de Cambio Climático y Transición Energética** —
  marco español

### 6.6 Lenguas cooficiales

España reconoce **catalán, valenciano, gallego y vasco** como
lenguas cooficiales en sus respectivas Comunidades Autónomas. La
documentación urbanística y registral puede estar en lengua
cooficial, lo que requiere traducción jurada en operaciones
inter-comunitarias.

---

## 7. Control de inversiones extranjeras directas (IED)

### 7.1 Régimen — RD-Ley 8/2020 + Ley 19/2003

El **Real Decreto-Ley 8/2020 (modificado y ampliado)** introdujo un
régimen de **control de inversiones extranjeras directas** en sectores
estratégicos:

* Infraestructuras críticas (energía, transporte, agua, sanidad,
  comunicaciones, medios)
* Tecnologías críticas (IA, robótica, semiconductores, ciberseguridad,
  biotecnología, espacial)
* Suministro de inputs fundamentales
* Acceso a información sensible
* Medios de comunicación

### 7.2 Touchpoints CRE-específicos

La inversión inmobiliaria pura no está en principio sujeta a control
IED. Pero:
* Adquisición de SGIIC española o gestora de SOCIMI
* Adquisición de inmuebles que albergan infraestructura crítica
  (centros de datos, telecomunicaciones, energía, salud)
* Sitios en zonas militares o de interés estratégico

**Cyrenza** — flag IED en todo investment memo con adquirente
extranjero (especialmente extra-UE/AELC); recomendación de consulta
previa a la Subdirección General de Comercio Internacional de
Servicios e Inversiones.

---

## 8. Prevención del blanqueo de capitales (PBC-FT)

### 8.1 Sujetos obligados — Ley 10/2010

En el ámbito inmobiliario, son sujetos obligados:

* **Notarios y registradores** (régimen profesional propio)
* **Promotores inmobiliarios** y **personas que ejerzan
  profesionalmente las actividades de agencia, comisión o
  intermediación en la compraventa de bienes inmuebles**
  (art. 2.1.q Ley 10/2010)
* **Personas que ejerzan profesionalmente actividades de
  arrendamiento de bienes inmuebles** cuando la renta mensual sea
  ≥ 10.000 EUR (incorporado tras la 5DAML)
* **SGIIC y entidades depositarias** (art. 2.1.b)
* **API y administradores de fincas** según actividad

### 8.2 Obligaciones — Capítulo II Ley 10/2010

* **Identificación formal del cliente + titular real** (arts. 3-4)
* **Aplicación del enfoque basado en riesgo** (art. 7)
* **Medidas de diligencia debida reforzada** (art. 11) — PEP,
  jurisdicciones de alto riesgo, operaciones complejas
* **Medidas de diligencia debida simplificada** (art. 9) — riesgo
  bajo
* **Comunicación al SEPBLAC** (art. 18) — comunicación de operaciones
  sospechosas
* **Conservación de la documentación durante 10 años** desde la
  finalización de la relación de negocios (art. 25 Ley 10/2010 —
  modificación 2018; el plazo general anterior era de 5 años pero
  se amplió por Ley 10/2010 y la transposición de la 5ª Directiva)

### 8.3 SEPBLAC

El **SEPBLAC (Servicio Ejecutivo de la Comisión de Prevención del
Blanqueo de Capitales e Infracciones Monetarias)** es la unidad de
inteligencia financiera española y supervisor de los sujetos
obligados.

### 8.4 Cyrenza — Cumplimiento PBC-FT

* Agentes `cre-acquisition` y `cre-tenant-credit` producen
  expedientes KYC estructurados
* Filtrado PEP + listas consolidadas de sanciones (UE + OFAC + ONU)
* Evaluación del riesgo PBC-FT del contrapartida
* Trazabilidad completa de las diligencias realizadas
* **Conservación 10 años** de los expedientes KYC + diligencias +
  comunicaciones de operaciones sospechosas configurada por
  defecto (cumple el plazo más estricto entre las exigencias
  españolas y europeas)

**IMPORTANTE:** Cyrenza no se sustituye al órgano de control interno
ni al representante ante el SEPBLAC — la calificación de una
operación como sospechosa permanece como decisión humana.

---

## 9. Reglamento IA (UE 2024/1689) — Especificidades CRE

### 9.1 Aplicación a actores CRE

* **PropTech IA con fijación automática de rentas** —
  potencialmente como tarificación algorítmica con consideraciones
  RGPD
* **Herramientas de valoración automatizada (AVM)** — herramientas
  de evaluación IA; no per se de alto riesgo, pero expectativas
  RGPD + CNMV (modelos de riesgo) relevantes para vehículos
  regulados
* **IA de tenant screening** — si orientada a la solvencia del
  arrendatario, potencialmente **alto riesgo según Anexo III §5(b)**
  (evaluación de solvencia)

### 9.2 Posición Cyrenza

* **Cyrenza es integrador GPAI (art. 25)** — sin clasificación de
  alto riesgo propia
* **El responsable del despliegue** (deployer; usuario de la
  plataforma Cyrenza) para tenant screening / fijación de rentas
  puede caer en alto riesgo, entonces:
  * Evaluación de impacto en derechos fundamentales (FRIA, art. 27)
  * Supervisión humana (art. 14)
  * Documentación de incidentes graves (art. 73)

---

## 10. Residencia de datos + Hosting

### 10.1 Regiones disponibles

* **Madrid** — `eu-south-2` (recomendado para clientes españoles)
* **Frankfurt** — `eu-central-1` (alternativa)
* **Paris** — `eu-west-3` (alternativa)
* **Madrid + región de respaldo** — opción de alta disponibilidad

### 10.2 Transferencias fuera de la UE

Por defecto, ninguna transferencia fuera de la UE. Opciones (con
opt-in del tenant via `cross_border_inference_consent`):
* Proveedor certificado US-FedRAMP para inferencia IA
* Conformidad Schrems-II (TIA + CCT + medidas técnicas adicionales)

### 10.3 Consideraciones CNMV

Las SGIIC (sociedades gestoras de IIC) y gestoras de SOCIMI están
sometidas a las orientaciones CNMV sobre externalización informática:
* Evaluación de riesgos
* Notificación a la CNMV en caso de externalización material
* Derechos de auditoría del gestor + autoridad
* Estrategia de salida

El DPA Cyrenza incluye cláusulas estándar de conformidad.

---

## 11. Certificaciones y auditorías

* **SOC 2 Type II** — auditoría anual; informe disponible bajo NDA
* **ISO 27001:2022** — válido
* **ISO 27018:2019** — válido
* **ENS (Esquema Nacional de Seguridad)** — Nivel Medio /
  potencialmente Alto en evaluación; relevante para clientes con
  contratos con la Administración Pública española
* **DORA** (Reglamento (UE) 2022/2554) — cláusulas contractuales
  para vehículos regulados; vigente desde enero de 2025

---

## 12. Estipulaciones contractuales

En el Master Service Agreement (MSA) para actores CRE españoles:

1. **Acuerdo de tratamiento de datos (DPA)** conforme al art. 28
   RGPD + LOPDGDD
2. **Cooperación PBC-FT** — para los expedientes KYC producidos por
   Cyrenza: disponibilidad + derecho de auditoría del cliente +
   conservación 10 años
3. **Cláusulas de externalización conformes a las orientaciones
   CNMV** — para vehículos regulados
4. **Localización de datos** — Madrid por defecto; compromiso
   contractual
5. **Estipulaciones DORA** — para vehículos regulados
6. **Derecho de auditoría** — anual del cliente + ad hoc en caso
   de motivo justificado
7. **Derechos de resolución** + **portabilidad de datos** +
   **reversibilidad**
8. **Seguro** — RC profesional + Cyber + Brecha de datos

---

## 13. Lista de verificación para abogado externo

| # | Punto de verificación | Estado |
|---|---|---|
| 1 | Exactitud de las referencias al Código Civil sobre escritura pública (art. 1280 CC + art. 1875 CC) | A verificar |
| 2 | Actualidad de los tipos ITP por Comunidad Autónoma (verificación anual) | A verificar |
| 3 | Cohérence con la mecánica IVA / ITP + renuncia a la exención (art. 20.Dos LIVA) | A verificar |
| 4 | Exactitud del art. 314 LMVSI (anti-elusión share-deal) | A verificar |
| 5 | Cohérence con el régimen LAU para uso distinto del de vivienda (Título III) | A verificar |
| 6 | Cohérence con la Ley 12/2023 de Vivienda + indices alternativos al IPC | A verificar |
| 7 | Tratamiento del régimen transitorio de rentas antiguas (Decreto Boyer 1985) | A verificar |
| 8 | Exactitud del régimen SOCIMI (Ley 11/2009 + Ley 22/2021 + Ley 38/2022) — distribuciones, gravamen 15 % no distribuido | A verificar |
| 9 | Conformidad con RD 9/2005 sobre suelos contaminados + declaración del estado del suelo | A verificar |
| 10 | Exactitud del régimen IED (RD-Ley 8/2020) — sectores estratégicos | A verificar |
| 11 | Conformidad PBC-FT (Ley 10/2010) — sujetos obligados + umbral 10.000 EUR alquiler | A verificar |
| 12 | Conservación 10 años (art. 25 Ley 10/2010) correctamente configurada | A verificar |
| 13 | Adecuación de las consideraciones lingüísticas para Comunidades con lengua cooficial | A verificar |
| 14 | Estipulaciones DORA para vehículos regulados (desde enero de 2025) | A verificar |
| 15 | Protección de las transferencias transfronterizas (ES-US para proveedores IA) | A verificar |

---

## 14. Anexos

### Anexo A — Glosario

* **AEPD** — Agencia Española de Protección de Datos
* **AJD** — Actos Jurídicos Documentados
* **API** — Agente de la Propiedad Inmobiliaria
* **AVM** — Automated Valuation Model
* **CC** — Código Civil
* **CCAA** — Comunidades Autónomas
* **CCT** — Cláusulas Contractuales Tipo
* **CEE** — Certificado de Eficiencia Energética
* **CNMV** — Comisión Nacional del Mercado de Valores
* **DORA** — Digital Operational Resilience Act
* **DPA** — Data Processing Agreement
* **DPD** — Delegado de Protección de Datos
* **EEE** — Espacio Económico Europeo
* **ENS** — Esquema Nacional de Seguridad
* **FII** — Fondo de Inversión Inmobiliaria
* **FRIA** — Fundamental Rights Impact Assessment
* **GPAI** — General-Purpose AI
* **IBI** — Impuesto sobre Bienes Inmuebles
* **IED** — Inversiones Extranjeras Directas
* **IIVTNU** — Impuesto sobre el Incremento de Valor de los
  Terrenos de Naturaleza Urbana (plusvalía municipal)
* **IPC** — Índice de Precios al Consumo
* **IS** — Impuesto sobre Sociedades
* **ITP** — Impuesto sobre Transmisiones Patrimoniales
* **IVA** — Impuesto sobre el Valor Añadido
* **LAU** — Ley de Arrendamientos Urbanos (Ley 29/1994)
* **LH** — Ley Hipotecaria
* **LIIC** — Ley 35/2003 de Instituciones de Inversión Colectiva
* **LIVA** — Ley del IVA
* **LMVSI** — Ley del Mercado de Valores e Instrumentos Financieros
  (RDLeg 4/2015)
* **LOPDGDD** — Ley Orgánica 3/2018 de Protección de Datos Personales
  y Garantía de los Derechos Digitales
* **MSA** — Master Service Agreement
* **PBC-FT** — Prevención del Blanqueo de Capitales y de la
  Financiación del Terrorismo
* **PEP** — Persona Expuesta Políticamente
* **PGOU** — Plan General de Ordenación Urbana
* **PROV** — marcador de procedencia Cyrenza
* **RDL** — Real Decreto-Ley
* **RDLeg** — Real Decreto Legislativo
* **RETT** — Real Estate Transfer Tax (ITP)
* **RGPD** — Reglamento General de Protección de Datos
* **SEPBLAC** — Servicio Ejecutivo de la Comisión de Prevención
  del Blanqueo de Capitales
* **SGIIC** — Sociedad Gestora de Instituciones de Inversión Colectiva
* **SOCIMI** — Sociedad Cotizada Anónima de Inversión en el Mercado
  Inmobiliario (REIT español)
* **STC** — Sentencia del Tribunal Constitucional
* **TIA** — Transfer Impact Assessment
* **TRLSRU** — Texto Refundido de la Ley del Suelo y Rehabilitación
  Urbana

### Anexo B — Contactos

* **DPD Cyrenza** — comunicado en el DPA
* **Equipo de seguridad Cyrenza** — comunicado en el contrato marco
* **Procedimiento de emergencia (incidente de seguridad)** — hotline
  24/7 comunicada en el DPA

---

## English Summary

This document is the Spanish Commercial Real Estate compliance
narrative for Cyrenza, the AI platform serving Spanish CRE actors —
institutional investors (SOCIMI; real-estate funds; PE/RE
vehicles); SGIIC management companies (CNMV-regulated); licensed
real-estate brokers (API + non-collegiate operators); property
administrators (administradores de fincas); developers; long-term
holders.

**Frameworks addressed:**

1. **Property law** — Civil Code arts. 348 ss. (real rights);
   art. 1280 CC (escritura pública mandatory for real-estate
   transfers); art. 1875 CC (mortgages); Ley Hipotecaria + fe
   pública registral (art. 34 LH) — title insurance NOT customary
   in Spain (functional substitute via good-faith protection)
2. **Catastro vs Registro** — administrative cadastre distinct from
   Property Registry; coordinated since Ley 13/2015
3. **Real Estate Transfer Tax** — ITP by Comunidad Autónoma (6 %
   Madrid; 10 % Cataluña; etc.) + AJD on notarial deeds; IVA 21 %
   + AJD on new builds + opt-out from VAT exemption (art. 20.Dos
   LIVA) for commercial transactions between VAT operators
4. **Share-deal anti-avoidance** — art. 314 LMVSI (formerly art. 108
   LMV); three cumulative tests (asset > 50 % RE; control acquired;
   tax-avoidance motive)
5. **Plusvalía municipal (IIVTNU)** — STC 182/2021 unconstitutional;
   RD-Ley 26/2021 reform (objective + real options)
6. **Commercial leases** — LAU Ley 29/1994 Title III (arrendamiento
   para uso distinto del de vivienda); largely contractual freedom;
   no equivalent of French statut des baux commerciaux protective
   regime; rentas antiguas transitional regime (pre-1985 Boyer
   Decree) for major historical centres
7. **SOCIMI regime** — Ley 11/2009 (modified 2012, 2021, 2022); SA
   listed; min capital €5m; 80 % asset/income in RE; 80 % rental
   distribution; 15 % tax on undistributed profits since Ley
   22/2021
8. **Planning + environmental** — RDLeg 7/2015 (TRLSRU) + Comunidad
   Autónoma legislation (Cataluña, Madrid, Andalucía, etc.); RD
   9/2005 contaminated soils; RD 235/2013 energy efficiency
   certificate
9. **Foreign investment screening (IED)** — RD-Ley 8/2020 strategic
   sectors regime; CRE touchpoints (data centres, critical
   infrastructure, etc.)
10. **AML / CFT (PBC-FT)** — Ley 10/2010; brokers + RE managers +
    rental intermediaries (above EUR 10,000 monthly rent threshold);
    SEPBLAC reporting; **10-year retention** (art. 25 Ley 10/2010 —
    extended from 5 years)
11. **AI Act compliance** — credit-scoring (Annex III §5(b))
    potentially triggered by tenant-screening AI; FRIA + human
    oversight + serious-incident documentation required for deployers
12. **Linguistic considerations** — Catalan, Valencian, Galician
    and Basque are co-official languages in their respective
    Comunidades Autónomas; urbanistic + cadastral documentation may
    be in co-official language
13. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO
    27018:2019; ENS (Spanish National Security Scheme) Medium /
    potentially High under evaluation; DORA contract clauses for
    regulated vehicles

**Spain-specific notes:**

* Madrid (`eu-south-2`) is default region for Spanish tenants;
  cross-border to US blocked by default
* Title insurance not customary; notarial system + fe pública
  registral serve as functional substitute
* ITP varies materially by Comunidad Autónoma — structuring through
  IVA opt-out is a standard CRE optimisation
* Pre-1985 (Boyer Decree) rent-controlled leases remain a material
  factor for prime urban retail valuations
* CRE professional-output review service `cre-professional-output-review` enforces
  ES-specific blocking / major issues at synthesis time

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Madrid hosting default; EU-only by default
* **10-year retention** for AML / KYC artefacts (Ley 10/2010 art. 25)
* Foundation model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to source

**Contractual representations:**

* DPA aligned with Art. 28 GDPR + LOPDGDD
* CNMV-aligned outsourcing clauses for regulated tenants
* DORA-compliant clauses for regulated tenants from January 2025
* Hosting commitment in Madrid; no transfer outside EU without
  explicit opt-in
* No reuse of tenant data for training (foundation models OR Cyrenza)
* Annual client right-to-audit + ad-hoc audit rights
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for AML breach
  + personal data breaches

**Status:** DRAFT — outside Spanish real-estate / tax / data-
protection counsel review pending. Verification checklist (15 items)
provided in section 13.

**Date:** May 2026
