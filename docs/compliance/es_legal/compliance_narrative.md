# Cyrenza — Cumplimiento normativo aplicable a despachos de abogados españoles

**Estado:** BORRADOR (pendiente de validación por abogado español
especializado en derecho digital + deontología profesional)
**Fecha del borrador:** Mayo 2026
**Ámbito:** Cumplimiento de la plataforma Cyrenza para despachos de abogados
inscritos en colegios de abogados españoles (Ilustre Colegio de Abogados
de Madrid, Barcelona, y resto de colegios autonómicos)
**Audiencia:** Director de Sistemas / DPO / Decano del despacho /
Comité de Ética interno; jurista interno responsable de la evaluación
de soluciones de IA jurídica; auditor externo

---

## 1. Resumen ejecutivo

Este documento describe la postura de cumplimiento de Cyrenza respecto
a los requisitos normativos y deontológicos aplicables a despachos de
abogados inscritos en colegios españoles cuando utilizan una plataforma
de IA para la producción de prestaciones jurídicas a sus clientes.

Cyrenza proporciona una plataforma SaaS de inteligencia artificial
generativa especializada por vertical (jurídica, financiera, inmobiliaria
comercial, residencial, seguros, consultoría, marketing, operaciones)
con 187+ agentes especialistas. El presente documento aborda la vertical
jurídica en el mercado español.

**Marcos normativos y deontológicos de referencia:**

1. **Estatuto General de la Abogacía Española (EGAE)** — Real Decreto
   135/2021, aprobado por el Consejo General de la Abogacía Española
2. **Ley 2/1974 de Colegios Profesionales**
3. **Código Deontológico de la Abogacía Española** — aprobado por el
   Consejo General el 6 de marzo de 2019, modificado posteriormente
4. **Estatuto del Ilustre Colegio de Abogados de Madrid (ICAM)** /
   **Normativa interna del Ilustre Colegio de la Abogacía de Barcelona
   (ICAB)** y demás colegios autonómicos
5. **Reglamento (UE) 2016/679 (RGPD)** — Reglamento General de
   Protección de Datos
6. **Ley Orgánica 3/2018 de Protección de Datos Personales y garantía
   de los derechos digitales (LOPDGDD)**
7. **Ley 10/2010 de prevención del blanqueo de capitales y de la
   financiación del terrorismo + Real Decreto 304/2014** —
   Reglamento de la Ley 10/2010
8. **Ley 22/2003 Concursal — actualmente Real Decreto Legislativo
   1/2020 Texto Refundido de la Ley Concursal** (relevante para
   secreto profesional en concurso)
9. **Reglamento (UE) 2024/1689 (AI Act)**
10. **Código Penal — Ley Orgánica 10/1995 — esp. art. 199 + 198**
    (sanción penal del secreto profesional)

---

## 2. Marco deontológico (EGAE + Código Deontológico)

### 2.1 Principios esenciales de la abogacía

Conforme al **artículo 21 EGAE** y al **Código Deontológico**, la
abogacía española se rige por:

* **Independencia** (art. 21.1 EGAE) — el abogado actuará con
  independencia frente a cualquier interés personal, financiero, o
  de terceros
* **Dignidad, probidad, decoro y honor**
* **Libertad y secreto profesional**
* **Confraternidad y colaboración con la Administración de Justicia**

Cyrenza está diseñada para preservar estos principios: la plataforma
proporciona herramientas de apoyo a la decisión y producción de
contenido, sin sustituir nunca el juicio profesional del abogado. Las
prestaciones producidas con asistencia de Cyrenza son obra del
abogado, quien asume la responsabilidad profesional íntegra.

### 2.2 Secreto profesional

El **artículo 5 del Código Deontológico** y el **artículo 32 EGAE**
reconocen el secreto profesional como **derecho-deber del abogado**.
Cubre:

* La identidad del cliente
* El contenido de las consultas y los asuntos
* Las correspondencias (con la salvedad de las "no confidenciales"
  expresamente designadas)
* Los documentos confiados
* Las notas de entrevista
* Cualquier elemento conocido en el ejercicio profesional

**Sanción penal:** El **artículo 199 del Código Penal** sanciona con
prisión de uno a cuatro años + multa + inhabilitación especial la
revelación del secreto profesional. El **artículo 198 CP** agrava la
sanción cuando se realiza con ánimo de lucro o causando un perjuicio.

**Consecuencias para el uso de Cyrenza:**

1. **Alojamiento de datos en jurisdicción respetuosa del secreto
   profesional** — Cyrenza ofrece alojamiento en España (región
   `eu-west-3` Madrid actualmente en evaluación; `eu-west-1` Dublín
   por defecto), Francia (`eu-west-3` París), Alemania (`eu-central-1`
   Frankfurt), o Irlanda (`eu-west-1` Dublín), evitando jurisdicciones
   incompatibles con el secreto profesional español.

2. **Aislamiento estricto entre despachos (multi-tenancy)** — los
   datos de un despacho jamás son accesibles a otro despacho cliente
   de Cyrenza. Seguridad técnica: Row-Level Security PostgreSQL +
   aislamiento Weaviate por tenant + cifrado por tenant.

3. **Aislamiento por asunto (matter-level isolation)** — dentro de
   un mismo despacho, Cyrenza permite el aislamiento por asunto de
   cliente, facilitando la implementación de barreras éticas internas
   (ethical walls / murallas chinas) para conflictos de interés.

4. **Sin uso de datos del cliente para entrenamiento de modelos** —
   los datos tratados por Cyrenza para un despacho cliente NUNCA se
   utilizan para entrenar o mejorar los modelos de fundación
   (Anthropic Claude, OpenAI GPT, Google Gemini). Compromiso
   contractual formalizado en el Acuerdo de Tratamiento de Datos
   (DPA) con cada proveedor.

5. **Prohibición de acceso del personal Cyrenza a los datos del
   cliente** — el personal Cyrenza no tiene acceso a los datos
   profesionales de los despachos clientes salvo solicitud explícita
   del cliente para soporte técnico. Toda intervención queda
   registrada en log de auditoría inalterable.

6. **Cifrado de extremo a extremo** — los datos se cifran en reposo
   (AES-256) y en tránsito (TLS 1.3). Las claves se gestionan
   mediante KMS (Google Cloud KMS / AWS KMS) con rotación periódica.

### 2.3 Conflictos de intereses

El **artículo 28 EGAE** y el **artículo 13 del Código Deontológico**
prohíben al abogado representar intereses contrapuestos o utilizar
información confidencial de un cliente en perjuicio o sin
consentimiento.

Cyrenza facilita el cumplimiento mediante:

* **Mecanismo nativo de barreras éticas** — los despachos pueden
  configurar murallas chinas entre equipos de litigación + transaccional
  + arbitraje, garantizando aislamiento técnico
* **Detección de conflictos** — agente `legal-conflict-checker` que
  produce informes de conflictos cruzando bases de datos de clientes
  + asuntos
* **Audit log inalterable** de accesos cross-matter
* **Validación por administrador** del despacho para levantamiento
  de barrera

### 2.4 Trabajos del Consejo General de la Abogacía Española (CGAE) sobre IA

El CGAE ha iniciado trabajos sobre el uso de la inteligencia artificial
en el ejercicio profesional. Orientaciones en curso:

* **Deber de competencia** — el abogado que utilice IA debe entender
  sus límites y verificar sistemáticamente las producciones (referencias
  jurisprudenciales, artículos citados, análisis jurídicos)
* **Deber de información al cliente** — informar al cliente del uso
  de herramientas de IA en la producción de la prestación
* **Deber de prudencia** — no confiar a la IA tareas que requieran
  juicio humano (negociación, defensa procesal, asesoramiento
  estratégico de alta sensibilidad)
