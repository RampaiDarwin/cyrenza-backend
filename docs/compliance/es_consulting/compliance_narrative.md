# Cyrenza — Cumplimiento normativo para prestadores españoles de servicios de consultoría (estrategia, gestión, auditoría, asesoría fiscal y laboral, consultoría TI)

**Estado:** BORRADOR (a validar por abogado español especializado en
derecho de las profesiones reguladas + protección de datos +
contratación pública antes de su distribución a clientes)
**Fecha del borrador:** Mayo de 2026
**Ámbito:** Cumplimiento de la plataforma Cyrenza para prestadores
españoles de servicios de consultoría — despachos de consultoría
estratégica y de gestión (estilo MBB y boutiques especializadas);
firmas de auditoría inscritas en el ROAC supervisadas por el ICAC;
despachos de abogados con práctica de consultoría inscritos en
los Colegios de Abogados; asesorías fiscales y laborales; firmas
miembros de los Colegios de Economistas; consultoras TI y
empresas de servicios profesionales digitales; consultoría al
sector público
**Audiencia objetivo:** Director General / Socio / CISO / Delegado
de Protección de Datos (DPD) / Responsable de Cumplimiento de la
firma; jurista interno evaluando soluciones de IA; auditor del
ICAC, del Consejo General de Colegios de Economistas, del Consejo
General de la Abogacía Española; comprador público

---

## 1. Resumen ejecutivo

Este documento describe la postura de cumplimiento de Cyrenza
respecto a los requisitos regulatorios, deontológicos y
contractuales aplicables a los prestadores españoles de servicios
de consultoría que utilicen una plataforma de IA para la producción
de prestaciones profesionales destinadas a sus clientes y
adjudicadores.

Cyrenza ofrece una plataforma SaaS de inteligencia artificial
generativa con especialización vertical (jurídica, financiera,
inmobiliaria comercial, inmobiliaria residencial, seguros,
consultoría, marketing, operaciones) con más de 187 agentes
especialistas. La especialización en consultoría incluye notas de
estrategia, estudios de mercado, informes de due diligence, planes
de reestructuración, planes de integración post-adquisición,
estudios para el sector público, así como papeles de trabajo de
asesoría fiscal y de auditoría.

**Marcos regulatorios y profesionales de referencia:**

1. **Ley 2/1974, de 13 de febrero, sobre Colegios Profesionales** —
   marco general de los colegios profesionales en España; obligatoria
   colegiación para el ejercicio de la profesión cuando así lo exija
   ley estatal
2. **Ley 34/2006, de 30 de octubre, sobre el acceso a las
   profesiones de Abogado y Procurador de los Tribunales** — marco
   de reserva de la profesión jurídica (*equivalente español del
   UPL*)
3. **Estatuto General de la Abogacía Española** (Real Decreto
   135/2021) — deontología, secreto profesional, conflictos de
   intereses
4. **Ley 22/2015, de 20 de julio, de Auditoría de Cuentas** + RD
   2/2021 reglamento que la desarrolla — profesión de auditor
   inscrito en el ROAC; supervisión por el ICAC; reserva de la
   auditoría legal de cuentas
5. **Real Decreto 871/1977, sobre el Estatuto del Economista** y
   Estatuto Orgánico de los Colegios de Economistas — profesión
   de economista
6. **Estatuto General del Consejo General de Colegios de
   Titulados Mercantiles y Empresariales**
7. **Reglamento (UE) 2016/679 (RGPD) + Ley Orgánica 3/2018, de 5
   de diciembre, de Protección de Datos Personales y garantía de
   los derechos digitales (LOPDGDD)** — véase pack es_legal para
   detalle
8. **Ley 10/2010, de 28 de abril, de prevención del blanqueo de
   capitales y de la financiación del terrorismo** + RD 304/2014 —
   asesores fiscales, auditores, abogados (en determinadas
   operaciones); supervisión SEPBLAC
9. **Ley Orgánica 5/2010, de 22 de junio, modificadora del Código
   Penal** — responsabilidad penal de las personas jurídicas
   (artículo 31 bis CP); programa de prevención de delitos
   ("compliance penal" o programa de cumplimiento normativo)
