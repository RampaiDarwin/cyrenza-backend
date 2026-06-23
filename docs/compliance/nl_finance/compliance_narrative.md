# Cyrenza — Naleving voor Nederlandse financiëledienstverleners (investment banking, asset management, PE/VC)

**Status:** CONCEPT (te valideren door Nederlandse advocaat
gespecialiseerd in financieel toezichtsrecht + gegevensbescherming
vóór distributie aan cliënten)
**Datum concept:** mei 2026
**Reikwijdte:** Naleving van het Cyrenza-platform voor Nederlandse
financiëledienstverleners onder toezicht van de AFM (Autoriteit
Financiële Markten) en DNB (De Nederlandsche Bank) —
beleggingsondernemingen, beheerders van beleggingsinstellingen,
private equity- en venture capital-fondsen, M&A-adviseurs,
corporate finance-boutiques
**Doelgroep:** CISO / Functionaris voor de Gegevensbescherming (FG) /
Bestuurder / Compliance Officer; bedrijfsjurist die AI-oplossingen
beoordeelt; externe accountant; AFM- of DNB-toezichthouder

---

## 1. Managementsamenvatting

Dit document beschrijft de nalevingspositie van Cyrenza ten opzichte
van de regulatoire en professionele eisen die van toepassing zijn op
Nederlandse financiëledienstverleners die een AI-platform gebruiken
voor het produceren van financiële dienstverlening voor hun cliënten.

Cyrenza biedt een SaaS-platform voor generatieve AI met
sectorspecifieke specialisatie (juridisch, financieel, verzekeringen,
commercieel vastgoed, residentieel vastgoed, consultancy, marketing,
bedrijfsvoering) met meer dan 187 specialistische agenten.

**Regulatoire en professionele referentiekaders:**

1. **Wet op het financieel toezicht (Wft, 2007)** — overkoepelende
   wet voor het Nederlandse financieel toezicht, met name:
   * Hoofdstuk 2.2 — vergunningplicht voor financiëledienstverleners
   * Afdeling 4.3.7 — uitbesteding (outsourcing)
   * Afdeling 5.4 — marktmisbruik (MAR-uitvoering)
   * Hoofdstuk 5.1 — prospectusplicht (Prospectus Regulation
     uitvoering)
   * Hoofdstuk 5.5 — openbaar bod (overnamerecht)
2. **Besluit Gedragstoezicht financiële ondernemingen Wft (BGfo)** —
   uitvoeringsbesluit voor de Wft betreffende gedragsregels
3. **Besluit prudentiële regels Wft (Bpr)** — prudentiële uitvoerings-
   regels
4. **Besluit openbare biedingen Wft (Bob, 2007)** — uitvoeringsbesluit
   voor openbare overnamebiedingen
5. **Burgerlijk Wetboek Boek 2 — Rechtspersonen** — vennootschapsrecht
   (vooral art. 2:101 ss. NV-bestuur, art. 2:107a aandeelhoudersbesluit,
   art. 2:391 jaarverslag, art. 2:359a-2:359d openbare biedingen)
6. **Verordening (EU) 596/2014 (MAR — Market Abuse Regulation)** —
   rechtstreeks van toepassing; Wft Afdeling 5.4 vormt nationale
   overlay
7. **Verordening (EU) 2017/1129 (Prospectus Regulation)** —
   rechtstreeks van toepassing
8. **MiFID II (Richtlijn 2014/65/EU) + MiFIR (Verordening (EU)
   600/2014)** — omgezet in Nederlands recht via Wft + BGfo
9. **Verordening (EU) 2022/2554 (DORA — Digital Operational Resilience
   Act)** — van toepassing vanaf 17 januari 2025; nationale uitvoering
   via DNB + AFM
10. **Wet ter voorkoming van witwassen en financieren van terrorisme
    (Wwft, 2008)** — anti-witwaswet; FIU-Nederland; bewaartermijn
    5 jaar
11. **Sanctiewet 1977** — uitvoering van EU- en VN-sancties
12. **AVG + Uitvoeringswet AVG** — gegevensbescherming (zie nl_legal
    pack)
13. **Verordening (EU) 2024/1689 (AI-verordening)** — zie nl_legal +
    aanvulling financiële sector hieronder (Bijlage III §5(b) krediet
    + §5(c) verzekeringen)

---

## 2. Toezichtsarchitectuur — AFM + DNB

### 2.1 Twin-peaks-model