* **Verificación sistemática de las producciones** — el abogado debe
  releer y verificar toda producción de IA antes de incluirla en
  prestación al cliente

Cyrenza integra dispositivos técnicos para facilitar el cumplimiento:

* **Sistema de revisor automático (artifact reviewer)** — cada
  entregable producido pasa por un agente revisor especializado que
  verifica coherencia, citaciones, y riesgos antes de entrega
* **Marcadores de procedencia (PROV markers)** — toda afirmación
  factual queda vinculada a su fuente (documento del cliente,
  investigación jurisprudencial, base de conocimiento del despacho)
* **Indicadores de confianza** — Cyrenza señala visualmente los
  pasajes generados sin fuente fiable o basados en estimaciones

---

## 3. Protección de datos personales (RGPD + LOPDGDD)

### 3.1 Marco general

Cyrenza trata datos personales en el marco del servicio. La sociedad
actúa como **encargado del tratamiento** conforme al art. 4.8 RGPD por
cuenta de sus clientes (despachos), que son **responsables del
tratamiento** conforme al art. 4.7.

**Bases jurídicas del tratamiento:**

* Ejecución del contrato (art. 6.1.b RGPD)
* Interés legítimo del responsable (art. 6.1.f RGPD) — mejora del
  servicio, seguridad
* Consentimiento (art. 6.1.a RGPD) — funcionalidades opcionales

### 3.2 Categorías de datos tratados

* **Datos de identificación del usuario** — nombre, apellidos, dirección
  de correo electrónico profesional, función, despacho
* **Datos profesionales confiados por el cliente** — documentos
  jurídicos, notas, análisis, comunicaciones con el cliente final,
  documentos procesales (algunos pueden incluir datos personales de
  terceros — clientes del despacho, contrapartes, testigos, etc.)
* **Datos técnicos** — logs de acceso, métricas de rendimiento

**Datos sensibles** (art. 9 RGPD + arts. 9-10 LOPDGDD) — Cyrenza puede
tratar datos sensibles en el uso por los abogados (datos de salud,
opiniones políticas, condenas penales, etc.). El tratamiento queda
sujeto a:

* Régimen general RGPD + LOPDGDD
* Ley 41/2002 reguladora de la autonomía del paciente para datos de
  salud
* RD 1720/2007 (parcialmente vigente)

### 3.3 Localización de datos + transferencias internacionales

**Regiones de almacenamiento disponibles para despachos españoles:**

* **España (Madrid)** — `eu-west-3` (en evaluación; previsión H2 2026)
* **Irlanda (Dublín)** — `eu-west-1` (predeterminada actualmente)
* **Alemania (Frankfurt)** — `eu-central-1`
* **Francia (París)** — `eu-west-3`

**Transferencias fuera de la UE:**

Compromiso de no transferir datos del despacho cliente fuera de la
UE sin consentimiento explícito, salvo:

* Llamadas API a modelos de fundación — predeterminadamente en regiones
  europeas; transferencias fuera de la UE solo si el modelo solicitado
  no está disponible en región UE y con consentimiento del tenant
* Soporte técnico — acceso del personal Cyrenza basado fuera de la UE
  solo bajo solicitud explícita + trazabilidad completa

**Garantías para transferencias fuera de la UE (art. 46 RGPD):**

* Cláusulas contractuales tipo (CCT) de la Comisión Europea (Decisión
  2021/914)
* Evaluación de impacto de las transferencias (TIA) conforme a la
  sentencia TJUE Schrems II (C-311/18, 16 de julio de 2020)
* Medidas suplementarias técnicas (cifrado de extremo a extremo,
  pseudonimización donde aplique)
* No transferencia a Estados Unidos de datos amparados por el secreto
  profesional español sin acuerdo explícito + DPA reforzado

### 3.4 Derechos de las personas