10. **Ley 11/2018, de 28 de diciembre, sobre información no
    financiera y diversidad** — para sociedades obligadas (≥250
    empleados + cifras de balance)
11. **Esquema Nacional de Seguridad (ENS) — RD 311/2022** — para
    contratación pública; requisitos categoría ALTA / MEDIA / BÁSICA
12. **Reglamento (UE) 2024/1689 (Reglamento de IA)** — véase pack
    es_legal + suplemento consultoría a continuación

---

## 2. Marco de las profesiones reguladas de consultoría

### 2.1 Reservas profesionales y ejercicio ilegal (equivalentes UPL)

Tres reservas profesionales centrales para la consultoría:

**(a) Reserva de la abogacía — Ley 34/2006**

La defensa jurídica ante tribunales y la asistencia letrada están
reservadas a abogados colegiados. La consultoría jurídica fuera de
sala (pareceres, contratos, opiniones legales) no es reserva
estricta en el Derecho español, pero su prestación profesional
implica colegiación + cumplimiento del Estatuto General de la
Abogacía. El ejercicio profesional de la abogacía sin colegiación
constituye intrusismo profesional (artículo 403 CP — pena
hasta 2 años + multa).

**(b) Reserva de la auditoría — Ley 22/2015**

La realización de auditorías de cuentas (auditoría legal +
voluntaria) está reservada a auditores inscritos en el ROAC y
sociedades de auditoría registradas. Supervisión por el ICAC
(Instituto de Contabilidad y Auditoría de Cuentas, Ministerio de
Asuntos Económicos). Para EIP (entidades de interés público),
aplicación directa del Reglamento (UE) 537/2014 + régimen
reforzado de independencia + rotación + servicios distintos a
auditoría limitados. Sanciones por intrusismo y por servicios sin
inscripción ROAC.

**(c) Reserva de la asesoría fiscal y de la economía**

A diferencia de Alemania, no existe reserva estricta de la
asesoría fiscal en España. Los economistas, los titulados
mercantiles, los auditores y los abogados pueden prestar asesoría
fiscal. La intrusión profesional puede activarse no obstante en
asesoría laboral (relacionada con representación ante seguridad
social) cuando la prestación equivale a la de un graduado social
sin colegiación.

**Implicaciones para el despliegue de Cyrenza:**

Cyrenza NO es abogado, NO es auditor, NO es economista colegiado.
Cyrenza es una herramienta que asiste al profesional en la
producción de sus prestaciones. La responsabilidad deontológica por
el contenido, la calidad y la idoneidad de la prestación
permanece íntegramente con el profesional firmante.

* Las plantillas de output incluyen por defecto la mención: "Generado
  con asistencia de IA Cyrenza; valoración profesional final y
  responsabilidad corresponden al profesional firmante"
