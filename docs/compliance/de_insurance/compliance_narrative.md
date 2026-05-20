# Cyrenza — Konformität für deutsche Versicherungsunternehmen

**Status:** ENTWURF (vor Verteilung an Kunden durch deutschen
Versicherungsanwalt mit Schwerpunkt VVG / VAG / Solvency II + Datenschutz
zu prüfen)
**Stand:** Mai 2026
**Geltungsbereich:** Cyrenza-Plattform-Konformität für deutsche
Versicherungsunternehmen unter BaFin-Aufsicht — Sachversicherer
(Komposit + spezialisiert), Lebensversicherer, Krankenversicherer,
Rückversicherer, Versicherungsmakler + Versicherungsvermittler
**Zielgruppe:** CISO / Datenschutzbeauftragter (DSB) / Vorstand /
Compliance-Officer der Mandantenfirma; Inhouse-Jurist, der KI-Lösungen
evaluiert; externer Wirtschaftsprüfer; BaFin-Auditor

---

## 1. Zusammenfassung

Dieses Dokument beschreibt die Konformitätsposition von Cyrenza
hinsichtlich der regulatorischen und beruflichen Anforderungen, die
für deutsche Versicherungsunternehmen bei Nutzung einer KI-Plattform
zur Erstellung von Versicherungsdienstleistungen gelten.

Cyrenza bietet eine SaaS-Plattform für generative KI mit branchen-
spezifischer Spezialisierung (Recht, Finanzen, Versicherungen,
Gewerbeimmobilien, Wohnimmobilien, Beratung, Marketing,
Geschäftsbetrieb) mit über 187 Spezialagenten.

**Regulatorische und berufliche Bezugsrahmen:**

1. **Versicherungsvertragsgesetz (VVG, in Kraft seit 1. Januar 2008)** —
   das deutsche Versicherungsvertragsrecht (umfassende Reform 2008
   ersetzte das vorherige VVG von 1908)
2. **Versicherungsaufsichtsgesetz (VAG)** — Solvency II Implementierung
3. **Bürgerliches Gesetzbuch (BGB) §§ 305-310** — AGB-Kontrolle, hoch
   relevant für Versicherungsbedingungen
4. **Solvency II Verordnung (Delegierte Verordnung (EU) 2015/35)** —
   direkt anwendbar
5. **Insurance Distribution Directive (IDD — Richtlinie (EU) 2016/97)**
   — Vertriebsregeln, deutsche Umsetzung über VAG + Vermittlungsgesetz
6. **Geldwäschegesetz (GwG)** — Geldwäschebekämpfung für Versicherer
7. **DSGVO + BDSG** — siehe DE Legal Compliance Pack
8. **Verordnung (EU) 2024/1689 (KI-Verordnung)** — siehe DE Legal +
   Annexe III §5(c) Hochrisiko für Lebens- + Krankenversicherungs-
   Risikobewertung + Preisbildung
9. **DORA (Verordnung (EU) 2022/2554)** — anwendbar seit 17. Januar 2025
10. **Versicherungsaufsicht über die Bundesländer** — landesspezifische
    Versicherungsaufsicht für lokale Genossenschaften, kleine
    Versicherungsvereine
11. **GDV (Gesamtverband der Deutschen Versicherungswirtschaft)** —
    Branchenverband mit Standardbedingungen + Best-Practices

---

## 2. Aufsichtsrechtlicher Rahmen (BaFin + VAG + Solvency II)

### 2.1 BaFin-Versicherungsaufsicht

Die **BaFin (Bundesanstalt für Finanzdienstleistungsaufsicht)** ist
die zentrale Versicherungsaufsichtsbehörde für:

* Erstversicherer (Lebens-, Kranken-, Sach-, Unfall-)
* Rückversicherer
* Pensionsfonds + Pensionskassen + bAV-Träger
* Versicherungsvereine auf Gegenseitigkeit (VVaG)
* Versicherungs-Holdinggesellschaften
* Versicherungsvermittler (gemeinsam mit IHK / Handwerkskammern)