Cyrenza proporciona a los despachos clientes (responsables del
tratamiento) los medios técnicos para responder a los derechos:

* **Derecho de acceso** (art. 15 RGPD) — endpoint API + export GDPR
* **Derecho de rectificación** (art. 16 RGPD)
* **Derecho de supresión** (art. 17 RGPD) — endpoint
  `/v1/gdpr/data-purge` con cascada completa + plazo 30 días
* **Derecho de limitación** (art. 18 RGPD)
* **Derecho de portabilidad** (art. 20 RGPD) — export en formato
  estructurado
* **Derecho de oposición** (art. 21 RGPD)
* **Decisiones automatizadas** (art. 22 RGPD) — Cyrenza no toma
  decisiones puramente automatizadas con efectos jurídicos

### 3.5 Seguridad del tratamiento (art. 32 RGPD)

* **Cifrado** — AES-256 en reposo; TLS 1.3 en tránsito; rotación de
  claves cada 90 días
* **Pseudonimización** — donde técnicamente posible
* **Disponibilidad** — SLA 99,9%; copias de seguridad diarias; PRA
  testado anualmente
* **Pruebas de seguridad** — pen-test trimestral por tercero externo
  cualificado; auditoría anual SOC 2 Type II; certificación ISO 27001
  + ISO 27018
* **Detección de intrusión** — SIEM 24/7 + equipo SOC dedicado
* **Gestión de incidentes** — procedimiento documentado + notificación
  AEPD en 72h en caso de violación (art. 33 RGPD) + notificación a
  los despachos clientes en 24h

### 3.6 Notificación de violaciones (arts. 33-34 RGPD)

* **AEPD** — 72 horas
* **Despacho cliente** — 24 horas
* **Personas afectadas** (art. 34 RGPD) — bajo responsabilidad del
  despacho cliente con asistencia de Cyrenza

### 3.7 Delegado de Protección de Datos (DPO)

Cyrenza ha designado un DPO inscrito ante la AEPD; coordenadas
comunicadas en el DPA con cada despacho cliente.

### 3.8 Autoridad de control — AEPD

La autoridad competente para Cyrenza en España es la **Agencia Española
de Protección de Datos (AEPD)**, sede en C/Jorge Juan, 6, 28001 Madrid.

Cyrenza coopera plenamente con la AEPD. Los despachos clientes
conservan su derecho de reclamación ante la AEPD.

---

## 4. Prevención del blanqueo de capitales y financiación del
terrorismo (Ley 10/2010 + RD 304/2014)

### 4.1 Marco aplicable a los abogados españoles

Los abogados españoles están sujetos a las obligaciones de prevención
del blanqueo de capitales y financiación del terrorismo (PBC/FT)
conforme al **artículo 2.1.ñ de la Ley 10/2010** cuando participen en:

* Operaciones financieras o inmobiliarias para el cliente
* Constitución, gestión, o administración de sociedades
* Constitución, gestión, o administración de fideicomisos, trusts, o
  estructuras similares
* Creación, gestión, o administración de fondos de inversión
* Compraventa de fondos de comercio, participaciones, o acciones

La autoridad de control es el **SEPBLAC (Servicio Ejecutivo de la
Comisión de Prevención del Blanqueo de Capitales)**, organismo del
Ministerio de Asuntos Económicos y Transformación Digital.

### 4.2 Aporte de Cyrenza al cumplimiento PBC/FT

* **Verificación de identidad del cliente (KYC)** — agente
  `legal-client-onboarding` produce fichas KYC estructuradas
  (PEP, sanciones, listas consolidadas EU + ONU)
* **Evaluación de riesgos** — clasificación del riesgo PBC/FT
  (bajo / estándar / alto)
* **Documentación de diligencias** — pistas de auditoría automáticas
* **Filtrado de sanciones** — integración opcional con bases de
  sanciones (UE, OFAC, ONU)