* Los agentes revisores señalan los outputs que rocen una reserva
  profesional (por ejemplo: "Esta afirmación contiene una calificación
  jurídica concreta — verificación por abogado requerida")
* Para consultoras sin profesionales regulados internos, salvaguardas
  explícitas evitan que la IA produzca pareceres jurídicos o opiniones
  de auditoría con apariencia de prestación reservada

### 2.2 Secreto profesional (artículo 199 CP + deontologías)

Abogados (Estatuto General de la Abogacía art. 21), auditores (Ley
22/2015 art. 25), economistas (Código Deontológico CGE) están
sujetos a secreto profesional reforzado. El artículo 199 CP
sanciona la revelación de secretos ajenos por profesional con pena
de 1 a 4 años + multa + inhabilitación.

Para consultoras no reguladas (estrategia, gestión, RR.HH., TI), el
secreto profesional no es estrictamente penal pero contractual
(NDA + obligación implícita de reserva). La protección del secreto
empresarial (Ley 1/2019, transposición de la Directiva 2016/943)
también aplica.

Mecanismos Cyrenza:

* **Aislamiento multi-tenant** (PostgreSQL Row-Level Security +
  aislamiento Weaviate por tenant + cifrado por tenant en reposo +
  en tránsito)
* **Aislamiento por encargo (matter-level)** — dentro del mismo
  tenant, separación por cliente y por engagement
* **Subencargados (proveedores LLM) ligados contractualmente** —
  Acuerdo de Encargo del Tratamiento (art. 28 RGPD) con cláusulas
  de confidencialidad ampliadas; prohibición expresa de
  reutilización de datos para entrenamiento
* **Logs de auditoría inmutables** documentando todo acceso a
  datos del encargo

### 2.3 Independencia (auditores + EIP + servicios distintos a auditoría)

Los auditores supervisados por el ICAC y, para EIP, sometidos al
Reglamento UE 537/2014, deben respetar requisitos reforzados de
independencia:

* Lista negra de servicios prohibidos para mandante de auditoría
* Tope de honorarios servicios distintos = 70 % de la media trienal
* Rotación del socio firmante y de la sociedad de auditoría
* Comisión de Auditoría consultada para preaprobación de
  servicios distintos

Cyrenza apoya:

* **Clasificación del encargo** (auditoría legal / servicios
  distintos / fuera de perímetro) a nivel de expediente
* **Reviewer** señala outputs que podrían generar conflicto de
  independencia (por ejemplo: llevanza de contabilidad para
  mandante de auditoría)
* **Information barriers (murallas chinas)** entre equipos de
  auditoría y equipos de consultoría del mismo tenant

---

## 3. Aceptación del encargo + cumplimiento del alcance

### 3.1 Aceptación del encargo según las deontologías

Verificaciones obligatorias previas:

* Competencia + capacidad de la firma
* Independencia (especialmente auditoría)
* Verificación de ausencia de conflictos de intereses
* Evaluación del riesgo PBC/FT (véase sección 6)
* Ley Orgánica 5/2010 — encaje del encargo en el programa de
  prevención de delitos del cliente

Cyrenza ofrece:

* Workflows de aceptación con checklist conforme ICAC / Consejo
  General de Colegios de Economistas / Estatuto Abogacía
* Herramienta de verificación de conflictos contra base de
  clientes del tenant
* Plantillas de hojas de encargo con cláusulas de honorarios
  conformes (libre pacto en consultoría, marco normativo en
  auditoría, baremos orientativos colegios para algunas
  prestaciones)

### 3.2 Hoja de encargo / carta de encargo

Menciones obligatorias:

* Alcance del encargo (scope-of-work)
* Honorarios (modo de cálculo + tarifa + suplidos + IVA)
* Limitación de responsabilidad (no negociable para auditoría
  legal salvo pacto compatible con la ley; libremente pactada en
  consultoría con límites de la LCGC y la LDC)
* Cláusulas de confidencialidad y seguridad informática

Cyrenza-tool `consulting-engagement-letter-builder` genera hojas
de encargo conformes a los usos ICAC + Consejo General de
Colegios de Economistas + recomendaciones AECOC / AEC.

### 3.3 Control del scope creep

Mecanismos Cyrenza:

* Alcance almacenado de manera estructurada en `engagement_metadata`
* Reviewer señala outputs que excedan el alcance documentado
* Workflow de adenda para extensiones de alcance, con
  consentimiento del cliente registrado

---

## 4. Confidencialidad + tratamiento de los datos del cliente

### 4.1 Tres capas de confidencialidad

1. **Secreto profesional penal** (art. 199 CP) — para abogados,
   auditores, economistas
2. **Secreto empresarial** (Ley 1/2019) — para secretos empresariales
   del cliente: estrategia, datos financieros, I+D, M&A
3. **Protección de datos personales** (RGPD + LOPDGDD) — cuando
   datos de carácter personal (consultoría RR.HH., customer-analytics,
   expedientes del sector público)

### 4.2 Ley 1/2019 de Secretos Empresariales

La transposición de la Directiva 2016/943 exige **medidas
razonables para mantener su carácter secreto** (art. 1.1.b Ley
1/2019). Los datos del encargo en una plataforma de IA deben por
tanto estar protegidos técnica y organizativamente.

Medidas Cyrenza como prueba de protección razonable:

* Cifrado en reposo (AES-256) + en tránsito (TLS 1.3)
* Aislamiento tenant a nivel base de datos y vector store
* RBAC + ABAC con mínimo privilegio
* Logs de auditoría de todos los accesos (trazabilidad forense)
* Certificaciones SOC 2 + ISO 27001 como atestaciones externas

### 4.3 Ciclo de vida de los datos del encargo

* **Recogida** — vía Vault (carga, sync conectores, conversación);
  cada dato clasificado (público / interno / confidencial /
  altamente-confidencial)
* **Almacenamiento** — dentro del perímetro tenant; Madrid
  (`eu-south-2`) por defecto para clientes españoles cuando esté
  disponible, en su defecto Paris (`eu-west-3`)
* **Tratamiento** — por proveedores LLM autorizados bajo Acuerdo
  de Encargo del Tratamiento; sin reutilización para entrenamiento
* **Conservación** — configurable por encargo; estándar 6 años
  para documentación contable (art. 30 C. com.) ; 5 años PBC/FT
  (Ley 10/2010 art. 25); 4 años Hacienda + 3 años plazo
  responsabilidad penal personas jurídicas
* **Supresión** — automática al expirar; a petición del cliente
  antes (art. 17 RGPD)

---

## 5. Prevención del blanqueo de capitales y financiación del terrorismo (PBC/FT)

### 5.1 Estatus de sujeto obligado

La Ley 10/2010 enumera entre los sujetos obligados (art. 2):

* **Auditores de cuentas, contables externos, asesores fiscales y
  consultores fiscales**
* **Notarios, registradores de la propiedad y mercantiles**
* **Abogados, procuradores u otros profesionales independientes**
  (en determinadas operaciones — compraventa de inmuebles,
  gestión de fondos, valores y otros activos, gestión de cuentas,
  organización de aportaciones, creación, explotación o gestión
  de sociedades, fideicomisos o estructuras jurídicas análogas)

Autoridad: SEPBLAC (Servicio Ejecutivo de la Comisión de Prevención
del Blanqueo de Capitales). Para consultoras puras (estrategia,
TI): no son sujetos obligados directos pero pueden recibir
exigencias indirectas vía clientes del sector financiero.

### 5.2 Obligaciones principales

* Identificación formal del cliente (KYC) y del titular real —
  art. 3-7 Ley 10/2010 + Registro de Titularidades Reales (RTR)
* Examen especial de operaciones — art. 17 Ley 10/2010
* Medidas reforzadas para PEP y países alto riesgo — art. 11
* Comunicación de operaciones sospechosas al SEPBLAC — art. 18
* Conservación 10 años — art. 25 Ley 10/2010
* Procedimientos internos + Órgano de Control Interno + experto
  externo en sujetos significativos — art. 26

### 5.3 Aporte Cyrenza

* Agente `consulting-client-onboarding` genera expediente KYC
  estructurado con verificaciones estándar (PEP, sanciones UE +
  ONU, titularidad real)
* Tagging de riesgo con piste d'audit
* Reviewer señala indicios de operación sospechosa — la decisión
  de comunicación al SEPBLAC permanece en el Órgano de Control
  Interno

---

## 6. Anti-corrupción + responsabilidad penal de las personas jurídicas

### 6.1 Marco normativo

* **Ley Orgánica 5/2010, de 22 de junio** (artículo 31 bis CP) —
  responsabilidad penal de las personas jurídicas; programa de
  prevención de delitos como atenuante / eximente
* **Ley Orgánica 1/2015** — refuerzo del régimen del 31 bis;
  introducción del compliance officer y del modelo de organización
  y gestión
* **Artículos 419-427 CP** — cohecho activo y pasivo de funcionario
  público; tráfico de influencias; corrupción en los negocios
  (art. 286 bis CP introducido por la Ley Orgánica 5/2010 y
  reforzado por la Ley Orgánica 1/2015)
* **Ley 10/2010** — interconexión PBC/FT y corrupción
* **Convenio OCDE de lucha contra la corrupción + UNCAC**
* **Ley 11/2018 de información no financiera** — obligaciones de
  reporting para grandes sociedades incluyen lucha contra la
  corrupción

### 6.2 Programa de prevención de delitos (compliance penal)

Para que el programa funcione como atenuante / eximente conforme
al art. 31 bis 5 CP, debe contener al menos:

1. Identificar los delitos a prevenir (mapa de riesgo)
2. Establecer protocolos / procedimientos de toma de decisiones
3. Disponer de modelos de gestión de recursos financieros
   adecuados
4. Imponer obligación de informar (canal de denuncias)
5. Establecer sistema disciplinario interno
6. Verificación periódica del modelo
7. Órgano con poderes autónomos para supervisar el modelo
   (compliance officer)

Norma técnica de referencia: UNE 19601:2017 sobre sistemas de
gestión de compliance penal; certificación opcional con efecto
probatorio.

### 6.3 Riesgos propios de la consultoría

Las consultoras están particularmente expuestas:

* Encargos del sector público — riesgos en fase de licitación
* Encargos internacionales — violaciones potenciales de leyes
  extranjeras (FCPA, UK Bribery Act)
* Aportadores de negocio + comisiones de intermediación
* Beneficios, regalos, hospitality

### 6.4 Apoyo Cyrenza

* Plantillas de programas de prevención conformes al art. 31 bis
  CP + UNE 19601:2017
* Agente `consulting-anti-corruption-due-diligence` para screening
  de terceros (clientes, proveedores, socios)
* Reviewer controla los outputs por formulaciones sospechosas
  (instrucciones de pago sin contraprestación, comisiones falsas)
* Pista de auditoría de todas las recomendaciones del encargo —
  forense

---

## 7. Protección de datos (RGPD + LOPDGDD) para la consultoría

### 7.1 Rol en la arquitectura RGPD

* La firma de consultoría es regularmente **encargada del
  tratamiento** (art. 28 RGPD) para los datos personales de sus
  clientes — por ejemplo: datos de RR.HH. en una reestructuración,
  expedientes de clientes en customer-analytics, datos de pacientes
  en consultoría sanitaria
* Cuando determina su propia finalidad (bases de leads, consultoría
  de marketing con propio targeting), la consultora es
  **responsable del tratamiento** (art. 4-7 RGPD)
* Cyrenza es **subencargado** o encargado según la configuración

### 7.2 Riesgos propios de la consultoría

* Datos RR.HH. — vigilancia sobre categorías especiales del art. 9
  RGPD (salud, afiliación sindical, origen étnico)
* Datos de clientes y profilage — art. 22 RGPD para decisiones
  automatizadas
* Datos del sector público — Disposición Adicional Primera LOPDGDD
  + normativa autonómica de protección de datos
* Encargos internacionales — transferencias fuera de la UE
  (arts. 44 y ss. RGPD; Schrems II)

### 7.3 Coordinación AESIA + AEPD

Desde 2024, AESIA (Agencia Española de Supervisión de la
Inteligencia Artificial) supervisa el cumplimiento del Reglamento
de IA de la UE en España. AEPD (Agencia Española de Protección
de Datos) mantiene su supervisión RGPD. Coordinación formalizada
entre ambas para sistemas de IA con tratamiento de datos
personales.

### 7.4 Medidas Cyrenza

* Acuerdo de Encargo del Tratamiento conforme art. 28 RGPD como
  estándar
* TIA + cláusulas contractuales tipo UE + medidas técnicas
  adicionales para proveedores LLM US
* Plantillas de Evaluación de Impacto en la Protección de Datos
  (EIPD)
* Pseudonimización + minimización de datos por defecto

---

## 8. Gobernanza de IA para la consultoría

### 8.1 Aspectos deontológicos

Ninguna deontología española (Estatuto Abogacía, Código Deontológico
Economistas, normas ICAC) prohíbe el uso de IA. Los principios
permanecen inalterados:

* Valoración profesional independiente del output IA
* Sin asunción de resultados IA sin control
* Secreto profesional + protección de datos en el uso de IA
* Facturación — ganancias de eficiencia IA transparentes

Comunicaciones profesionales 2024-2026 (Consejo General de la
Abogacía Española, ICAC, Consejo General de Colegios de
Economistas):

* IA como herramienta, no como ejercicio profesional
* Responsabilidad conservada por el profesional
* Información al cliente sobre uso de IA recomendada,
  ocasionalmente exigida por la deontología

### 8.2 Reglamento de IA (UE 2024/1689) para la consultoría

Las consultoras son normalmente **responsables del despliegue**
(art. 26 Reglamento de IA). Clasificación alto riesgo posible para:

* Consultoría RR.HH. con screening de candidatos (Anexo III §4)
* Consultoría scoring crediticio para entidades financieras (Anexo
  III §5(b))
* Consultoría sector público sobre evaluación de prestaciones
  sociales (Anexo III §5(a))
* Consultoría educación con decisiones de admisión (Anexo III §3)

Obligaciones del responsable del despliegue:

* Evaluación de impacto en derechos fundamentales (FRIA, art. 27)
* Vigilancia humana (art. 14 + 26)
* Documentación de incidentes graves (art. 73)
* Marcado frente a las personas (art. 50 para contenidos
  sintéticos)

Cyrenza apoya:

* Clasificación del riesgo por encargo
* Reviewers + marcadores de provenance como capa de explicabilidad
* Plantillas FRIA adaptadas al derecho español
* Documentación de incidentes en `incident_log`

### 8.3 AESIA — recomendaciones IA

AESIA (creada en 2023) supervisa el Reglamento de IA en España.
Recomendaciones específicas (2024-2026):

* Inventario de sistemas IA
* Clasificación de riesgo
* Vigilancia humana efectiva
* Pruebas de robustez

Cyrenza incorpora estos principios por defecto.

---

## 9. Residencia de datos + alojamiento

### 9.1 Regiones disponibles

* **Madrid** — `eu-south-2` cuando esté disponible (preferido para
  clientes españoles); en su defecto **Paris** `eu-west-3` (por
  defecto actual)
* **Frankfurt** — `eu-central-1` (opción)
* **Dublín** — `eu-west-1` (opción)
* **Paris + región backup** — opción alta disponibilidad

### 9.2 Limitaciones transfronterizas

Por defecto, no hay transferencia fuera de la UE. Opciones:

* **Delegación a proveedor certificado US-FedRAMP** para casos de
  uso específicos (con opt-in tenant)
* **Opt-in tenant vía `cross_border_inference_consent`** para
  inferencia IA en proveedores internacionales
* Conformidad Schrems II completa (TIA realizado; CCT + medidas
  técnicas adicionales)

### 9.3 Esquema Nacional de Seguridad (ENS) — sector público

Para encargos del sector público en España (administraciones,
sector público estatal y autonómico):

* Conformidad ENS RD 311/2022 categoría MEDIA / ALTA según el tipo
  de encargo
* Cyrenza está en proceso de Declaración de Conformidad ENS
  (objetivo categoría ALTA para 2027)
* Documentación de mapeo SOC 2 + ISO 27001 con anexos ENS

---

## 10. Certificaciones + auditorías

* **SOC 2 Type II** — auditoría anual; informe disponible bajo NDA
* **ISO 27001:2022** — vigente
* **ISO 27018:2019** — vigente (protección de datos personales en
  la nube)
* **ENS — Esquema Nacional de Seguridad RD 311/2022** —
  Declaración de Conformidad categoría ALTA objetivo 2027
  (crítico para consultoría sector público)
* **ISO 42001:2023** (sistema de gestión de IA) — objetivo 2027
* **UNE 19601:2017** mapping para sistemas de gestión de compliance
  penal — disponible para la documentación del cliente

---

## 11. Estipulaciones contractuales

En el Acuerdo Marco (MSA) para consultoras españolas:

1. **Acuerdo de Encargo del Tratamiento conforme art. 28 RGPD**
   con cláusulas de confidencialidad ampliadas que cubran el
   secreto profesional penal (art. 199 CP) — proveedores LLM
   ligados contractualmente
2. **Confidencialidad** con medidas conformes al secreto empresarial
   (Ley 1/2019)
3. **Derechos de auditoría** — anuales por el cliente + ad-hoc por
   motivo legítimo + derechos de auditoría adicionales para
   autoridades de tutela (ICAC, colegios profesionales) bajo
   solicitud
4. **Localización de datos** — España preferentemente, en su
   defecto Paris; contractualmente vinculante
5. **Notificación de subencargados** — información previa de todo
   nuevo proveedor LLM; derecho de oposición
6. **Derechos de terminación** + **portabilidad de datos** +
   **devolución** en formatos estándar (DOCX, XLSX, PDF, JSON, CSV)
7. **Limitación de responsabilidad** — proporcionada y conforme
   con el régimen aplicable; auditoría legal: sin limitación para
   falta disciplinaria; consultoría pura: límite contractual a 12
   meses de honorarios salvo dolo grave y brecha de datos
8. **Seguro** — RC profesional + Cyber + brechas de datos con
   límites conformes al mercado
9. **Reversibilidad** — 30 días de conservación post-restitución
   y supresión certificada

---

## 12. Lista de verificación para abogado externo

| # | Punto | Estado |
|---|---|---|
| 1 | Exactitud de las referencias a Ley 22/2015 / Ley 34/2006 / Ley 10/2010 | A verificar |
| 2 | Coherencia con el Estatuto General de la Abogacía / Código Deontológico Economistas / normas ICAC actualizadas | A verificar |
| 3 | Tratamiento del secreto profesional penal art. 199 CP para subencargados LLM | A verificar |
| 4 | Mecanismos de independencia para auditores ROAC, en particular EIP + servicios distintos a auditoría | A verificar |
| 5 | Salvaguardas Cyrenza para consultoras sin profesionales regulados (riesgo de intrusismo art. 403 CP) | A verificar |
| 6 | Exactitud de los umbrales PBC/FT + plazos de conservación (10 años Ley 10/2010) | A verificar |
| 7 | Conformidad del programa de prevención de delitos al art. 31 bis CP + UNE 19601:2017 | A verificar |
| 8 | Conformidad Ley 11/2018 reporting información no financiera para clientes obligados | A verificar |
| 9 | Claridad de los roles RGPD (encargado vs responsable según tipo de encargo) | A verificar |
| 10 | Clasificación alto riesgo IA Act (RR.HH. / scoring / sector público / educación) | A verificar |
| 11 | Conformidad Ley 1/2019 (secreto empresarial) de las medidas de protección | A verificar |
| 12 | Conformidad ENS RD 311/2022 para encargos sector público | A verificar |
| 13 | Coordinación AESIA + AEPD para sistemas IA con tratamiento de datos personales | A verificar |
| 14 | Validación de las estipulaciones MSA (limitación de responsabilidad, seguro) | A verificar |
| 15 | Protección transferencias transfronterizas (en particular ES-US para proveedores LLM US) | A verificar |

---

## 13. Anexos

### Anexo A — Glosario

* **ICAC** — Instituto de Contabilidad y Auditoría de Cuentas
* **ROAC** — Registro Oficial de Auditores de Cuentas
* **EIP** — Entidad de Interés Público
* **CGE** — Consejo General de Colegios de Economistas
* **CGAE** — Consejo General de la Abogacía Española
* **AEPD** — Agencia Española de Protección de Datos
* **AESIA** — Agencia Española de Supervisión de la Inteligencia
  Artificial
* **SEPBLAC** — Servicio Ejecutivo de la Comisión de Prevención
  del Blanqueo de Capitales
* **CNMV** — Comisión Nacional del Mercado de Valores
* **DGSFP** — Dirección General de Seguros y Fondos de Pensiones
* **DPD** — Delegado de Protección de Datos
* **ENS** — Esquema Nacional de Seguridad
* **PBC/FT** — Prevención del Blanqueo de Capitales / Financiación
  del Terrorismo
* **PEP** — Persona Expuesta Políticamente
* **RTR** — Registro de Titularidades Reales
* **EIPD** — Evaluación de Impacto en la Protección de Datos
* **TIA** — Transfer Impact Assessment
* **FRIA** — Fundamental Rights Impact Assessment

### Anexo B — Coordenadas

* **DPD Cyrenza** — comunicado en el Acuerdo de Encargo
* **Equipo de seguridad Cyrenza** — comunicado en el contrato marco
* **Procedimiento de emergencia (incidente de seguridad)** —
  hotline 24/7 comunicada en el Acuerdo de Encargo

---

## English Summary

This document is the Spanish Consulting compliance narrative for
Cyrenza, the AI platform serving Spanish consulting service
providers — strategy and management consultancies (MBB-style and
specialised boutiques); audit firms registered with the ROAC and
supervised by the ICAC; law firms with consulting practice
registered with the bar associations; tax and labour advisory
firms; member firms of the Colegios de Economistas; IT and digital
consultancies; public-sector consultancies.

**Frameworks addressed:**

1. **Reserved-practice perimeters (UPL equivalents)** — Law 34/2006
   on access to the legal professions of Abogado and Procurador;
   Law 22/2015 on Audit of Accounts (statutory audit reserved for
   ROAC-registered auditors and supervised by ICAC); RD 871/1977
   Statute of the Economist; Article 403 CP criminal sanction for
   intrusismo profesional (up to 2 years + fine)
2. **Confidentiality** — art. 199 CP criminal-law confidentiality
   for lawyers, auditors and chartered economists (LLM providers
   contractually bound); Law 1/2019 on trade secrets (transposing
   Directive 2016/943); Estatuto General de la Abogacía + ICAC
   norms + Código Deontológico Economistas
3. **AML / CFT** — Law 10/2010; auditors, external bookkeepers, tax
   and consulting advisors directly subject; lawyers subject for
   specific operations (real estate, fund management, accounts,
   companies, fiducie, business sales); SEPBLAC reporting; 10-year
   retention
4. **Anti-corruption** — Ley Orgánica 5/2010 + 1/2015 introducing
   art. 31 bis CP (corporate criminal liability); compliance
   programme as mitigating / exempting circumstance; UNE 19601:2017
   technical reference; arts. 419-427 CP (public-sector bribery) +
   286 bis CP (commercial bribery); Ley 11/2018 non-financial
   reporting for large companies includes anti-corruption;
   particularly acute for consultancies with public-sector
   mandates and international engagements
5. **Data protection** — RGPD + LOPDGDD; AESIA + AEPD coordination
   for AI systems processing personal data; consultancies typically
   act as processor; controller status when running their own
   targeting / lead databases
6. **AI Act compliance** — high-risk classification possible for
   HR-screening consulting (Annex III §4), credit-scoring on behalf
   of banks (Annex III §5(b)), welfare-assessment consulting for
   public sector (Annex III §5(a)), education-admission consulting
   (Annex III §3); FRIA + human oversight + serious-incident
   documentation required for deployers; AESIA Spanish supervisory
   authority for AI Act
7. **Public-sector requirements** — Esquema Nacional de Seguridad
   (ENS) RD 311/2022 categories MEDIUM / HIGH for sensitive
   public-sector mandates
8. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO 27018:2019;
   ENS Conformity Declaration HIGH category target 2027 (critical
   for Spanish public-sector consulting); UNE 19601:2017 mapping
   available; ISO 42001:2023 AI management system target 2027

**Spain-specific notes:**

* Law 34/2006 + Law 22/2015 reserve legal-services and statutory
  audit respectively; tax and economic consultancy is broadly
  available across multiple regulated professions (auditors,
  economists, lawyers, mercantile graduates) and is not strictly
  reserved
* Art. 199 CP criminal confidentiality drives a stricter contractual
  posture than RGPD alone — LLM providers bound by enhanced
  confidentiality clauses
* Art. 31 bis CP corporate criminal liability is the Spanish
  anti-corruption instrument; compliance programme conforming to
  UNE 19601:2017 brings probative effect; consulting on third-party
  screening and compliance programmes must be auditable + 31 bis 5
  CP-compliant
* AESIA + AEPD coordination is the distinctive Spanish governance
  layer for AI systems processing personal data
* Madrid (`eu-south-2`) preferred when available; otherwise Paris
  (`eu-west-3`); ENS pathway required for sensitive public-sector
  consulting

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Matter-level isolation + Information Barriers (Chinese walls)
  for conflict management — critical for audit / advisory split
  inside ROAC-registered firms
* Default hosting in `eu-south-2` / `eu-west-3`; EU-only by default
* Foundation model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to
  source

**Contractual representations:**

* DPA under Art. 28 RGPD + criminal-confidentiality clause
  (art. 199 CP) for LLM providers
* Hosting commitment in chosen region; no transfer outside EU
  without explicit opt-in
* No reuse of tenant data for training (foundation models OR
  Cyrenza)
* Annual client right-to-audit + ad-hoc audit rights + audit access
  for ICAC and professional colegios on request
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees for pure consulting; no
  cap for disciplinary fault on statutory audit mandates;
  uncapped for breach of professional confidentiality + personal
  data breaches

**Status:** DRAFT — outside Spanish regulated-professions counsel
review pending. Verification checklist (15 items) provided in
section 12.

**Date:** May 2026