Landesversicherungsaufsichten für kleinere Versicherungsvereine
+ Sterbekassen.

### 2.2 Solvency II-Implementation in Deutschland

Solvency II ist seit 1. Januar 2016 in Deutschland in Kraft (umgesetzt
durch VAG-Reform):

**3-Säulen-Architektur:**

* **Säule 1 — Quantitative Anforderungen** — Solvency Capital
  Requirement (SCR) + Minimum Capital Requirement (MCR); Best-Estimate-
  Liabilities (BEL) + Risk Margin (RM); Eigenmittel-Tiering
* **Säule 2 — Governance + ORSA** — Own Risk and Solvency Assessment
  (eigene Risiko- und Solvabilitätsbeurteilung); Schlüsselfunktionen
  (Risikomanagement, Compliance, interne Revision, versicherungs-
  mathematische Funktion)
* **Säule 3 — Berichterstattung** — SFCR (Solvency and Financial
  Condition Report); RSR (Regular Supervisory Report); QRTs
  (Quantitative Reporting Templates)

**Internes Modell vs. Standardformel:**
Versicherer können mit BaFin-Genehmigung interne Modelle für die
Berechnung des SCR verwenden statt der Standardformel (kostenintensiv,
aber risikosensitiver).

**Aktuelle Reform — Solvency-II-Reform 2024-2026:**
Die EU-Reform der Solvency II (anwendbar 2026/2027) führt zu:
* Reduktion der Risk Margin
* Anpassungen am Volatility Adjustment + Matching Adjustment
* Proportionalitätsprinzip-Stärkung für kleine + mittlere Versicherer

### 2.3 Auswirkungen auf den Cyrenza-Einsatz

Cyrenza ist als KI-Plattform entworfen, die Versicherungsunternehmen
bei der Erstellung von professionellen Arbeiten unterstützt, ohne deren
aufsichtsrechtliche oder berufliche Verantwortung zu ersetzen.

**Wesentliche aufsichtsrechtliche Berücksichtigungen:**

1. **Ausgliederung im Sinne des § 32 VAG** — der Einsatz von Cyrenza
   kann als Ausgliederung kritischer / wichtiger Funktionen
   qualifizieren. BaFin Rundschreiben 3/2017 (VA) — "Ausgliederung an
   externe Dienstleister im Versicherungssektor" + EIOPA Guidelines
   on outsourcing to cloud service providers — direkt relevant.
   * Bewertung erforderlich: Ist die Cyrenza-Nutzung "Ausgliederung
     einer kritischen / wichtigen Funktion" (Voraussetzung für BaFin-
     Anzeige + Prüfungsrechte)?
   * Cyrenza unterstützt mit standardisiertem DPA + Vertragsklauseln
     entsprechend BaFin-Maßgabe + EIOPA Guidelines

2. **Ausgliederungsregister** — gemäß VAIT (Versicherungsaufsichtliche
   Anforderungen an die IT) müssen kritische Ausgliederungen in einem
   zentralen Register dokumentiert sein. Cyrenza unterstützt mit
   Registereintrag-Vorlage.

3. **VAIT-Anforderungen** — BaFin Rundschreiben 10/2018 (VA) —
   Versicherungsaufsichtliche Anforderungen an die IT — relevante
   IT-Governance-Anforderungen für Versicherer:
   * IT-Strategie + IT-Governance
   * IT-Sicherheit (Informationssicherheit)
   * Datenmanagement + Datenqualität
   * Anwendungsentwicklung
   * IT-Betrieb + Notfallmanagement
   * Auslagerungen (insbes. Cloud)