**IMPORTANTE:** Cyrenza no sustituye el juicio del abogado en cuanto
a la calificación de una situación como sospechosa al sentido del
art. 18 Ley 10/2010. La declaración de sospecha al SEPBLAC sigue
siendo decisión del abogado.

### 4.3 Conservación de datos PBC/FT

Conforme al **art. 25 Ley 10/2010**, los abogados deben conservar la
documentación durante **10 años** desde la finalización de la relación
de negocios.

Cyrenza configura automáticamente un periodo de retención de 10 años
para fichas KYC + documentos de diligencia PBC/FT, con bloqueo contra
supresión prematura.

---

## 5. AI Act — Reglamento europeo 2024/1689

### 5.1 Aplicación a Cyrenza y despachos usuarios

El Reglamento (UE) 2024/1689 entró en vigor el 1 de agosto de 2024
con aplicación progresiva (2025-2027).

**Clasificación de Cyrenza:** Sistema de IA de finalidad general
(GPAI) conforme al art. 3.63 AI Act, basado en modelos de fundación.
Como integrador (art. 25), Cyrenza asume:

* Documentación técnica (art. 53)
* Política de respeto del derecho de autor (art. 53.1.c)
* Transparencia (art. 53.1.d)
* Marcado de salidas generadas por IA (art. 50.2)

**Aplicaciones de alto riesgo (Anexo III):**

* Anexo III §8.a — Sistemas usados por autoridades judiciales o en
  su nombre. Despachos prestadores de servicios a autoridades
  judiciales (peritajes, asesoramiento) actúan como **desplegadores**
  (art. 3.4) y asumen:
  - Evaluación de impacto sobre derechos fundamentales (FRIA) (art. 27)
  - Supervisión humana adecuada (art. 14)
  - Documentación de incidentes graves (art. 73)

Cyrenza proporciona el marco técnico (logs exhaustivos, mecanismos
de supervisión humana integrados, alertas automáticas).

### 5.2 Implementación española del AI Act

* **AESIA (Agencia Española de Supervisión de la Inteligencia
  Artificial)** — creada por el RD 729/2023; primera agencia nacional
  de IA en la UE
* Coordinación con AEPD para protección de datos + biométrica
* Coordinación con CNMC + Banco de España para servicios financieros

### 5.3 Obligación de información al cliente (art. 50 AI Act)

Para los despachos usuarios:
* Recomendación: incluir mención en hojas de encargo o condiciones
  generales precisando el uso de IA en producción de prestaciones
* Modelo de mención disponible en anexos de los acuerdos de servicio
  Cyrenza

---

## 6. Certificaciones y auditorías

* **SOC 2 Type II** — auditoría anual; informe disponible bajo NDA
* **ISO 27001:2022** — vigente
* **ISO 27018:2019** — vigente
* **ENS (Esquema Nacional de Seguridad)** — Real Decreto 311/2022;
  evaluación en curso para nivel ALTO; certificación esperada Q1 2027
  para despliegues a sector público
* **HDS (Hébergeur de Données de Santé — Francia)** — equivalente
  español pendiente de identificación; ENS Alto cubre la mayoría de
  los casos de salud para sector público
* **CCN-CERT** — coordinación con Centro Criptológico Nacional para
  incidentes
* **Pen-test trimestral** — tercero externo cualificado
* **Auditoría anual ISO 27001 + 27018** — organismo certificador
  acreditado

---

## 7. Postura de control

### 7.1 Gobernanza

* Comité de Dirección de Seguridad — trimestral
* Política de seguridad de la información formalizada + revisión anual
* Carta de uso aceptable + formación obligatoria anual

### 7.2 Identidad y control de acceso

* SSO obligatorio para acceso al plano de control Cyrenza
* MFA obligatorio para administradores
* Principio del mínimo privilegio
* Revisión trimestral de derechos de acceso
* Revocación en una hora tras finalización de relación laboral

### 7.3 Protección de datos