Nederland hanteert een **twin-peaks-toezichtsmodel**:

* **AFM (Autoriteit Financiële Markten)** — gedragstoezicht +
  marktintegriteit; toezicht op markten, beleggingsondernemingen,
  beheerders, market abuse, prospectussen, openbare biedingen
* **DNB (De Nederlandsche Bank)** — prudentieel toezicht; toezicht op
  banken, verzekeraars, pensioenfondsen, betaalinstellingen; coopereert
  met de ECB in het Single Supervisory Mechanism (SSM) voor
  significante banken
* **Ministerie van Financiën** — wetgevend kader
* **ACM (Autoriteit Consument & Markt)** — concurrentie + telecom +
  sectorspecifiek
* **Autoriteit Persoonsgegevens (AP)** — gegevensbescherming

Samenwerking AFM-DNB is geformaliseerd via convenanten en
gemeenschappelijke regelgevingsinitiatieven.

### 2.2 Implicaties van de inzet van Cyrenza

Cyrenza is opgezet als een AI-platform dat financiëledienstverleners
ondersteunt bij de productie van hun professionele dienstverlening,
zonder hun regulatoire of professionele verantwoordelijkheid te
vervangen. De met Cyrenza geproduceerde dienstverlening blijft die
van de financiëledienstverlener, die de volledige regulatoire
verantwoordelijkheid draagt.

**Belangrijkste regulatoire overwegingen:**

1. **Uitbesteding (outsourcing) — Afdeling 4.3.7 Wft + art. 31-39
   BGfo + DNB Goede Praktijken Uitbesteding** — het gebruik van
   Cyrenza kan kwalificeren als uitbesteding van wezenlijke functies
   afhankelijk van de reikwijdte. EBA Guidelines on Outsourcing
   Arrangements (EBA/GL/2019/02) en DNB Q&A's zijn de relevante
   referenties.
   * Beoordeling vereist: kwalificeert het gebruik van Cyrenza als
     "uitbesteding van wezenlijke werkzaamheden of materiële
     bedrijfsprocessen"?
   * Zo ja, AFM / DNB beschikken over auditrechten + voorafgaande
     melding + toetsing van contracten
   * Cyrenza biedt een gestandaardiseerd DPA met rechten/verplichtingen
     conform AFM / DNB-eisen + EBA Guidelines

2. **Uitbestedingsregister** — conform EBA Guidelines + ESMA + DNB
   Q&A moeten alle materiële uitbestedingen worden opgenomen in een
   centraal register. Cyrenza biedt een sjabloon voor inschrijving +
   vereiste metadata.

3. **DORA-kader (vanaf januari 2025)** — DORA stelt uniforme eisen
   voor de digitale operationele weerbaarheid van financiële
   entiteiten. Cyrenza-contracten (DPA) integreren de verplichte
   contractuele bepalingen van art. 30 DORA:
   * Nauwkeurige beschrijving van geleverde ICT-functies en -diensten
   * Plaats van uitvoering van functies/diensten
   * Voorwaarden voor wijziging of beëindiging
   * Informatiebeveiliging (integriteit, vertrouwelijkheid)
   * Beschikbaarheid, prestaties, capaciteit
   * Samenwerking met bevoegde autoriteiten
   * Rechten op toegang, inspectie, audit
   * Melding van ernstige ICT-incidenten
   * Beëindigingsrecht + uitstapmaatregelen

4. **Geheimhouding + beroepsgeheim (art. 1:89 Wft — toezicht-
   geheimhouding ; art. 5:48 Wft — informatieverboden)** — financiële
   dienstverleners zijn onderworpen aan een verzwaard beroepsgeheim.
   Cyrenza-mechanismen (multi-tenant-isolatie, encryptie, geen
   hergebruik van gegevens voor modeltraining) ondersteunen de
   naleving van deze verplichting.

### 2.3 AFM- + DNB-verwachtingen ten aanzien van AI in de financiële
sector

AFM en DNB hebben verwachtingen geformuleerd ten aanzien van het
gebruik van AI in de financiële sector:

* **DNB — General principles for the use of Artificial Intelligence
  in the financial sector (juli 2019, geactualiseerd)** — SAFEST-
  beginselen: Soundness, Accountability, Fairness, Ethics, Skills,
  Transparency
* **AFM — Beleidsregels Toepassing AI (in ontwikkeling)** —
  governance, modelvalidatie, menselijke supervisie