4. **DORA-Konformität (seit Januar 2025)** — DORA gilt für
   Versicherungsunternehmen über 500 EUR Mio. Prämien-Volumen +
   für Versicherungs-Vermittler über bestimmten Schwellen.
   Cyrenza-DPAs beinhalten DORA-konforme Vertragsklauseln (Art. 30
   DORA für IKT-Drittanbieter, Subunternehmer-Notifikation, Audit-
   Rechte, Exit-Recht).

5. **Vertraulichkeit + Versicherungsgeheimnis (§ 215 VAG +
   beratende Geheimhaltungspflichten)** — Versicherungsunternehmen
   unterliegen einem Versicherungsgeheimnis hinsichtlich
   Versicherungsnehmern + Versicherten + Risikoinformationen.
   Cyrenza-Mechanismen unterstützen die Einhaltung.

### 2.4 BaFin-Erwartungen an KI-Einsatz im Versicherungssektor

* **BaFin Merkblatt zu Maschinellem Lernen / KI in Finanzdienst-
  leistungen (Februar 2021, aktualisiert)** — relevante Grundsätze
  für KI-Anwendungen in der Versicherung
* **EIOPA Guidelines on AI Governance in the Insurance Sector** —
  in Bearbeitung; Konsultation läuft
* **GDV-Position zu KI** — Branchen-Selbstverpflichtung + Best-Practice-
  Guidance

Cyrenza unterstützt:
* **Modellrisikomanagement** — Provenance-Marker (PROV), Reviewer-
  Agenten, Confidence-Indikatoren, Audit-Logs
* **Erklärbarkeit** — alle Aussagen werden auf Quellen zurückgeführt;
  kritisch für versicherungsspezifische Anwendungen wie Underwriting +
  Schadenbewertung
* **Menschliche Aufsicht** — keine vollautomatisierten Entscheidungen
  über Versicherungsleistungen oder Annahmeentscheidungen ohne
  versicherungsmathematische / aktuarielle Validierung

---

## 3. VVG (Versicherungsvertragsgesetz 2008) — Reformierte Regelung

### 3.1 Wesentliche VVG-Reform 2008

Die VVG-Reform 2008 hat das deutsche Versicherungsvertragsrecht
fundamental modernisiert. Vor-2008-Rechtsprechung zu zentralen
Themen ist NICHT MEHR ANWENDBAR:

* **§ 19 VVG — vorvertragliche Anzeigepflicht** — Versicherer muss
  spezifische Fragen stellen; Versicherungsnehmer ist nur verpflichtet,
  zu offenbaren, was gefragt wurde (ersetzt frühere spontane
  Offenbarungspflicht)
* **§ 28 VVG — Obliegenheitsverletzung** — proportionale Rechtsfolgen
  (Quotelung); ersetzt frühere Alles-oder-Nichts-Verwirkung; teilweise
  Leistungspflicht je nach Verschuldensgrad
* **§ 81 VVG — Herbeiführung des Versicherungsfalls** — grobe
  Fahrlässigkeit ermöglicht proportionale Reduzierung (ersetzt
  frühere Alles-oder-Nichts-Verwirkung für grob fahrlässige
  Herbeiführung)
* **§ 14 VVG — Fälligkeit** — Anspruch wird fällig nach Abschluss der
  zur Feststellung der Leistungspflicht notwendigen Erhebungen
* **§ 8 VVG — Schriftform-Erfordernis** — Versicherungsvertrag in
  Textform (elektronisch zulässig); pre-vertragliche Information in
  Textform (deutsche Sprache für deutsche Verbraucher)

### 3.2 Auswirkungen auf Cyrenza

Bei Cyrenza-Einsatz für die Erstellung von versicherungsbezogenen
Arbeiten muss die VVG-Reform 2008 berücksichtigt werden:
* Reviewer-Agent `system-reviewer-insurance` (mit DE-spezifischen
  Checks) prüft Berücksichtigung der reformierten Regelungen
* Templates für Anschreiben + Bedingungs-Vorschläge berücksichtigen
  die deutsche Reform
* Pre-vertragliche Information automatisch in Deutsch generiert
  für deutsche Verbraucher

