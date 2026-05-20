# Cyrenza — Konformität für deutsche Finanzdienstleister (Investment Banking, Asset Management, PE/VC)

**Status:** ENTWURF (vor Verteilung an Kunden durch deutschen Wirtschaftsanwalt
mit Schwerpunkt Bankaufsichtsrecht + Datenschutz zu prüfen)
**Stand:** Mai 2026
**Geltungsbereich:** Cyrenza-Plattform-Konformität für deutsche
Finanzdienstleister, die der BaFin (Bundesanstalt für Finanzdienstleistungs-
aufsicht) unterstehen — Investmentbanken (Wertpapierdienstleistungs-
unternehmen nach WpHG); Asset Manager (Kapitalverwaltungsgesellschaften
nach KAGB); Private-Equity-Häuser; Venture-Capital-Fonds; M&A-Berater;
Corporate-Finance-Boutiquen
**Zielgruppe:** CISO / Datenschutzbeauftragter (DSB) / Geschäftsführer /
Compliance-Officer der Mandantenfirma; Inhouse-Jurist, der KI-
Lösungen evaluiert; externer Wirtschaftsprüfer; BaFin-Auditor

---

## 1. Zusammenfassung

Dieses Dokument beschreibt die Konformitätsposition von Cyrenza
hinsichtlich der regulatorischen und beruflichen Anforderungen, die
für deutsche Finanzdienstleister bei Nutzung einer KI-Plattform zur
Erstellung von Finanzdienstleistungen für deren Mandanten gelten.

Cyrenza bietet eine SaaS-Plattform für generative KI mit branchen-
spezifischer Spezialisierung (Recht, Finanzen, Versicherungen,
Gewerbeimmobilien, Wohnimmobilien, Beratung, Marketing,
Geschäftsbetrieb) mit über 187 Spezialagenten.

**Regulatorische und berufliche Bezugsrahmen:**

1. **Wertpapierhandelsgesetz (WpHG)** — Marktverhaltenskodex +
   MAR-Implementierung
2. **Wertpapierprospektgesetz (WpPG)** + EU Prospektverordnung
   (2017/1129)
3. **Kreditwesengesetz (KWG)** — Bankenaufsicht (für Kreditinstitute,
   nicht für Wertpapierfirmen, die unter WpIG fallen)
4. **Wertpapierinstitutsgesetz (WpIG, in Kraft seit 2021)** — neue
   Aufsichtsregelung für Wertpapierfirmen (Umsetzung von IFR/IFD)
5. **Kapitalanlagegesetzbuch (KAGB)** — Investmentfondsgesetz
6. **Wertpapiererwerbs- und Übernahmegesetz (WpÜG)** — Übernahmegesetz
7. **Aktiengesetz (AktG)** — für AG-Emittenten + Konzernrecht
8. **Geldwäschegesetz (GwG)** — Geldwäschebekämpfung; BaFin als
   Aufsichtsbehörde für Finanzinstitute (FIU für Verdachtsmeldungen)
9. **Marktmissbrauchsverordnung (MAR — Verordnung (EU) Nr. 596/2014)**
   — direkt anwendbar; WpHG nationale Überlagerung
10. **MiFID II (Richtlinie 2014/65/EU)** + MiFIR (Verordnung (EU)
    Nr. 600/2014) — Markt-für-Finanzinstrumente-Richtlinie; deutsche
    Umsetzung über WpHG
11. **DSGVO + BDSG** — Datenschutz (siehe DE Legal Compliance Pack)
12. **Verordnung (EU) 2024/1689 (KI-Verordnung)** — siehe DE Legal
    Compliance Pack

---

## 2. Aufsichtsrechtlicher Rahmen (BaFin + WpHG + KWG/WpIG)

### 2.1 BaFin-Aufsicht über Finanzdienstleister