* **AFM-DNB-AP — Joint position papers** over AI + financiële
  dienstverlening
* **EIOPA + ESMA + EBA Joint Guidelines** over AI in de financiële
  sector — in ontwikkeling

Cyrenza ondersteunt:
* **Modelrisicobeheer** — provenance markers (PROV), reviewer agents,
  vertrouwensindicatoren, auditlogs
* **Verklaarbaarheid** — alle uitspraken zijn herleidbaar naar bronnen
* **Menselijke supervisie** — geen volledig geautomatiseerde
  besluiten met juridische / regulatoire effecten; alle output
  vereist menselijke verificatie
* **SAFEST-beginselen** — DNB-uitgangspunten zijn ingebouwd in de
  platformarchitectuur

---

## 3. Marktmisbruik (MAR + Wft Afdeling 5.4)

### 3.1 MAR (Verordening (EU) 596/2014) rechtstreeks van toepassing

MAR is rechtstreeks van toepassing in Nederland; Wft Afdeling 5.4 +
BGfo bieden de nationale aanvullingen.

**Gedekte gebieden:**
* Handel met voorwetenschap (art. 14 + 8 MAR; art. 5:53 Wft)
* Voorwetenschap + openbaarmaking (art. 17 MAR; art. 5:25i Wft)
* Marktmanipulatie (art. 12 + 15 MAR; art. 5:58 Wft)
* Transacties van leidinggevenden (art. 19 MAR; art. 5:60 Wft)

### 3.2 Implicaties voor de inzet van Cyrenza

1. **Bescherming van voorwetenschap** — bij gebruik van Cyrenza voor
   M&A-, IPO- of herstructureringsdossiers gelden de MAR-
   voorwetenschapregels. De Cyrenza-mechanismen (multi-tenant-
   isolatie, matter-niveau-toegang, informatiebarrières)
   ondersteunen de naleving.

2. **Insiderslijst (art. 18 MAR)** — financiëledienstverleners
   moeten insiderslijsten bijhouden. Cyrenza-auditlogs ondersteunen
   de documentatie van toegang tot voorwetenschap.

3. **Gesloten periodes (closed periods) — art. 19 MAR** — 30 dagen
   vóór publicatie van jaar- en halfjaarcijfers. Het gebruik van
   Cyrenza voor de voorbereiding van communicatie moet rekening
   houden met deze periodes.

4. **Openbaarmaking voorwetenschap (art. 17 MAR + art. 5:25i Wft)** —
   AFM ontvangt meldingen via het Loket Financiële Markten. Het
   gebruik van Cyrenza voor de voorbereiding van openbaarmakingen moet
   de vertrouwelijkheid waarborgen tot het moment van publicatie.

### 3.3 Informatiebarrières (Chinese walls)

Cyrenza biedt native mechanismen voor de implementatie van
informatiebarrières:

* **Multi-tenant-isolatie** op platformniveau (PostgreSQL Row-Level
  Security + Weaviate-tenant-isolatie + tenant-specifieke encryptie)
* **Matter-niveau-toegang** binnen dezelfde tenant — kritisch voor de
  scheiding van adviesteams (bv. buy-side vs sell-side van een M&A;
  underwriter vs onderzoeker van een IPO)
* **Onveranderbare auditlog** — alle cross-matter-toegang wordt
  vastgelegd in een onveranderbare auditlog
* **Validatie door Compliance Officer** voor het opheffen van de
  barrière

---

## 4. Anti-witwassen (Wwft)

### 4.1 Reikwijdte voor financiëledienstverleners

Nederlandse financiëledienstverleners zijn "instellingen" in de zin
van **art. 1a Wwft** met uitgebreide anti-witwasverplichtingen:

* Cliëntenonderzoek (KYC) — art. 3 ss. Wwft
* Identificatie van uiteindelijk belanghebbende (UBO) met toegang tot
  het UBO-register bij de Kamer van Koophandel — art. 3 lid 2 sub b
* Verscherpt cliëntenonderzoek voor hoog risico — art. 8
* Vereenvoudigd cliëntenonderzoek voor laag risico — art. 6
* Melding van ongebruikelijke transactie (MOT) aan **FIU-Nederland** —
  art. 16 Wwft
* Bewaarplicht — art. 33 Wwft (5 jaar na beëindiging zakelijke
  relatie of uitvoering incidentele transactie)