---

## 4. AGB-Kontrolle der Versicherungsbedingungen (BGB §§ 305-310)

Versicherungsbedingungen sind AGB im Sinne des § 305 BGB — daher
unterliegen sie umfassender BGB-Kontrolle:

* **§ 307 BGB — Inhaltskontrolle** — Bedingungen, die den
  Versicherungsnehmer unangemessen benachteiligen, sind unwirksam
* **§ 305c BGB — überraschende Klauseln** — werden nicht Vertragsbestandteil
* **§ 308 + 309 BGB — Klauselverbote** — spezifische Verbote für
  bestimmte Klauseln im Verbrauchergeschäft

**BGH-Rechtsprechung — extensive Klauselkontrolle:**
Der Bundesgerichtshof (insbesondere IV. Senat — Versicherungssachen)
hat zahlreiche versicherungsspezifische Klauseln für unwirksam
erklärt:
* Gesundheitliche Risikoausschlüsse (BGH IV ZR 252/19)
* Berufsunfähigkeits-Klauseln
* Krankenversicherungs-Bedingungen
* Lebensversicherungs-Überschussbeteiligung
* Hausrat-Selbstbeteiligung

Cyrenza-Reviewer prüft VVG-Compliance UND § 307 BGB-Inhaltskontrolle
für Bedingungs-Vorschläge.

---

## 5. Schadenbearbeitung + Treu und Glauben (§ 242 BGB)

Deutschland hat KEIN US-Style-Bad-Faith-Punitive-Damages-Framework.
Stattdessen gilt:

* **§ 14 VVG — Fälligkeit** + **§§ 286-288 BGB — Schadenersatz für
  verzögerte Auszahlung** (Verzugszinsen)
* **§ 242 BGB — Treu und Glauben** als übergeordnete
  Schadenbearbeitungspflicht
* **Versicherungsombudsmann e.V.** — alternative Streitbeilegung
  für Verbraucher (bindende Entscheidung bis 10.000 €; höhere
  Beträge nicht-bindend)
* **OLG-Rechtsprechung** zu Schadenbearbeitungs-Standards

Cyrenza unterstützt korrekte Schadenbearbeitungs-Workflows durch:
* Reviewer-Agent prüft Einhaltung von § 14 VVG-Fristen
* Templates für Ablehnungsschreiben berücksichtigen Treu und Glauben
* Audit-Logs dokumentieren Schadenbearbeitungs-Verlauf

---

## 6. Geldwäschebekämpfung (GwG für Versicherer)

### 6.1 Geltungsbereich

Versicherer sind Verpflichtete im Sinne des **§ 2 Abs. 1 Nr. 6 GwG**
für:
* Lebensversicherungs-Verträge mit Sparelement
* Pensionsfonds + Pensionskassen
* Bestimmte Krankenversicherungs-Verträge

Sachversicherung-only-Versicherer sind in der Regel NICHT GwG-
verpflichtet.

### 6.2 Sorgfaltspflichten

* Identifizierung der Vertragspartner (KYC)
* Risikobasierter Ansatz
* Verstärkte Sorgfaltspflichten für Hochrisiko-Geschäfte
* Verdachtsmeldungspflicht an die FIU Deutschland

### 6.3 Cyrenza-Beitrag

Cyrenza unterstützt Versicherer-LCB-FT-Compliance über strukturierte
KYC-Workflows + Risikobewertung + Sanktions-Filterung. Verdachts-
meldung bleibt Entscheidung des Versicherungs-Geldwäsche-
beauftragten.

### 6.4 Aufbewahrung

Gemäß § 8 GwG: 5 Jahre Aufbewahrung der KYC-Dokumente.

---

## 7. KI-Verordnung — Versicherungssektor-Spezifika

### 7.1 Anwendung auf Versicherungsunternehmen

EU KI-Verordnung 2024/1689 — abhängig vom Anwendungsbereich gilt:

* **Hochrisiko-Anwendung (Anhang III Nr. 5(c))** — KI-Systeme zur
  Risikobeurteilung + Preisbildung in Lebens- und Krankenversicherungen:
  **HOCHRISIKO**
* Sachversicherungs-Anwendungen (P&C-Tarifierung) sind in der Regel
  NICHT als Hochrisiko klassifiziert (außer wenn sie sich auf die
  Krankenversicherungs-Tarifierung erstrecken)

Für Cyrenza-Einsatz im Versicherungssektor:
* **Cyrenza ist GPAI-Integrator (Art. 25)** — keine eigene
  Hochrisiko-Klassifizierung
* **Anwender (Deployer) der Cyrenza-Plattform** für Lebens- /
  Krankenversicherungs-Tarifierung kann Hochrisiko-Klassifizierung
  treffen — dann gelten zusätzliche Pflichten:
  * Folgenabschätzung der Grundrechte (FRIA, Art. 27)
  * Menschliche Aufsicht (Art. 14)
  * Dokumentation schwerwiegender Vorfälle (Art. 73)
  * Aktuarielle / versicherungsmathematische Validierung der Modelle

### 7.2 BaFin als nationale KI-Verordnungs-Aufsichtsbehörde
für Versicherungsunternehmen

* BaFin koordiniert mit BMI (zentrale KI-Aufsicht), BMF
  (Versicherungsdienstleistungs-spezifisch), BfDI (Datenschutz-
  spezifisch)
* Spezifische BaFin-Erwartungen werden über Merkblätter und
  Konsultationen entwickelt (analog zu MaRisk + VAIT)

---

## 8. Datenresidenz + Hosting

### 8.1 Verfügbare Regionen für deutsche Versicherer

* **Frankfurt** — `eu-central-1` (Standard für deutsche Mandanten)
* **Paris** — `eu-west-3` (Option)
* **Dublin** — `eu-west-1` (Option)

### 8.2 Datenübertragung außerhalb der EU

Per Standard keine Datenübertragung außerhalb der EU. Tenant-Opt-In
möglich für KI-Inferenz an internationalen Modellanbietern. Volle
Schrems-II-Compliance.

### 8.3 Versicherungsspezifische Datenkategorien

Versicherungsunternehmen verarbeiten besondere Kategorien personenbezogener
Daten (Art. 9 DSGVO):
* Gesundheitsdaten (Lebens-, Kranken-, Berufsunfähigkeits-)
* Genetische / biometrische Daten (selten in deutschen Versicherern)
* Strafrechtliche Verurteilungen (Risikobeurteilung)

Cyrenza-Mandanten müssen entsprechende Rechtsgrundlagen (Art. 9 DSGVO,
ggf. Berufsverschwiegenheit nach § 78 BDSG) sicherstellen.

---

## 9. Zertifizierungen + Audits

* **SOC 2 Type II** — jährliches Audit; Bericht unter NDA verfügbar
* **ISO 27001:2022** — gültig
* **ISO 27018:2019** — gültig
* **BSI C5:2020** (Cloud Computing Compliance Criteria Catalogue) —
  in Beurteilung; Ziel Q3 2026 (kritisch für deutschen Versicherungs-
  sektor + Bundesverwaltung)
* **TISAX (Trusted Information Security Assessment Exchange)** —
  Stufe 3 angestrebt 2027 (relevant für Versicherer im
  Automobilbereich + Industriebereich)
* **DORA-Konformität** (Verordnung (EU) 2022/2554, ab Januar 2025)
* **EIOPA Guidelines on outsourcing** — Konformität dokumentiert

---

## 10. Vertragliche Bestimmungen

Im Master Service Agreement (MSA) für deutsche Versicherer:

1. **Ausgliederungsvertrag im Sinne des § 32 VAG** — wenn die
   Cyrenza-Nutzung eine Ausgliederung kritischer / wichtiger
   Funktionen darstellt:
   * BaFin-Anzeigepflicht-Unterstützung
   * Prüfungsrechte der BaFin gemäß § 32 VAG
   * Subunternehmer-Notifikation
   * Eskalations- + Notfallprozeduren
2. **Audit-Rechte** — jährlich durch Mandant + ad-hoc bei
   begründetem Anlass
3. **Daten-Lokalisierung** — Standard Frankfurt; vertraglich
   verbindlich
4. **DORA-konforme Vertragsbestandteile** (für DORA-pflichtige
   Versicherer)
5. **Beendigungsrechte** + **Daten-Portabilität** + **Übergabe**
6. **Versicherung** — Berufshaftpflicht + Cyber + Daten-Lecks mit
   marktangemessenen Höchstgrenzen

---

## 11. Verifizierungsliste für externen Versicherungsanwalt

| # | Prüfpunkt | Status |
|---|---|---|
| 1 | Genauigkeit der VVG / VAG-Verweise | Zu prüfen |
| 2 | Konsistenz mit der VVG-2008-Reform-Rechtsprechung | Zu prüfen |
| 3 | Konsistenz mit BaFin-VAIT + EIOPA Guidelines on outsourcing | Zu prüfen |
| 4 | Angemessenheit der Ausgliederungsvertrag-Bestimmungen (§ 32 VAG) | Zu prüfen |
| 5 | DORA-Vertragskonformität (ab Januar 2025; abhängig von Versicherer-Größe) | Zu prüfen |
| 6 | Genauigkeit der GwG-Schwellen für Versicherer | Zu prüfen |
| 7 | Angemessenheit der KI-Verordnungs-Konformität (Hochrisiko-Klassifizierung Anhang III §5(c)) | Zu prüfen |
| 8 | Konsistenz mit BaFin-KI-Merkblatt + zukünftigen EIOPA Guidelines | Zu prüfen |
| 9 | Angemessenheit der Vertraulichkeitsbestimmungen (Versicherungsgeheimnis) | Zu prüfen |
| 10 | AGB-Inhaltskontrolle (§ 307 BGB) für Bedingungs-Vorschläge | Zu prüfen |
| 11 | Konformität der Zertifizierungen (BSI C5 + TISAX-Ziele) | Zu prüfen |
| 12 | Validierung der MSA-Vertragsbestimmungen | Zu prüfen |
| 13 | Angemessenheit der Reversibilitätsverfahren (30 Tage Löschung) | Zu prüfen |
| 14 | Cross-Border-Datenübertragungsschutz für US-Modellanbieter | Zu prüfen |
| 15 | Adäquanz der Behandlung von Gesundheitsdaten (Art. 9 DSGVO + § 78 BDSG) | Zu prüfen |

---

## 12. Anhänge

### Anhang A — Glossar

* **BaFin** — Bundesanstalt für Finanzdienstleistungsaufsicht
* **VVG** — Versicherungsvertragsgesetz (2008)
* **VAG** — Versicherungsaufsichtsgesetz
* **VAIT** — Versicherungsaufsichtliche Anforderungen an die IT
* **EIOPA** — European Insurance and Occupational Pensions Authority
* **DORA** — Digital Operational Resilience Act (Verordnung (EU)
  2022/2554)
* **GDV** — Gesamtverband der Deutschen Versicherungswirtschaft
* **GwG** — Geldwäschegesetz
* **FIU Deutschland** — Financial Intelligence Unit
* **VVaG** — Versicherungsverein auf Gegenseitigkeit
* **bAV** — betriebliche Altersversorgung
* **DSB** — Datenschutzbeauftragter
* **DPA** — Data Processing Agreement / Auftragsverarbeitungsvertrag
* **TIA** — Transfer Impact Assessment
* **BSI C5** — Bundesamt für Sicherheit in der Informationstechnik
  Cloud Computing Compliance Criteria Catalogue