* Cifrado en reposo AES-256 (KMS, rotación 90 días)
* Cifrado en tránsito TLS 1.3 mínimo
* Tokenización de identificadores sensibles en logs
* Anonimización/pseudonimización para desarrollo y pruebas

### 7.4 Confidencialidad del cliente

* Multi-tenancy estricto — Row-Level Security PostgreSQL + aislamiento
  Weaviate por tenant + cifrado por tenant
* Aislamiento por asunto opcional
* Sin "machine learning sobre datos del cliente" sin opt-in explícito

### 7.5 Barreras éticas (Ethical Walls)

* Mecanismo nativo para despachos multipráctica
* Audit log inalterable de accesos cross-matter
* Validación por administrador del despacho para levantamiento

### 7.6 Gestión de incidentes

* Plan de respuesta documentado + testado anualmente
* Equipo SOC 24/7
* SLA notificación: 24h despachos / 72h AEPD / inmediato (< 4h)
  para incidentes mayores

### 7.7 Auditoría + journalización

* Logs de acceso 12 meses (extensible hasta 7 años)
* Logs inmutables (write-once) para operaciones críticas
* Export disponible vía API
* Detección de anomalías por SIEM + alertas tiempo real

---

## 8. Representaciones y garantías contractuales

En el Master Service Agreement (MSA):

1. **Cumplimiento normativo** — RGPD, AI Act, normativa española y
   europea
2. **Alojamiento** — región elegida (predeterminada Irlanda; España H2
   2026); sin transferencia fuera UE sin consentimiento
3. **No reutilización de datos** — sin entrenamiento de modelos, sin
   mejora de Cyrenza para otros despachos sin opt-in
4. **Subcontratistas** — lista comunicada + notificación previa
   de cambios
5. **Auditoría cliente** — anual, presencial o remota, con preaviso
6. **Reversibilidad** — restitución en formato estándar; supresión
   completa en 30 días
7. **Limitación de responsabilidad** — 12 meses de cuotas estándar
   SaaS B2B; sin tope para violación de secreto profesional + datos
   personales
8. **Seguro profesional** — RC profesional + ciber + brecha datos

---

## 9. Lista de verificación para abogado-asesor externo (DRAFT review)

| # | Punto a verificar | Estado |
|---|---|---|
| 1 | Exactitud de referencias EGAE + Código Deontológico (numeración, contenido) | A verificar |
| 2 | Cumplimiento con jurisprudencia reciente sobre secreto profesional + Cód. Penal art. 199 | A verificar |
| 3 | Coherencia con posiciones recientes del CGAE sobre IA jurídica | A verificar |
| 4 | Exactitud de umbrales + plazos PBC/FT (Ley 10/2010 + RD 304/2014) | A verificar |
| 5 | Validación de estructura responsable / encargado para Cyrenza | A verificar |
| 6 | Conformidad de procedimiento de notificación AEPD (72h + 24h despacho) | A verificar |
| 7 | Exactitud de referencias AI Act (especialmente Anexo III §8.a) | A verificar |
| 8 | Adecuación de mención sobre transferencias fuera UE post-Schrems II | A verificar |
| 9 | Validación de recomendaciones operacionales | A verificar |
| 10 | Coherencia de retención PBC/FT (10 años vs 5 años Francia) | A verificar |
| 11 | Conformidad de filtrado SEPBLAC + procedimiento sospechas | A verificar |
| 12 | Validación de certificaciones mencionadas (ENS Alto cible) | A verificar |
| 13 | Validación cláusulas contractuales MSA | A verificar |
| 14 | Adecuación de gobernanza para AESIA y AI Act | A verificar |
| 15 | Verificación procedimiento de reversibilidad (30 días vs requisitos colegiales) | A verificar |
| 16 | Adecuación de aplicación de regímenes autonómicos (Cataluña, País Vasco) si aplican | A verificar |

---

## 10. Anexos

### Anexo A — Glosario