* Risicomanagementsysteem + interne procedures + Compliance Officer +
  onafhankelijke audit-functie — art. 2c-2d Wwft

Toezichthouder: DNB (banken, verzekeraars, pensioenfondsen,
betaalinstellingen, trustkantoren) + AFM (beleggingsondernemingen,
beheerders).

### 4.2 Bijdrage van Cyrenza aan Wwft-naleving

* **Gestructureerde KYC** — agenten `legal-client-onboarding` en
  `finance-client-onboarding` produceren gestructureerde KYC-dossiers
  met standaardcontroles (PEP, sancties, geconsolideerde EU + VN +
  OFAC-lijsten, UBO-register)
* **Risicobeoordeling** — analytische tools voor de classificatie van
  het witwasrisico van de cliënt (laag / standaard / hoog)
* **Documentatie van zorgvuldigheidsmaatregelen** — automatische
  audit trails voor elke uitgevoerde zorgvuldigheidsmaatregel
* **Sanctie-screening** — optionele integratie met geconsolideerde
  databases (EU, OFAC, VN); voldoet aan **Sanctiewet 1977**

**BELANGRIJK:** Cyrenza vervangt niet het oordeel van de Compliance
Officer over de kwalificatie van een situatie als ongebruikelijk. De
MOT bij FIU-Nederland blijft een interne beslissing van de
dienstverlener.

### 4.3 Bewaartermijn Wwft-gegevens

Conform **art. 33 Wwft** moeten instellingen identificatie- en
transactiedocumenten **5 jaar** bewaren na beëindiging van de
zakelijke relatie of uitvoering van de incidentele transactie.

Cyrenza configureert automatisch een retentieperiode van 5 jaar voor
KYC-dossiers + Wwft-zorgvuldigheidsdocumenten, met blokkering tegen
voortijdige verwijdering.

---

## 5. Openbare overnamebiedingen (Wft Hoofdstuk 5.5 + Bob)

Voor het gebruik van Cyrenza in M&A-transacties met beursgenoteerde
doelen:

* **Art. 5:70 Wft + art. 5 Bob — verplicht openbaar bod** bij
  verkrijging van overwegende zeggenschap (≥ 30% van de stemrechten)
* **Art. 5:71 Wft + art. 7-8 Bob — vrijwillig openbaar bod** —
  goedkeuring AFM voor biedingsbericht
* **Art. 18 Bob — passivity rule (verbod beschermingsmaatregelen)** —
  verbod op vereitlende handelingen tijdens biedingsperiode, behoudens
  toestemming van AVA
* **Art. 2:359c BW — uitkoopprocedure (squeeze-out)** bij 95%
  zeggenschap; **art. 2:359d BW — uittreedprocedure (sell-out)**
* **Nederlandse Corporate Governance Code 2022 (Code Tabaksblat
  opvolger, MCCG)** — best practices voor openbaar bod

Cyrenza ondersteunt openbaar-bod-workflows door:
* Specialistische reviewer (`system-reviewer-finance-ma` met
  NL-specifieke content)
* Sjablonen voor biedingsberichten AFM, engagement letters, fairness
  opinions, AVA-rapporten
* Beheer van voorwetenschap via informatiebarrières

---

## 6. AI-verordening — specifieke aspecten financiële sector

### 6.1 Toepassing op financiëledienstverleners

Verordening (EU) 2024/1689 — afhankelijk van de toepassingscontext:

* **Hoogrisico-toepassing (Bijlage III §5(b))** — AI-systemen voor
  het beoordelen van de kredietwaardigheid of voor het opstellen van
  kredietratings (m.u.v. fraudedetectiesystemen): **HOOGRISICO**
* **Hoogrisico-toepassing (Bijlage III §5(c))** — AI-systemen voor
  risicobeoordeling + tarifering in levens- + ziektekostenverzekeringen:
  **HOOGRISICO**

Voor de inzet van Cyrenza in de financiële sector:
* **Cyrenza is GPAI-integrator (art. 25)** — geen eigen
  hoogrisicoclassificatie
* **De gebruiker (deployer) van het Cyrenza-platform** voor
  kredietbeoordeling of beleggingsadvies kan onder de
  hoogrisicoclassificatie vallen — dan gelden aanvullende
  verplichtingen:
  * Effectbeoordeling fundamentele rechten (FRIA, art. 27)
  * Menselijke supervisie (art. 14)
  * Documentatie van ernstige incidenten (art. 73)