* **TISAX** — Trusted Information Security Assessment Exchange
* **OLG / BGH / BVerfG** — Oberlandesgericht / Bundesgerichtshof /
  Bundesverfassungsgericht

### Anhang B — Kontakte

* **Cyrenza-DSB** — im DPA mitgeteilt
* **Cyrenza-Sicherheitsteam** — im Rahmenvertrag mitgeteilt
* **Notfallverfahren (Sicherheitsvorfall)** — 24/7-Hotline im DPA
  mitgeteilt

---

## English Summary

This document is the German Insurance compliance narrative for Cyrenza,
the AI platform serving German insurance firms supervised by BaFin —
P&C insurers, life + health insurers, reinsurers, insurance brokers
+ intermediaries.

**Frameworks addressed:**

1. **Insurance contract law** — VVG (Versicherungsvertragsgesetz, 2008
   reform); BGB §§ 305-310 AGB control of insurance terms; major BGH
   case law on insurance term unreasonableness (esp. § 307 BGB)
2. **Insurance supervision** — VAG (Versicherungsaufsichtsgesetz —
   Solvency II implementation); 3-pillar Solvency II framework; 2026/
   2027 Solvency II Reform anticipated
3. **Outsourcing** — § 32 VAG; BaFin Rundschreiben 3/2017 (VA); EIOPA
   Guidelines on outsourcing to cloud service providers; VAIT
   (Versicherungsaufsichtliche Anforderungen an die IT)
4. **DORA** — applicable from January 2025 to insurance firms over
   €500M premiums + intermediaries above thresholds
5. **AML** — GwG for life insurers + pension funds + certain health
   insurers (NOT for P&C-only); 5-year retention
6. **AI Act compliance** — life-/health-insurance pricing (Annex III
   §5(c)) classified HIGH RISK; FRIA + human oversight + actuarial
   validation required for deployers
7. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO 27018:2019;
   BSI C5:2020 target Q3 2026; TISAX Level 3 target 2027

**Germany-specific notes:**

* VVG 2008 reform fundamentally restructured German insurance contract
  law; pre-2008 case law is no longer applicable for many central
  topics — Cyrenza reviewer enforces reformed regime
* BGB §§ 305-310 AGB control extensively applied to insurance terms;
  BGH IV. Senat (insurance) jurisprudence is voluminous
* Versicherungsombudsmann e.V. provides ADR (binding decisions up to
  €10,000 for consumers)
* No US-style bad-faith damages framework; § 14 VVG due-date + §§
  286-288 BGB Verzugszinsen for delayed claims payment
* BaFin classifies Cyrenza usage as outsourcing under § 32 VAG;
  contractual provisions support BaFin notification + audit rights +
  subprocessor notification + exit strategy
* DORA contractual provisions (Art. 30) embedded in DPA from January
  2025 (for DORA-applicable insurers)
* Special category data (health, biometric) handled per Art. 9 GDPR +
  § 78 BDSG; client must ensure legal basis

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate per-tenant
  isolation + per-tenant encryption
* Matter-level isolation + ethical walls for sensitive case management
* Default hosting in `eu-central-1` (Frankfurt); EU-only by default
* Foundation model providers contractually prohibited from using tenant
  data for training
* PROV markers tie every factual statement in artifacts back to source

**Contractual representations:**

* Outsourcing agreement compliant with § 32 VAG + BaFin Rundschreiben
  3/2017 (VA) + EIOPA Guidelines
* Hosting commitment in chosen region; no transfer outside EU without
  explicit opt-in
* No reuse of tenant data for training (foundation models OR Cyrenza)
* DORA-compliant contract clauses for ICT-third-party-provider
  obligations (DORA-applicable insurers)
* Annual client right-to-audit + ad-hoc audit rights for BaFin
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for breach of
  insurance secrecy + personal data breaches

**Status:** DRAFT — outside German insurance-law counsel review pending.
Verification checklist (15 items) provided in section 11.

**Date:** May 2026