* **CGAE** — Consejo General de la Abogacía Española
* **EGAE** — Estatuto General de la Abogacía Española
* **ICAM / ICAB** — Ilustres Colegios de Abogados de Madrid / Barcelona
* **AEPD** — Agencia Española de Protección de Datos
* **SEPBLAC** — Servicio Ejecutivo de Prevención del Blanqueo de
  Capitales
* **AESIA** — Agencia Española de Supervisión de la Inteligencia
  Artificial
* **CCN-CERT** — Centro Criptológico Nacional / Computer Emergency
  Response Team
* **ENS** — Esquema Nacional de Seguridad
* **DPO** — Delegado de Protección de Datos
* **DPA** — Data Processing Agreement
* **PBC/FT** — Prevención del Blanqueo de Capitales y de la
  Financiación del Terrorismo
* **SAR** — Suspicious Activity Report (declaración de sospecha)
* **TIA** — Transfer Impact Assessment
* **FRIA** — Fundamental Rights Impact Assessment

### Anexo B — Coordenadas

* **DPO Cyrenza** — comunicado en el DPA
* **Equipo de seguridad Cyrenza** — comunicado en el contrato-marco
* **Procedimiento de urgencia (incidente seguridad)** — hotline 24/7
  comunicada en el DPA

---

## English Summary

This document is the Spanish Legal compliance narrative for Cyrenza,
the AI platform serving law firms registered with Spanish bar
associations (Madrid Bar — ICAM, Barcelona Bar — ICAB, autonomous
regional bars).

**Frameworks addressed:**

1. **Profession of abogado** — Estatuto General de la Abogacía
   Española (EGAE — RD 135/2021); Código Deontológico (CGAE 2019,
   modified); regional bar statutes (ICAM, ICAB, etc.)
2. **Professional secrecy** — Article 199 Código Penal (criminal
   sanction: 1-4 years prison + fine + special disqualification);
   Article 32 EGAE + Article 5 Código Deontológico (secrecy as
   right-and-duty)
3. **Data protection** — GDPR + LOPDGDD (Ley Orgánica 3/2018); AEPD
   supervisory authority; 72-hour breach notification (Cyrenza commits
   to 24-hour notification to client firms)
4. **AML** — Ley 10/2010 + RD 304/2014; 10-year retention of KYC
   documents (longer than France's 5 years); SEPBLAC reporting
5. **EU AI Act 2024/1689** — phased application 2025-2027; AESIA
   (Spanish AI agency, first in EU); Annex III §8a covers AI used
   by/for judicial authorities; FRIA + human oversight obligations
   apply to law firms acting as deployers
6. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO 27018:2019;
   ENS (Esquema Nacional de Seguridad) Alto target Q1 2027 for
   public-sector deployments

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Matter-level isolation + ethical walls for conflict-of-interest
  management
* Default hosting in `eu-west-1` (Dublin); Spanish Madrid region
  (`eu-west-3` planned H2 2026); options for Frankfurt and Paris
* Cross-border AI inference disabled by default; opt-in via tenant
  parameter `cross_border_inference_consent`
* Foundation model providers contractually prohibited from using
  tenant data for training (Anthropic, OpenAI, Google)
* PROV markers tie every factual statement in artifacts back to
  source

**Contractual representations:**

* Hosting commitment in chosen region; no transfer outside EU without
  explicit opt-in
* No reuse of tenant data for training (foundation models OR Cyrenza)
* Annual client right-to-audit
* Reversibility — data restitution in standard formats; full deletion
  within 30 days post-restitution
* Liability: capped at 12 months of fees (standard SaaS B2B); uncapped
  for professional secrecy + personal data breaches (subject to force
  majeure)
* Insurance: professional liability + cyber + data breach with
  market-aligned limits

**Status:** DRAFT — outside Spanish counsel review pending. Verification
checklist (16 items) provided in section 9.

**Date:** May 2026