### 6.2 RDI + AFM + DNB als nationale autoriteiten voor de
AI-verordening

* **RDI (Rijksinspectie Digitale Infrastructuur)** is voorgenomen
  als nationaal coördinerend toezichthouder voor de AI-verordening
  in Nederland (formele aanwijzing in voorbereiding); momenteel werkt
  Nederland met een afgestemde aanpak tussen AP, RDI, AFM, DNB
* **AFM + DNB** zijn de sectorale autoriteiten voor AI-systemen
  ingezet in de financiële sector, in coördinatie met RDI en AP
  (gegevensbescherming)
* Gezamenlijke communicaties en sectorale richtsnoeren zijn in
  ontwikkeling

---

## 7. Gegevensresidentie + hosting

### 7.1 Beschikbare regio's voor Nederlandse financiëledienstverleners

* **Amsterdam** — `eu-west-1` (AWS Amsterdam) of `europe-west4`
  (Google Cloud Eemshaven) (standaard voor Nederlandse tenants, in
  lijn met AFM- / DNB-verwachtingen op gegevensresidentie)
* **Frankfurt** — `eu-central-1` (optie)
* **Parijs** — `eu-west-3` (optie)
* **Dublin** — `eu-west-1` (optie voor cross-border-fondsen)

### 7.2 Overdrachten buiten de EU

Standaard geen overdrachten buiten de EU. Opties:
* **Cross-border-inferentie** via tenant opt-in
  (`cross_border_inference_consent`) voor modellen die niet
  beschikbaar zijn in EU-regio
* Volledige Schrems-II-naleving (TIA uitgevoerd; SCC + aanvullende
  technische maatregelen)

### 7.3 Cloud-concentratierisico

AFM + DNB + EBA-eisen om concentratierisico te vermijden:
* Cyrenza multi-cloud-strategie (Google Cloud + AWS + Azure-opties)
* Uitstapstrategie gedocumenteerd in DPA
* Gegevensportabiliteit gegarandeerd in standaardformaten (JSON, CSV,
  DOCX, XLSX)

### 7.4 BIO + NEN 7510

* **BIO (Baseline Informatiebeveiliging Overheid)** — relevant voor
  financiëledienstverleners die de Nederlandse overheid bedienen
  (bijv. waterschappen, BNG Bank); Cyrenza-roadmap voor BIO-
  alignering Q4 2026
* **NEN 7510** — voor financiële entiteiten met gezondheidsdata-
  componenten (bijv. ziektekostenverzekeraars): hoofdstuk inzake
  zorginformatiebeveiliging

---

## 8. Certificeringen + audits

* **SOC 2 Type II** — jaarlijkse audit; rapport beschikbaar onder NDA
* **ISO 27001:2022** — vigerend
* **ISO 27018:2019** — vigerend
* **BIO (Baseline Informatiebeveiliging Overheid)** — alignering in
  beoordeling; doelstelling Q4 2026 (kritisch voor
  financiëledienstverleners die de Nederlandse overheid bedienen)
* **NEN 7510** — voor entiteiten met gezondheidsdata; routekaart 2027
* **DORA-conformiteit** (Verordening (EU) 2022/2554; van kracht
  januari 2025)
* **Conformiteit aan EBA GL/2019/02** uitbestedingsrichtsnoeren
* **Pen-test per kwartaal** — door gekwalificeerde derde partij
* **Jaarlijkse ISO 27001 + 27018-audit** — door geaccrediteerd
  certificerend orgaan (Raad voor Accreditatie)

---

## 9. Contractuele bepalingen

In de Master Service Agreement (MSA) voor Nederlandse
financiëledienstverleners:

1. **Uitbestedingsovereenkomst conform Afdeling 4.3.7 Wft + DNB Goede
   Praktijken Uitbesteding** — wanneer het gebruik van Cyrenza een
   materiële uitbesteding vormt:
   * Ondersteuning bij meldingen aan AFM / DNB
   * Auditrechten AFM + DNB + ECB (waar van toepassing)
   * Melding van vervolg-onderaannemers
   * Escalatie- + noodprocedures
2. **Auditrechten** — jaarlijks door cliënt + ad-hoc bij gegronde
   reden
3. **Gegevenslokalisatie** — Amsterdam standaard; contractueel
   vastgelegd
4. **DORA-conforme contractuele bepalingen** (voor financiële
   entiteiten)