Die **BaFin (Bundesanstalt für Finanzdienstleistungsaufsicht)** ist
die zentrale deutsche Finanzaufsichtsbehörde mit Zuständigkeit für:

* Bankenaufsicht (KWG)
* Wertpapieraufsicht (WpHG + WpIG + WpÜG + WpPG)
* Versicherungsaufsicht (VAG)
* Asset-Management-Aufsicht (KAGB)
* Geldwäscheaufsicht (GwG)

Die Bundesbank wirkt mit der BaFin in der laufenden Bankenaufsicht
zusammen (Bundesbankgesetz § 7 + KWG § 7).

### 2.2 Auswirkungen auf den Cyrenza-Einsatz

Cyrenza ist als KI-Plattform entworfen, die Finanzdienstleister bei
der Erstellung von professionellen Arbeiten unterstützt, ohne deren
aufsichtsrechtliche oder berufliche Verantwortung zu ersetzen. Die mit
Cyrenza erstellten Arbeitsprodukte sind Werke des Finanzinstituts,
das dafür die volle aufsichtsrechtliche Verantwortung trägt.

**Wesentliche aufsichtsrechtliche Berücksichtigungen:**

1. **Auslagerung im Sinne des § 25b KWG (für Banken) bzw. § 31
   WpIG (für Wertpapierfirmen)** — der Einsatz von Cyrenza kann als
   Auslagerung wesentlicher Tätigkeiten qualifizieren, abhängig vom
   Anwendungsbereich. BaFin Rundschreiben 11/2021 (BA) — MaRisk
   AT 9 Auslagerung — relevante Überlagerung.
   * Bewertung erforderlich: Ist die Cyrenza-Nutzung "Auslagerung
     wesentlicher Tätigkeiten" (Voraussetzung für BaFin-Anzeige +
     Prüfungsrechte)?
   * Cyrenza unterstützt mit standardisiertem Auslagerungsvertrag
     (DPA) + Rechten + Pflichten, die der BaFin-Maßgabe entsprechen.

2. **Auslagerungsregister** — gemäß BAIT (Bankaufsichtliche
   Anforderungen an die IT) + VAIT/KAIT/MaRisk-Anforderungen müssen
   wesentliche Auslagerungen in einem zentralen Register dokumentiert
   sein. Cyrenza unterstützt mit Registereintrag-Vorlage.

3. **Geltungsbereich der EBA-Auslagerungsleitlinien (EBA/GL/2019/02)
   + ESMA-Leitlinien** — für IT-Dienste (insbes. Cloud) gelten
   verschärfte Anforderungen: Risikobewertung, BaFin-Anzeige bei
   wesentlicher Auslagerung, Audit-Rechte, Exit-Strategie.

4. **Nichtgeltungsbereich von DORA-Vertragsanforderungen** — DORA
   (Digital Operational Resilience Act, Verordnung (EU) 2022/2554)
   gilt für Finanzinstitute ab 17. Januar 2025. Cyrenza-DPAs
   beinhalten DORA-konforme Vertragsbestandteile (Art. 30 DORA für
   IKT-Drittanbieter, Subunternehmer-Notifikation, Audit-Rechte,
   Exit-Recht).

5. **Vertraulichkeit + Berufsgeheimnis im Sinne des § 9 KWG +
   § 95 WpHG** — Finanzinstitute unterliegen einer Geheimhaltungs-
   pflicht hinsichtlich Kundeninformationen. Cyrenza-Datenschutz-
   und Sicherheitsmechanismen (Multi-Tenant-Isolation, Verschlüsselung,
   keine Daten-Wiederverwendung für Modelltraining) unterstützen die
   Einhaltung.

### 2.3 BaFin-Erwartungen an KI-Einsatz im Finanzsektor

Die BaFin hat Erwartungen an den KI-Einsatz im Finanzsektor formuliert:

* **BaFin Merkblatt zu Maschinellem Lernen / KI in Finanzdienstleistungen
  (Februar 2021, jährlich aktualisiert)** — Grundsätze:
  * Robustheit + Erklärbarkeit
  * Modellrisikomanagement
  * Datenqualität + Diversität
  * Menschliche Aufsicht + Verantwortung
  * Regelmäßige Modellvalidierung
* **Konsultationspapier 2024/2025** — KI-spezifische Anforderungen
  insbesondere für Hochrisiko-Anwendungen
* **EIOPA + ESMA + EBA gemeinsame Leitlinien** zu KI im
  Finanzsektor (in Bearbeitung)

Cyrenza unterstützt:
* **Modellrisikomanagement** — Provenance-Marker (PROV), Reviewer-
  Agenten, Confidence-Indikatoren, Audit-Logs
* **Erklärbarkeit** — alle Aussagen werden auf Quellen zurückgeführt
* **Menschliche Aufsicht** — keine vollautomatisierten Entscheidungen
  mit aufsichtsrechtlicher Wirkung; alle Outputs erfordern
  menschliche Überprüfung

---

## 3. Marktmissbrauchsverordnung (MAR) + WpHG

### 3.1 MAR-Compliance bei KI-Nutzung

MAR (Verordnung (EU) Nr. 596/2014) regelt:
* Insiderhandel (Art. 14 + 8)
* Ad-hoc-Mitteilung (Art. 17)
* Marktmanipulation (Art. 12 + 15)
* Eigengeschäfte von Führungskräften (Art. 19)

**Auswirkungen auf Cyrenza-Einsatz:**

1. **Insider-Information-Schutz** — bei Cyrenza-Einsatz für
   Mandantenarbeiten zu Fusionen, Übernahmen, IPOs etc. gelten die
   MAR-Insider-Regeln. Cyrenza-Mehrmandantenisolierung +
   Matter-Level-Zugang + Information-Barriers (Chinese Walls)
   unterstützen die Einhaltung.

2. **Insider-Liste (Art. 18 MAR)** — Finanzinstitute müssen
   Insider-Listen führen. Cyrenza-Audit-Logs unterstützen die
   Dokumentation des Zugangs zu Insider-Information.

3. **Ad-hoc-Mitteilungspflicht (Art. 17 MAR + § 33 WpHG)** — bei
   Cyrenza-Einsatz zur Vorbereitung von Ad-hoc-Mitteilungen muss
   die Vertraulichkeit bis zur Veröffentlichung gewahrt werden.

4. **Eigengeschäftsperioden + Closed Periods (§ 20 WpHG)** —
   30-Tage-Closed-Period vor Berichtsveröffentlichung. Cyrenza-Einsatz
   zur Vorbereitung von Berichten muss diese Periode berücksichtigen.

### 3.2 Mandanten-Trennung (Chinese Walls)

Cyrenza bietet native Mechanismen zur Implementierung von
Informationsbarrieren (Chinese Walls):

* **Multi-Tenant-Isolation** auf Plattformebene (PostgreSQL Row-Level
  Security + Weaviate-Tenant-Isolierung + tenant-spezifische
  Verschlüsselung)
* **Matter-Level-Zugang** innerhalb desselben Tenants — kritisch für
  die Trennung von Beratungsteams (z.B. Buy-Side vs. Sell-Side eines
  M&A-Deals; Underwriter vs. Researcher eines IPO)
* **Audit-Log-unveränderbarer Zugang** — alle matter-übergreifenden
  Zugriffe werden in unveränderbarem Audit-Log dokumentiert
* **Validierung durch Compliance-Officer** für Wallaufhebung

---

## 4. Geldwäschebekämpfung (GwG + GwG-MaRisk)

### 4.1 Geltungsbereich für Finanzinstitute

Deutsche Finanzdienstleister sind als Verpflichtete im Sinne des
**§ 2 Abs. 1 GwG** umfangreich geldwäscheüberwacht:

* Identifizierung der Vertragspartner (KYC) — § 10 ff. GwG
* Risikobasierter Ansatz — § 4 GwG
* Verstärkte Sorgfaltspflichten für Hochrisiko-Geschäftsbeziehungen
  — § 15 GwG
* Vereinfachte Sorgfaltspflichten für niedrige Risiken — § 14 GwG
* Verdachtsmeldungspflicht an die FIU (Financial Intelligence Unit
  Deutschland) — § 43 GwG
* Risikoanalyse + interne Sicherungsmaßnahmen — § 5 + 6 GwG
* Aufzeichnungs- + Aufbewahrungspflicht — § 8 GwG

Aufsichtsbehörde: BaFin (Bankaufsicht Geldwäsche-Referate +
sektorbezogene Geldwäscheaufsicht).

### 4.2 Cyrenza-Beitrag zur Geldwäsche-Compliance

* **KYC / Identifizierung** — `legal-client-onboarding` und
  `finance-client-onboarding` Agenten erstellen strukturierte
  KYC-Akten mit Standardprüfungen (PEP, Sanktionen, EU-+
  ONU-Konsolidierte Listen)
* **Risikobewertung** — Tools zur Klassifizierung des
  Geldwäscherisikos des Vertragspartners (niedrig / Standard / hoch)
* **Dokumentation der Sorgfalt** — automatische Audit-Trails für
  jede durchgeführte Sorgfaltsprüfung
* **Sanktions-Filtering** — optionale Integration mit konsolidierten
  Sanktionslisten (EU, OFAC, ONU)

**WICHTIG:** Cyrenza ersetzt nicht die Beurteilung des Compliance-
Officers / Geldwäschebeauftragten hinsichtlich der Qualifizierung
einer Situation als verdächtig. Die Verdachtsmeldung an die FIU
bleibt eine Entscheidung des Geldwäschebeauftragten unter Aufsicht
der internen Compliance-Funktion.

### 4.3 Aufbewahrung der Geldwäschedaten

Gemäß **§ 8 GwG** müssen Verpflichtete die Identifizierungs- und
Transaktionsdokumente **5 Jahre** ab Beendigung der Geschäftsbeziehung
aufbewahren (kann auf 10 Jahre erhöht werden für gewisse
Berufsgeheimnisträger).

Cyrenza konfiguriert automatisch eine Aufbewahrungsdauer von 5
Jahren für KYC-Akten + Geldwäsche-Sorgfaltspflicht-Dokumente, mit
Sperrung gegen vorzeitige Löschung.

---

## 5. WpÜG-Compliance bei Übernahmen

Bei Cyrenza-Einsatz für M&A-Transaktionen mit börsennotierten Zielen
sind die Anforderungen des WpÜG zu berücksichtigen:

* **§ 35 WpÜG — Pflichtangebot** bei 30%-Kontrollerwerb
* **§§ 11-14 WpÜG — BaFin-Aufsicht** + Übernahme-Dokument-Genehmigung
* **§ 33 WpÜG — Verbot der Vereitelungshandlungen** während des
  Angebotszeitraums
* **§ 39a WpÜG — Squeeze-out** bei 95%
* **§ 327a AktG — aktienrechtlicher Squeeze-out** (Alternative
  zu WpÜG-Squeeze-out)

Cyrenza unterstützt Übernahme-Workflows durch:
* Spezialisierte Reviewer (`system-reviewer-finance-ma` mit
  DE-spezifischen Checks)
* Templates für Übernahme-Dokumente, Bid-Letter, Fairness-Opinion
* Insider-Information-Behandlung über Information-Barriers

---

## 6. KI-Verordnung (EU AI Act) — Finanzsektor-Spezifika

### 6.1 Anwendung auf Finanzdienstleister

EU KI-Verordnung 2024/1689 — abhängig vom Anwendungsbereich gilt:

* **Hochrisiko-Anwendung (Anhang III Nr. 5(b))** — KI-Systeme zur
  Bewertung der Kreditwürdigkeit oder zur Vergabe von Krediten
  (außer Fraud-Detection-Systeme): **HOCHRISIKO**
* **Hochrisiko-Anwendung (Anhang III Nr. 5(c))** — KI-Systeme zur
  Risikobeurteilung + Preisbildung in Lebensversicherungen +
  Krankenversicherungen: **HOCHRISIKO**

Für Cyrenza-Einsatz im Finanzsektor:
* **Cyrenza ist GPAI-Integrator (Art. 25)** — keine eigene
  Hochrisiko-Klassifizierung
* **Anwender (Deployer) der Cyrenza-Plattform** für Kreditbewertung
  oder Kapitalanlage-Beratung kann Hochrisiko-Klassifizierung
  treffen — dann gelten zusätzliche Pflichten:
  * Folgenabschätzung der Grundrechte (FRIA, Art. 27)
  * Menschliche Aufsicht (Art. 14)
  * Dokumentation schwerwiegender Vorfälle (Art. 73)

### 6.2 BaFin als nationale KI-Verordnungs-Aufsichtsbehörde
für Finanzdienstleister

* BaFin koordiniert mit BMI (zentrale KI-Aufsicht), BMF
  (Finanzdienstleistungs-spezifisch), AGCM-Äquivalente, ggf. BfDI
  (Datenschutz-spezifisch)
* Spezifische BaFin-Erwartungen werden über Merkblätter und
  Konsultationen entwickelt (analog zu MaRisk)

---

## 7. Datenresidenz + Hosting

### 7.1 Verfügbare Regionen für deutsche Finanzinstitute

* **Frankfurt** — `eu-central-1` (Standard für deutsche Mandanten,
  wesentlich für BaFin-Anforderungen)
* **Paris** — `eu-west-3` (Option)
* **Dublin** — `eu-west-1` (Option)
* **Frankfurt + Backup-Region** — Hochverfügbarkeitsoption

### 7.2 Datenübertragung außerhalb der EU

Per Standard keine Datenübertragung außerhalb der EU. Optionen:
* **Verlagerung an US-FedRAMP-zertifizierten Provider** für
  spezifische Anwendungsfälle (mit Tenant-Opt-In)
* **Tenant-Opt-In via `cross_border_inference_consent`** für
  KI-Inferenz an internationalen Modellanbietern
* Volle Schrems-II-Compliance (TIA durchgeführt; SCCs +
  zusätzliche technische Maßnahmen)

### 7.3 Cloud-Service-Provider-Konzentrationsrisiko

BaFin + EBA Anforderungen zur Vermeidung von Konzentrationsrisiken:
* Cyrenza-Multi-Cloud-Strategie (Google Cloud + AWS + Azure-Optionen)
* Exit-Strategie dokumentiert in DPA
* Daten-Portabilität in Standardformaten gewährleistet (JSON, CSV,
  DOCX, XLSX)

---

## 8. Zertifizierungen + Audits

* **SOC 2 Type II** — jährliches Audit; Bericht unter NDA verfügbar
* **ISO 27001:2022** — gültig
* **ISO 27018:2019** — gültig
* **BSI C5:2020** (Cloud Computing Compliance Criteria Catalogue) —
  in Beurteilung; Ziel Q3 2026 (kritisch für deutschen
  Finanzsektor + Bundesverwaltung)
* **TISAX (Trusted Information Security Assessment Exchange)** —
  Stufe 3 angestrebt 2027
* **DORA-Konformität** (Verordnung (EU) 2022/2554, ab Januar 2025)
* **EBA GL/2019/02** Auslagerungsleitlinien-Konformität dokumentiert

---

## 9. Vertragliche Bestimmungen

Im Master Service Agreement (MSA) für deutsche Finanzdienstleister:

1. **Auslagerungsvertrag im Sinne des § 25b KWG / § 31 WpIG** —
   wenn die Cyrenza-Nutzung eine wesentliche Auslagerung darstellt:
   * BaFin-Anzeigepflicht-Unterstützung
   * Prüfungsrechte der BaFin + Bundesbank gemäß § 25b KWG +
     § 31 WpIG
   * Subunternehmer-Notifikation
   * Eskalations- + Notfallprozeduren
2. **Audit-Rechte** — jährlich durch Mandant + ad-hoc bei
   begründetem Anlass
3. **Daten-Lokalisierung** — Standard Frankfurt; vertraglich
   verbindlich
4. **DORA-konforme Vertragsbestandteile** (für Finanzinstitute)
5. **Beendigungsrechte** + **Daten-Portabilität** + **Übergabe**
   gemäß BaFin / EBA-Anforderungen
6. **Versicherung** — Berufshaftpflicht + Cyber + Daten-Lecks mit
   marktangemessenen Höchstgrenzen

---

## 10. Verifizierungsliste für externen Wirtschaftsanwalt

| # | Prüfpunkt | Status |
|---|---|---|
| 1 | Genauigkeit der WpHG / KWG / WpIG-Verweise | Zu prüfen |
| 2 | Konsistenz mit aktueller MAR-Implementierungspraxis | Zu prüfen |
| 3 | Konsistenz mit BaFin-MaRisk + BAIT-Anforderungen | Zu prüfen |
| 4 | Angemessenheit der Auslagerungsvertrag-Bestimmungen (§ 25b KWG / § 31 WpIG) | Zu prüfen |
| 5 | DORA-Vertragskonformität (ab Januar 2025) | Zu prüfen |
| 6 | EBA / ESMA Auslagerungsleitlinien-Konformität | Zu prüfen |
| 7 | Genauigkeit der GwG-Schwellen + Zeitpläne | Zu prüfen |
| 8 | Angemessenheit der KI-Verordnungs-Konformität (Hochrisiko-Klassifizierung) | Zu prüfen |
| 9 | Konsistenz mit BaFin-KI-Merkblatt + zukünftigen Konsultationen | Zu prüfen |
| 10 | Angemessenheit der Vertraulichkeitsbestimmungen (§ 9 KWG / § 95 WpHG) | Zu prüfen |
| 11 | Information-Barrier-Mechanismen für Mehrmandantenkonflikte | Zu prüfen |
| 12 | Konformität der Zertifizierungen (BSI C5 + TISAX-Ziele) | Zu prüfen |
| 13 | Validierung der MSA-Vertragsbestimmungen (Haftungsbeschränkung, Versicherung) | Zu prüfen |
| 14 | Angemessenheit der Reversibilitätsverfahren (30 Tage Löschung vs. BaFin-Anforderungen) | Zu prüfen |
| 15 | Cross-Border-Datenübertragungsschutz (insbesondere DE-US-Datenflüsse für US-Modellanbieter) | Zu prüfen |

---

## 11. Anhänge

### Anhang A — Glossar

* **BaFin** — Bundesanstalt für Finanzdienstleistungsaufsicht
* **WpHG** — Wertpapierhandelsgesetz
* **KWG** — Kreditwesengesetz
* **WpIG** — Wertpapierinstitutsgesetz
* **WpPG** — Wertpapierprospektgesetz
* **KAGB** — Kapitalanlagegesetzbuch
* **WpÜG** — Wertpapiererwerbs- und Übernahmegesetz
* **AktG** — Aktiengesetz
* **GwG** — Geldwäschegesetz
* **MAR** — Marktmissbrauchsverordnung (Verordnung (EU) Nr. 596/2014)
* **MiFID II** — Markets in Financial Instruments Directive II
* **DORA** — Digital Operational Resilience Act (Verordnung (EU)
  2022/2554)
* **MaRisk** — Mindestanforderungen an das Risikomanagement
* **BAIT / VAIT / KAIT** — Bankaufsichtliche / Versicherungs- /
  Kapitalverwaltungs-aufsichtliche Anforderungen an die IT
* **EBA / ESMA / EIOPA** — European Banking / Securities and Markets /
  Insurance and Occupational Pensions Authority
* **FIU** — Financial Intelligence Unit Deutschland
* **DSB** — Datenschutzbeauftragter
* **DPA** — Data Processing Agreement / Auftragsverarbeitungsvertrag
* **TIA** — Transfer Impact Assessment

### Anhang B — Kontakte

* **Cyrenza-DSB** — im DPA mitgeteilt
* **Cyrenza-Sicherheitsteam** — im Rahmenvertrag mitgeteilt
* **Notfallverfahren (Sicherheitsvorfall)** — 24/7-Hotline im DPA
  mitgeteilt

---

## English Summary

This document is the German Finance compliance narrative for Cyrenza,
the AI platform serving German financial-services firms supervised by
BaFin (Federal Financial Supervisory Authority) — investment banks,
asset managers, PE/VC firms, M&A advisers, corporate finance boutiques.

**Frameworks addressed:**

1. **Banking + securities law** — KWG (Banking Act); WpHG (Securities
   Trading Act); WpIG (Securities Institutions Act, in force 2021 —
   IFR/IFD implementation); WpPG (Prospectus Act); KAGB (Investment
   Code)
2. **Market conduct** — MAR (EU 596/2014) + WpHG national overlay;
   MiFID II + MiFIR; insider information handling; ad-hoc disclosure
3. **Outsourcing** — § 25b KWG (banks) / § 31 WpIG (securities firms);
   BaFin Circular 11/2021 MaRisk AT 9; EBA Outsourcing Guidelines
   2019/02; DORA (in force January 2025) for digital operational
   resilience
4. **AML** — GwG (Money Laundering Act); FIU reporting via STR;
   5-year retention (10 years for certain professions)
5. **Takeovers** — WpÜG (Takeover Act); 30% mandatory bid; 95%
   squeeze-out
6. **AI Act compliance** — credit-scoring (Annex III §5(b)) + life-
   /health-insurance pricing (Annex III §5(c)) classified HIGH RISK;
   FRIA + human oversight + serious-incident documentation required
   for deployers
7. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO 27018:2019;
   BSI C5:2020 target Q3 2026 (critical for German financial sector);
   TISAX Level 3 target 2027

**Germany-specific notes:**

* BaFin classifies Cyrenza usage as outsourcing under § 25b KWG (banks)
  / § 31 WpIG (securities firms); contractual provisions support
  BaFin notification + Bundesbank audit rights + subprocessor
  notification + exit strategy
* DORA contractual provisions (Art. 30 — ICT third-party providers,
  subcontractor notification, audit rights, exit right) embedded in
  DPA from January 2025
* Frankfurt (`eu-central-1`) is default region for German tenants;
  cross-border to US blocked by default; opt-in via tenant parameter

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Matter-level isolation + Information Barriers (Chinese walls) for
  conflict-of-interest management — critical for sell-side / buy-
  side / underwriter / researcher separation
* Default hosting in `eu-central-1` (Frankfurt); EU-only by default
* Foundation model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to source

**Contractual representations:**

* Outsourcing agreement compliant with § 25b KWG / § 31 WpIG
* Hosting commitment in chosen region; no transfer outside EU without
  explicit opt-in
* No reuse of tenant data for training (foundation models OR Cyrenza)
* DORA-compliant contract clauses for ICT-third-party-provider
  obligations
* Annual client right-to-audit + ad-hoc audit rights for BaFin +
  Bundesbank
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for breach of
  banking secrecy + personal data breaches

**Status:** DRAFT — outside German banking-law counsel review pending.
Verification checklist (15 items) provided in section 10.

**Date:** May 2026