5. **Beëindigingsrechten** + **gegevensportabiliteit** + **transitie**
   conform AFM- / DNB-eisen
6. **Verzekering** — beroepsaansprakelijkheid + cyber + datalek met
   marktconforme limieten

---

## 10. Verificatielijst voor extern juridisch adviseur

| # | Punt te verifiëren | Status |
|---|---|---|
| 1 | Juistheid van Wft-, BGfo-, Bpr-, Bob-verwijzingen | Te verifiëren |
| 2 | Consistentie met recente MAR-uitvoeringspraktijk | Te verifiëren |
| 3 | Consistentie met DNB Goede Praktijken Uitbesteding + AFM-verwachtingen | Te verifiëren |
| 4 | Toereikendheid van uitbestedingscontract-bepalingen (Wft Afdeling 4.3.7) | Te verifiëren |
| 5 | DORA-contractconformiteit (vanaf januari 2025) | Te verifiëren |
| 6 | Conformiteit met EBA + ESMA-uitbestedingsrichtsnoeren | Te verifiëren |
| 7 | Juistheid van Wwft-drempels + termijnen (5 jaar bewaartermijn) | Te verifiëren |
| 8 | Toereikendheid van AI-verordening-conformiteit (hoogrisico-classificatie) | Te verifiëren |
| 9 | Consistentie met DNB SAFEST-beginselen + AFM-AI-beleidsregels | Te verifiëren |
| 10 | Toereikendheid van geheimhoudingsbepalingen (art. 1:89 + 5:48 Wft) | Te verifiëren |
| 11 | Informatiebarrière-mechanismen voor multi-mandaat-conflicten | Te verifiëren |
| 12 | Conformiteit van certificeringen (BIO + NEN 7510-doelstellingen) | Te verifiëren |
| 13 | Validatie van MSA-contractbepalingen (aansprakelijkheidsbeperking, verzekering) | Te verifiëren |
| 14 | Toereikendheid van reversibiliteitsprocedures (30 dagen verwijdering vs AFM/DNB-eisen) | Te verifiëren |
| 15 | Bescherming van cross-border-overdrachten (in het bijzonder NL-VS voor VS-modelaanbieders) | Te verifiëren |

---

## 11. Bijlagen

### Bijlage A — Begrippenlijst

* **AFM** — Autoriteit Financiële Markten (gedragstoezicht)
* **DNB** — De Nederlandsche Bank (prudentieel toezicht + FIU-NL
  toezicht)
* **AP** — Autoriteit Persoonsgegevens
* **ACM** — Autoriteit Consument & Markt
* **RDI** — Rijksinspectie Digitale Infrastructuur (voorgenomen
  AI-toezichthouder)
* **FIU-Nederland** — Financial Intelligence Unit Nederland
* **Wft** — Wet op het financieel toezicht
* **BGfo** — Besluit Gedragstoezicht financiële ondernemingen Wft
* **Bpr** — Besluit prudentiële regels Wft
* **Bob** — Besluit openbare biedingen Wft
* **Wwft** — Wet ter voorkoming van witwassen en financieren van
  terrorisme
* **MOT** — Melding Ongebruikelijke Transactie (Wwft)
* **UBO** — Uiteindelijk Belanghebbende
* **MAR** — Verordening (EU) 596/2014 (Market Abuse Regulation)
* **MiFID II** — Markets in Financial Instruments Directive II
* **DORA** — Digital Operational Resilience Act (Verordening (EU)
  2022/2554)
* **EBA / ESMA / EIOPA** — European Banking / Securities and Markets /
  Insurance and Occupational Pensions Authority
* **SSM** — Single Supervisory Mechanism (ECB)
* **BIO** — Baseline Informatiebeveiliging Overheid
* **NEN 7510** — Nederlandse norm voor zorginformatiebeveiliging
* **MCCG** — Monitoring Commissie Corporate Governance Code
* **SAFEST** — Soundness, Accountability, Fairness, Ethics, Skills,
  Transparency (DNB-AI-beginselen)
* **FG** — Functionaris voor de Gegevensbescherming
* **DPA** — Data Processing Agreement / Verwerkersovereenkomst
* **TIA** — Transfer Impact Assessment
* **AVA** — Algemene Vergadering van Aandeelhouders

### Bijlage B — Coordinaten

* **FG Cyrenza** — meegedeeld in de DPA
* **Cyrenza-beveiligingsteam** — meegedeeld in het raamcontract
* **Noodprocedure (beveiligingsincident)** — 24/7-hotline meegedeeld
  in de DPA

---

## English Summary

This document is the Dutch Finance compliance narrative for Cyrenza,
the AI platform serving Dutch financial-services firms supervised by
AFM (Autoriteit Financiële Markten — conduct supervisor) and DNB (De
Nederlandsche Bank — prudential supervisor) under the Netherlands'
twin-peaks model — investment firms, asset managers, PE/VC funds,
M&A advisers, corporate-finance boutiques.

**Frameworks addressed:**

1. **Securities + investment-services law** — Wft (Wet op het
   financieel toezicht — Financial Supervision Act, 2007), notably
   Hoofdstuk 2.2 (licensing), Afdeling 4.3.7 (outsourcing), Afdeling
   5.4 (market abuse), Hoofdstuk 5.1 (prospectus), Hoofdstuk 5.5
   (takeovers); BGfo (conduct rules); Bpr (prudential rules); Bob
   (takeovers implementing decree)
2. **Market conduct** — MAR (EU 596/2014) + Wft Afdeling 5.4 national
   overlay; MiFID II + MiFIR; insider information; ad-hoc disclosure
   via Loket Financiële Markten; chinese walls; closed periods
3. **Outsourcing** — Wft Afdeling 4.3.7 + BGfo; DNB Goede Praktijken
   Uitbesteding; EBA Outsourcing Guidelines 2019/02; DORA (in force
   17 January 2025) for digital operational resilience
4. **AML** — Wwft (2008); FIU-Nederland reporting (Melding
   Ongebruikelijke Transactie — MOT); 5-year retention; Sanctiewet
   1977 for sanctions enforcement; UBO register access
5. **Takeovers** — Wft Hoofdstuk 5.5 + Bob; 30% mandatory bid (art.
   5:70 Wft); 95% squeeze-out (art. 2:359c BW); passivity rule (art.
   18 Bob); MCCG corporate governance code best practices
6. **AI Act compliance** — credit-scoring (Annex III §5(b)) + life-/
   health-insurance pricing (Annex III §5(c)) classified HIGH RISK;
   FRIA + human oversight + serious-incident documentation required
   for deployers; RDI as proposed national coordinating authority
7. **DNB SAFEST principles** — Soundness, Accountability, Fairness,
   Ethics, Skills, Transparency — Dutch supervisor's AI principles
   embedded in Cyrenza platform architecture
8. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO 27018:2019;
   BIO (Baseline Informatiebeveiliging Overheid) target Q4 2026
   (relevant for finance firms serving Dutch government); NEN 7510
   roadmap for entities with health-data components

**Netherlands-specific notes:**

* Twin-peaks model: AFM (conduct) + DNB (prudential) — both must be
  considered for outsourcing notifications and AI deployment
* DNB SAFEST principles (Soundness, Accountability, Fairness, Ethics,
  Skills, Transparency) are the dominant Dutch AI guidance for
  financial firms; embedded in Cyrenza's reviewer + provenance design
* DORA contractual provisions (Art. 30 — ICT third-party providers,
  subcontractor notification, audit rights, exit right) embedded in
  DPA from January 2025
* Amsterdam (`eu-west-1` AWS or `europe-west4` GCP Eemshaven) is
  default region for Dutch tenants; cross-border to US blocked by
  default; opt-in via tenant parameter
* RDI is the proposed national AI-Act coordinating authority; AFM +
  DNB are sector-specific authorities for AI in financial services

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Matter-level isolation + Information Barriers (Chinese walls) for
  conflict-of-interest management — critical for sell-side / buy-side /
  underwriter / researcher separation
* Default hosting in Amsterdam; EU-only by default
* Foundation model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to source

**Contractual representations:**

* Outsourcing agreement compliant with Wft Afdeling 4.3.7 + DNB Goede
  Praktijken
* Hosting commitment in chosen region; no transfer outside EU without
  explicit opt-in
* No reuse of tenant data for training (foundation models OR Cyrenza)
* DORA-compliant contract clauses for ICT-third-party-provider
  obligations
* Annual client right-to-audit + ad-hoc audit rights for AFM + DNB +
  ECB
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for breach of
  banking secrecy + personal data breaches

**Status:** DRAFT — outside Dutch financial-supervisory-law counsel
review pending. Verification checklist (15 items) provided in section
10.

**Date:** May 2026
