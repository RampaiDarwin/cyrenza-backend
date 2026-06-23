# Cyrenza — Compliance voor Nederlandse verzekeringsondernemingen

**Status:** CONCEPT (te verifiëren door Nederlandse verzekeringsadvocaat
gespecialiseerd in BW Boek 7 / Wft / Solvency II + AVG voorafgaand
aan distributie naar klanten)
**Datum:** mei 2026
**Toepassingsgebied:** Compliance van het Cyrenza-platform voor
Nederlandse verzekeringsondernemingen onder DNB- en AFM-toezicht —
schadeverzekeraars (composite + gespecialiseerd), levensverzekeraars,
zorgverzekeraars (basisverzekering valt onder Zorgverzekeringswet —
afzonderlijk regime), herverzekeraars, verzekeringstussenpersonen
(makelaars, gevolmachtigde agenten, hypotheekadviseurs),
pensioenuitvoerders
**Doelgroep:** CISO / FG (Functionaris Gegevensbescherming) /
Raad van Bestuur / Compliance Officer van het cliëntkantoor; interne
jurist die AI-oplossingen beoordeelt; externe accountant; DNB/AFM
toezichthouder

---

## 1. Samenvatting

Dit document beschrijft de compliance-positie van Cyrenza ten aanzien
van de regelgevende en professionele eisen die van toepassing zijn op
Nederlandse verzekeringsondernemingen wanneer zij een AI-platform
gebruiken voor de productie van hun verzekeringsdeliverables.

Cyrenza biedt een SaaS-platform voor generatieve AI met
sectorspecialisatie (juridisch, financieel, verzekeringen,
commercieel vastgoed, residentieel vastgoed, consultancy,
marketing, bedrijfsvoering) met meer dan 187 gespecialiseerde agents.

**Regelgevende en professionele referentiekaders:**

1. **BW Boek 7 Titel 17 (artt. 7:925-7:986 BW)** — Nederlands
   verzekeringscontractenrecht (gerecodificeerd 2006)
2. **Wet op het financieel toezicht (Wft)** — Hoofdstuk 3 voor
   verzekeringstoezicht (Solvency II implementatie)
3. **Besluit prudentiële regels Wft (Bpr Wft)** — uitvoeringsregels
   voor prudentieel toezicht
4. **Besluit Gedragstoezicht financiële ondernemingen Wft (BGfo)**
   — uitvoeringsregels voor gedragstoezicht
5. **Wet toekomst pensioenen 2023 (Wtp)** — fundamentele
   pensioenhervorming (zeer impactvol voor levens- en pensioen-
   verzekeraars)
6. **Pensioenwet (Pw)** — voor pensioenuitvoerders + IBP's
7. **Zorgverzekeringswet (Zvw)** — voor zorgverzekeraars
   (afzonderlijk regime; supervisie door DNB + NZa)
8. **Gedelegeerde Verordening (EU) 2015/35 (Solvency II)** — direct
   van toepassing
9. **Wet ter voorkoming van witwassen en financieren van terrorisme
   (Wwft)** — voor AML-verplichtingen van verzekeraars
10. **AVG + Uitvoeringswet AVG** — zie NL Legal Compliance pack
11. **Verordening (EU) 2024/1689 (AI-Verordening)** — zie NL Legal
    + Bijlage III §5(c) HOOG RISICO voor risico-inschatting en
    prijsstelling in levens- en zorgverzekering
12. **DORA (Verordening (EU) 2022/2554)** — van toepassing sinds
    17 januari 2025
13. **Verbond van Verzekeraars** — sectorvereniging; standaard
    voorwaarden (Algemene Verzekeringsvoorwaarden) en best practices
14. **Klachteninstituut Financiële Dienstverlening (Kifid)** — ADR
    voor retail financiële dienstverlening

---

## 2. Toezichtkader (DNB + AFM + Wft + Solvency II)

### 2.1 Tweekoppige supervisiestructuur — DNB + AFM

Nederland past een **twin-peaks toezichtstructuur** toe waarbij
prudentieel en gedragstoezicht zijn gescheiden:

* **De Nederlandsche Bank (DNB)** — prudentieel toezicht
  (kapitaaltoereikendheid, risicomanagement, governance,
  Solvency II, ORSA, herstel- en resolutieplanning)
* **Autoriteit Financiële Markten (AFM)** — gedragstoezicht
  (zorgplicht, Treating Customers Fairly equivalent,
  productontwikkelingsprocessen, distributie, transparantie)

Deze splitsing is uniek in Europa (afgezien van het Verenigd
Koninkrijk dat een vergelijkbare PRA/FCA structuur heeft).

Toezichtsdomein DNB voor verzekeringen:
* Levensverzekeraars
* Schadeverzekeraars
* Zorgverzekeraars (in coordinatie met de NZa — Nederlandse
  Zorgautoriteit)
* Herverzekeraars
* Onderlinge waarborgmaatschappijen
* Pensioenfondsen (in een afzonderlijk pensioenwet-kader)
* Verzekeringsholdings

Toezichtsdomein AFM voor verzekeringen:
* Verzekeringsproducten (manufacturer + distributor)
* Verzekeringstussenpersonen (Wft Hoofdstuk 4)
* IDD-implementatie + zorgplichtnormen
* Productontwikkelings- en governance-eisen (POG)

### 2.2 Solvency II implementatie in Nederland

Solvency II is sinds 1 januari 2016 in Nederland van kracht
(geïmplementeerd via aanpassing van de Wft en het Bpr Wft).

**3-pijler architectuur:**

* **Pijler 1 — Kwantitatieve eisen** — Solvency Capital Requirement
  (SCR) + Minimum Capital Requirement (MCR); Best-Estimate
  Liabilities (BEL) + Risk Margin (RM); kwalificatie van eigen
  vermogen in tiers (Tier 1 / 2 / 3)
* **Pijler 2 — Bestuur + ORSA** — Eigen Risk and Solvency Assessment;
  sleutelfuncties (risicomanagement, compliance, internal audit,
  actuariële functie)
* **Pijler 3 — Rapportage** — Solvency and Financial Condition
  Report (SFCR); Regular Supervisory Report (RSR); Quantitative
  Reporting Templates (QRTs)

**Intern model vs. standaardformule:**
Verzekeringsondernemingen kunnen DNB-toestemming aanvragen voor
het gebruik van een intern model voor de berekening van de SCR in
plaats van de standaardformule (kostbaarder maar risico-gevoeliger).

**Lopende hervorming — Solvency II Review 2024-2026:**
De Europese hervorming (toepasbaar 2026/2027) introduceert:
* Verlaging van de Risk Margin
* Aanpassingen aan de Volatility Adjustment + Matching Adjustment
* Versterking van het proportionaliteitsbeginsel voor kleinere en
  middelgrote verzekeraars

### 2.3 Impact op de inzet van Cyrenza

Cyrenza is ontworpen als een AI-platform ter ondersteuning van de
productie van professionele deliverables door verzekeringsonder-
nemingen, zonder hun regelgevende of professionele verantwoordelijkheid
te vervangen.

**Essentiële prudentiële overwegingen:**

1. **Uitbesteding in de zin van art. 3:18 Wft + Bpr Wft** — het
   gebruik van Cyrenza kan worden gekwalificeerd als uitbesteding
   van kritische / belangrijke functies. DNB Beleidsregel
   uitbesteding + EIOPA Guidelines on outsourcing to cloud service
   providers — direct van toepassing.
   * Vereiste beoordeling: vormt het Cyrenza-gebruik «uitbesteding
     van kritische / belangrijke functie» (vereiste voor DNB-melding
     + auditrechten)?
   * Cyrenza biedt standaard DPA en contractuele clausules conform
     DNB-eisen + EIOPA Guidelines

2. **Register van uitbestedingen** — conform de prudentiële eisen
   moeten kritische uitbestedingen in een centraal register worden
   gedocumenteerd. Cyrenza biedt sjabloon voor registerinvoer.

3. **DNB Beleidsregel inzake informatiebeveiliging** — relevante
   IT-governance-eisen voor verzekeraars:
   * IT-strategie en IT-governance
   * Informatiebeveiliging (cybersecurity)
   * Datamanagement en datakwaliteit
   * Applicatieontwikkeling
   * IT-operations en business continuity
   * Uitbestedingen (in het bijzonder cloud)

4. **DORA-compliance (sinds januari 2025)** — DORA is van toepassing
   op verzekeringsondernemingen met meer dan €500M premies en op
   verzekeringstussenpersonen boven bepaalde drempels. De Cyrenza-
   DPA's bevatten DORA-conforme contractuele clausules (art. 30
   DORA voor ICT-derde partij-aanbieders, kennisgeving van
   subcontractanten, auditrechten, exit-recht).

5. **Vertrouwelijkheid + verzekeringsgeheim (art. 1:89 Wft +
   beroepsmatige geheimhoudingsverplichtingen)** — verzekerings-
   ondernemingen en tussenpersonen zijn onderworpen aan
   geheimhoudingsverplichtingen ten aanzien van verzekeringnemers
   en risico-informatie. Cyrenza-mechanismen ondersteunen de
   naleving.

### 2.4 DNB- en AFM-verwachtingen ten aanzien van AI in de
verzekeringssector

* **DNB Visie op AI in de financiële sector (2019, geactualiseerd
  2023)** — relevante uitgangspunten voor AI-toepassingen
* **AFM Position Paper Algoritmen + AI bij verzekeraars** —
  toezichtsverwachtingen op gedragsgebied
* **EIOPA Guidelines on AI Governance in the Insurance Sector** —
  in voorbereiding; consultatie loopt
* **Verbond van Verzekeraars Position Paper AI** — sector-zelf-
  verbintenis en best practices

Cyrenza ondersteunt:
* **Modelrisicomanagement** — provenance-markers (PROV), reviewer
  agents, confidence-indicatoren, audit logs
* **Verklaarbaarheid** — alle stellingen worden teruggevoerd op de
  bron; kritisch voor verzekeringsspecifieke toepassingen zoals
  underwriting en schadebeoordeling
* **Menselijke toezicht** — geen volledig geautomatiseerde
  beslissingen over verzekeringsuitkeringen of acceptatiebeslissingen
  zonder actuariële validatie

---

## 3. BW Boek 7 Titel 17 — Verzekeringscontractenrecht

### 3.1 Recodificatie 2006

In 2006 is het Nederlandse verzekeringscontractenrecht
gerecodificeerd en opgenomen in **Boek 7 Titel 17 BW (artikelen
7:925 - 7:986 BW)**, ter vervanging van het oude Wetboek van
Koophandel-regime (1838).

**Essentiële artikelen:**

* **Art. 7:925 BW — Definitie van verzekeringsovereenkomst**
* **Art. 7:928 BW — Mededelingsplicht** — verzekeringnemer is
  verplicht alle relevante feiten mede te delen die hij weet of
  behoort te weten ; verzekeraar mag slechts verlangen wat
  redelijkerwijs van een gemiddelde verzekeringnemer wordt verwacht
* **Art. 7:929 BW — Niet-nakoming mededelingsplicht** —
  proportionele remedies; vergelijkbaar met de UK Insurance Act
  2015 hervormingen ; verzekeraar gebonden aan dat wat hij zou
  hebben gedaan met juiste informatie
* **Art. 7:930 BW — Opzettelijke misleiding** — recht tot
  vernietiging
* **Art. 7:931 BW — Bewijslast voor verzekeraar** dat hij zonder
  juiste informatie de overeenkomst niet of anders zou hebben
  gesloten
* **Art. 7:932 BW — Sanctieregeling** voor consumenten — beperkt
  tot causale relatie tussen misleiding en risico
* **Art. 7:941 BW — Plicht melding sinistre + medewerking** —
  bewijslast verschuift; redelijke termijn voor verzekeraar voor
  onderzoek
* **Art. 7:942 BW — Verjaring** — 3 jaar vanaf bekendheid met
  vordering tegen verzekeraar (specifiek korter dan algemene
  burgerlijke verjaring van 5 jaar)
* **Art. 7:962 BW — Subrogatie** door verzekeraar
* **Art. 7:954 BW — Directe vordering** van benadeelde tegen
  aansprakelijkheidsverzekeraar — ruimer dan in sommige andere
  rechtsstelsels

### 3.2 Verjaring — art. 7:942 BW

**Specifieke verzekeringsverjaring:**

Art. 7:942 BW kent een **3-jaarstermijn** voor vorderingen tegen
de verzekeraar, te rekenen vanaf de dag waarop de schuldeiser
bekend is geworden zowel met de opeisbaarheid van de uitkering als
met de aansprakelijkheid van de verzekeraar.

* Korter dan algemene burgerlijke verjaring van 5 jaar (art. 3:310
  BW)
* Maar langer dan Frankrijk's L.114-1 C. ass. tweejaarstermijn
* Stuiting via schriftelijke aanmaning of erkenning
* Verjaring schorst tijdens onderhandelingen met verzekeraar (HR
  18 september 2015, NJ 2015/389)

### 3.3 Impact op Cyrenza

Voor de productie van deliverables met betrekking tot Nederlandse
verzekeringsovereenkomsten houdt Cyrenza rekening met:
* De reviewer agent `system-reviewer-insurance` (met NL-specifieke
  controles) verifieert de juiste toepassing van BW Boek 7 Titel 17
* Templates voor polissen en algemene voorwaarden houden rekening
  met BW Boek 7 Titel 17 vereisten
* Precontractuele informatie wordt in het Nederlands gegenereerd
  voor Nederlandse consumenten

---

## 4. Wft Hoofdstuk 3 — Solvency II implementatie

### 4.1 Specifieke structuur

De implementatie van Solvency II via de Wft bevat enkele Nederlandse
specificiteiten:

* **Hoofdstuk 3 Wft** — prudentieel toezicht op verzekeraars
* **Afdeling 3.6 Wft + Bpr Wft** — Solvency II framework
* **Art. 3:8 Wft** — vergunningplicht
* **Art. 3:18 Wft** — uitbesteding
* **Art. 3:73 ss. Wft** — kapitaaleisen + Solvency II
* **Art. 3:135 ss. Wft** — solvabiliteit + aanvullende
  prudentiële eisen

### 4.2 DNB Beleidsregels en Position Papers

* **DNB Beleidsregel inzake Solvabiliteit II Verzekeraars**
* **DNB Beleidsregel uitbesteding van werkzaamheden door
  verzekeraars**
* **DNB Position Paper inzake AI** — toezichtsverwachtingen
* **DNB Beleidsregel Geschiktheid + Betrouwbaarheid** — voor
  bestuurders en sleutelfunctionarissen
* **DNB Toezichtsthema's** (jaarlijks gecommuniceerd)

---

## 5. Schade-afwikkeling + redelijke termijn

### 5.1 Algemene kader

Het Nederlandse systeem kent geen wettelijke standaardtermijnen
voor schade-afwikkeling vergelijkbaar met de Italiaanse art. 145
CAP-termijnen. Het kader combineert:

* **Art. 7:941 BW** — verzekeraar moet binnen redelijke termijn
  onderzoeken en beslissen
* **Wettelijke rente (art. 6:119 BW)** — bij vertraagde betaling
  (huidige tarieven gebaseerd op ECB rate + opslag)
* **AFM gedragstoezicht** — verwachting van zorgvuldige en
  tijdige schade-afhandeling onder zorgplichtnormen
* **Verbond van Verzekeraars Bedrijfsregelingen** — sectorale
  zelfregulering voor specifieke schadetypen
* **Geen US-style bad-faith damages framework** — geen punitive
  damages in Nederlandse aansprakelijkheidsrecht

### 5.2 Klachteninstituut Financiële Dienstverlening (Kifid)

Het **Kifid** is het centrale ADR-instituut voor klachten over
financiële diensten in Nederland, opgericht in 2007. Voor de
verzekeringssector:

* Toegankelijk voor consumenten en kleine ondernemingen (op
  voorwaarde dat de klacht binnen drempels valt)
* **Bindend advies** voor aangesloten verzekeraars (vrijwel alle
  Nederlandse verzekeraars zijn aangesloten)
* Gratis voor consumenten
* Specialisten per sector (verzekeringen, hypotheken, beleggingen,
  pensioenen)
* Beroepscommissie als appel-instantie

### 5.3 AFM enforcement bij gedragstekortkomingen

De AFM oefent gedragstoezicht uit met aanzienlijke handhavings-
bevoegdheden:
* Boetes (tot €5M per overtreding voor categorie 3 overtredingen)
* Aanwijzingen + last onder dwangsom
* Publicatie van handhavingsmaatregelen
* Wanneer de AFM ernstige zorgen heeft over zorgplicht-
  schendingen, kan dit leiden tot integriteitsmaatregelen
  (geschiktheidstoetsen)

### 5.4 Cyrenza en schade-afwikkeling

Cyrenza ondersteunt compliance met schade-afwikkelings-workflows:
* De reviewer agent verifieert naleving van art. 7:941 BW redelijke
  termijn en zorgplichtnormen AFM
* Templates voor afwijzingsbrieven houden rekening met
  motiveringsverplichtingen en consumentenbescherming
* Audit logs documenteren de schadehistorie

---

## 6. Pensioenhervorming — Wet toekomst pensioenen 2023

### 6.1 Fundamentele hervorming

De **Wet toekomst pensioenen (Wtp)** trad in werking op 1 juli 2023
en heeft het Nederlandse pensioenstelsel fundamenteel hervormd.
Dit is **een van de grootste herzieningen in de Nederlandse
verzekeringssector in decennia** en is bijzonder impactvol voor
levens- en pensioenverzekeraars.

**Hoofdpunten van de hervorming:**

* **Overgang van Defined Benefit naar Defined Contribution** —
  alle nieuwe pensioenregelingen moeten DC-karakter hebben (vlakke
  premie-structuren); bestaande rechten transitioneren
* **Solidariteitspensioen vs. Flexibel pensioen** — twee
  hoofdvarianten van DC-regelingen
* **Transitieplicht** — alle pensioenuitvoerders en werkgevers
  moeten transitiestappen vóór 1 januari 2028 voltooien
* **Vermogenspositie wordt zichtbaarder** — individuele verwerving
  van rechten ipv collectieve pot
* **Risicodeling blijft centraal** — maar in nieuwe vormen
* **Communicatieverplichtingen verzwaard** — naar deelnemers

### 6.2 Impact op verzekeraars

Voor levens- en pensioenverzekeraars (NN Group, ASR, Achmea,
Athora — voorheen Vivat) heeft de Wtp aanzienlijke gevolgen:
* Productontwikkeling — nieuwe DC-producten
* Bestaande contracten herzien (ondersteuning werkgevers bij
  transitie)
* IT-systemen aanpassen (deelnemerscommunicatie + administratie)
* Asset-allocatie heroverwegen voor langlopende verplichtingen
* Solvency II SCR-impact van transitie

### 6.3 Cyrenza en pensioenproducten

De Cyrenza reviewer agent past Wtp-overwegingen toe bij analyses
of communicaties betreffende pensioenproducten:
* Verificatie van transitie-conformiteit voor bestaande regelingen
* Differentiatie tussen solidariteits- en flexibele pensioen-
  regelingen
* Communicatie-templates aangepast aan Wtp-eisen

---

## 7. Wwft voor de verzekeringssector

### 7.1 Toepassingsgebied

Verzekeringsondernemingen zijn **meldplichtige instellingen** in
de zin van de **Wet ter voorkoming van witwassen en financieren
van terrorisme (Wwft)** voor:
* Levensverzekeringen met spaarcomponent
* Pensioenproducten (waar van toepassing)
* Kapitalisatieproducten
* Bepaalde lijfrenteproducten

Schadeverzekeraars (P&C only) zijn over het algemeen geen Wwft-
verplichten.

### 7.2 Cliëntenonderzoek-verplichtingen

* Identificatie van de cliënt (KYC)
* Risicogebaseerde benadering
* Verscherpt cliëntenonderzoek voor hoog-risicotransacties
* Meldingsplicht ongebruikelijke transacties aan FIU-Nederland
* Bewaarplicht 5 jaar

### 7.3 Cyrenza-bijdrage

Cyrenza ondersteunt Wwft-compliance van verzekeraars via
gestructureerde KYC-workflows, risicobeoordeling en sanctiefiltering.
De melding van ongebruikelijke transacties aan FIU-Nederland blijft
de verantwoordelijkheid van de aangewezen Wwft-functionaris van de
verzekeraar.

### 7.4 Bewaarplicht

Conform de Wwft: 5 jaar bewaarplicht voor KYC-documenten na
beëindiging van de relatie.

---

## 8. AI-Verordening — Specificiteit verzekeringssector

### 8.1 Toepassing op verzekeringsondernemingen

EU AI-Verordening 2024/1689 — afhankelijk van het toepassingsgebied:

* **Hoog-risico toepassing (Bijlage III §5(c))** — AI-systemen voor
  risicobeoordeling en prijsstelling in levens- en zorgverzekering:
  **HOOG RISICO**
* Schadeverzekering-toepassingen (P&C-tarifering) zijn in de regel
  NIET als hoog-risico geclassificeerd (behalve wanneer zij zich
  uitstrekken tot zorgverzekering-tarifering)

Voor de inzet van Cyrenza in de verzekeringssector:
* **Cyrenza is GPAI-integrator (art. 25)** — geen eigen hoog-risico
  classificatie
* **De gebruiker (deployer) van Cyrenza** voor levens- /
  zorgverzekering-tarifering kan hoog-risico classificatie krijgen
  — aanvullende verplichtingen:
  * Grondrechten-effectbeoordeling (FRIA, art. 27)
  * Menselijke toezicht (art. 14)
  * Documentatie van ernstige incidenten (art. 73)
  * Actuariële validatie van de modellen

### 8.2 DNB en AFM als nationale AI-Verordening autoriteiten voor
verzekeringsondernemingen

* DNB en AFM coördineren met de aangewezen nationale AI-Verordening
  autoriteit (in voorbereiding) en de AP (Autoriteit Persoonsgegevens)
* Specifieke DNB- en AFM-verwachtingen worden ontwikkeld via
  beleidsregels en consultaties (in lijn met bestaande Solvency II
  + zorgplicht-eisen)

---

## 9. Datalokalisatie + hosting

### 9.1 Beschikbare regio's voor Nederlandse verzekeraars

* **Amsterdam / Eindhoven** — geen specifieke lokale GCP-regio;
  `eu-west-4` in voorbereiding
* **Frankfurt** — `eu-central-1` (huidige standaard voor
  Nederlandse klanten)
* **Parijs** — `eu-west-3` (optie)
* **Dublin** — `eu-west-1` (optie)

### 9.2 Gegevensoverdracht buiten de EU

Standaard geen gegevensoverdracht buiten de EU. Tenant opt-in
mogelijk voor AI-inferentie bij internationale modelaanbieders.
Volledige Schrems II compliance.

### 9.3 Verzekeringsspecifieke gegevenscategorieën

Verzekeringsondernemingen verwerken bijzondere categorieën
persoonsgegevens (art. 9 AVG):
* Gezondheidsgegevens (levens-, zorg-, arbeidsongeschiktheids-)
* Genetische / biometrische gegevens (zeldzaam in Nederlandse
  verzekeraars)
* Strafrechtelijke veroordelingen (risicobeoordeling)

Cyrenza-klanten moeten passende rechtsgrondslagen waarborgen
(art. 9 AVG, beroepsgeheim verzekeringen, AP-vergunning waar
van toepassing).

---

## 10. Certificeringen + audits

* **SOC 2 Type II** — jaarlijkse audit; rapport beschikbaar onder
  NDA
* **ISO 27001:2022** — geldig
* **ISO 27018:2019** — geldig
* **NEN 7510** (Nederlandse norm informatiebeveiliging in de
  zorg) — relevant voor zorgverzekeraars (Zvw); in evaluatie
* **BIO (Baseline Informatiebeveiliging Overheid)** — voor
  publieke sector klanten relevant; conformiteit mogelijk
* **DORA-compliance** (Verordening (EU) 2022/2554, vanaf januari
  2025)
* **EIOPA Guidelines on outsourcing** — conformiteit gedocumenteerd

---

## 11. Contractuele bepalingen

In de Master Service Agreement (MSA) voor Nederlandse verzekeraars:

1. **Uitbestedingsovereenkomst in de zin van art. 3:18 Wft + Bpr
   Wft** — als het Cyrenza-gebruik een uitbesteding van kritische
   / belangrijke functies vormt:
   * Ondersteuning DNB-meldingsplicht
   * Auditrechten DNB + AFM
   * Subcontractant-kennisgeving
   * Escalatie- en business continuity-procedures
2. **Auditrechten** — jaarlijks door cliënt + ad-hoc bij gegronde
   aanleiding
3. **Datalocatie** — Frankfurt of EU als standaard;
   contractueel bindend
4. **DORA-conforme contractbestanddelen** (voor DORA-plichtige
   verzekeraars)
5. **Beëindigingsrechten** + **Dataportabiliteit** + **Overdracht**
6. **Verzekering** — beroepsaansprakelijkheid + cyber + datalekken
   met marktconforme limieten

---

## 12. Verificatielijst voor externe verzekeringsadvocaat

| # | Verificatiepunt | Status |
|---|---|---|
| 1 | Juistheid van verwijzingen naar BW Boek 7 Titel 17 + Wft | Te verifiëren |
| 2 | Conformiteit met verjaringstermijn art. 7:942 BW (3 jaar) | Te verifiëren |
| 3 | Coherentie met DNB Beleidsregel uitbesteding + EIOPA Guidelines | Te verifiëren |
| 4 | Adequaatheid van uitbestedingsovereenkomst-bepalingen (art. 3:18 Wft) | Te verifiëren |
| 5 | DORA contractuele compliance (sinds januari 2025; afhankelijk van verzekeraar-grootte) | Te verifiëren |
| 6 | Juistheid van Wwft-drempels voor verzekeraars | Te verifiëren |
| 7 | Adequaatheid van AI-Verordening compliance (hoog-risico classificatie Bijlage III §5(c)) | Te verifiëren |
| 8 | Coherentie met DNB- en AFM-positie inzake AI en toekomstige EIOPA Guidelines | Te verifiëren |
| 9 | Adequaatheid van vertrouwelijkheidsbepalingen (verzekeringsgeheim) | Te verifiëren |
| 10 | Toepassing AFM zorgplichtnormen + Kifid ADR-compliance | Te verifiëren |
| 11 | Wtp-conformiteit voor pensioenproducten (hervorming 2023) | Te verifiëren |
| 12 | Conformiteit van certificeringen (NEN 7510 voor zorg + BIO indien overheidsklanten) | Te verifiëren |
| 13 | Validatie van MSA contractuele bepalingen | Te verifiëren |
| 14 | Adequaatheid reversibility-procedures (30 dagen verwijdering) | Te verifiëren |
| 15 | Adequaatheid behandeling gezondheidsgegevens (art. 9 AVG + zorgsector + NEN 7510) | Te verifiëren |

---

## 13. Bijlagen

### Bijlage A — Begrippenlijst

* **DNB** — De Nederlandsche Bank (prudentieel toezicht)
* **AFM** — Autoriteit Financiële Markten (gedragstoezicht)
* **NZa** — Nederlandse Zorgautoriteit (zorgverzekeringstoezicht)
* **AP** — Autoriteit Persoonsgegevens
* **Wft** — Wet op het financieel toezicht
* **Bpr Wft** — Besluit prudentiële regels Wft
* **BGfo** — Besluit Gedragstoezicht financiële ondernemingen Wft
* **BW** — Burgerlijk Wetboek
* **Wtp** — Wet toekomst pensioenen 2023
* **Pw** — Pensioenwet
* **Zvw** — Zorgverzekeringswet
* **Wwft** — Wet ter voorkoming van witwassen en financieren van
  terrorisme
* **Kifid** — Klachteninstituut Financiële Dienstverlening
* **EIOPA** — European Insurance and Occupational Pensions Authority
* **DORA** — Digital Operational Resilience Act (Verordening (EU)
  2022/2554)
* **Verbond** — Verbond van Verzekeraars (sectorvereniging)
* **IDD** — Insurance Distribution Directive; geïmplementeerd via
  Wft Hoofdstuk 4
* **FIU-Nederland** — Financial Intelligence Unit Nederland
* **FG** — Functionaris Gegevensbescherming (DPO)
* **DPA** — Data Processing Agreement / Verwerkersovereenkomst
* **TIA** — Transfer Impact Assessment
* **NEN 7510** — Nederlandse norm informatiebeveiliging in de zorg
* **BIO** — Baseline Informatiebeveiliging Overheid
* **POG** — Product Oversight and Governance
* **SCR / MCR** — Solvency Capital Requirement / Minimum Capital
  Requirement
* **HR** — Hoge Raad der Nederlanden

### Bijlage B — Contacten

* **FG Cyrenza** — gecommuniceerd in DPA
* **Cyrenza-beveiligingsteam** — gecommuniceerd in raamovereenkomst
* **Noodprocedures (beveiligingsincident)** — 24/7 hotline
  gecommuniceerd in DPA

---

## English Summary

This document is the Dutch Insurance compliance narrative for
Cyrenza, the AI platform serving Dutch insurance firms supervised
by DNB (prudential) and AFM (conduct) — life + non-life insurers,
health insurers (Zorgverzekeringswet), reinsurers, pension
providers (under separate Pensioenwet regime), insurance
intermediaries (makelaars, gevolmachtigde agenten,
hypotheekadviseurs).

**Frameworks addressed:**

1. **Insurance contract law** — BW Boek 7 Titel 17 (arts.
   7:925-7:986 BW, recodified 2006); residual provisions of
   pre-2006 Wetboek van Koophandel for grandfathered contracts
2. **Insurance supervision** — Twin-peaks structure: DNB (De
   Nederlandsche Bank) prudential + AFM (Autoriteit Financiële
   Markten) conduct; Solvency II implementation via Wft
   Hoofdstuk 3; Bpr Wft + BGfo as implementing decrees;
   3-pillar Solvency II framework; 2026/2027 Solvency II Reform
   anticipated
3. **Outsourcing** — art. 3:18 Wft + Bpr Wft + DNB Beleidsregel;
   EIOPA Guidelines on outsourcing to cloud service providers
4. **DORA** — applicable from January 2025 to insurance firms
   over €500M premiums + intermediaries above thresholds
5. **AML/CFT** — Wwft for life insurers, capitalisation, retirement
   products (NOT for non-life-only); 5-year retention; FIU-Nederland
   reporting
6. **AI Act compliance** — life-/health-insurance pricing (Annex
   III §5(c)) classified HIGH RISK; FRIA + human oversight +
   actuarial validation required for deployers
7. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO
   27018:2019; NEN 7510 (Dutch healthcare information security
   standard) under evaluation for health-insurer relevance; BIO
   (Baseline Informatiebeveiliging Overheid) for public sector
   clients

**Netherlands-specific notes:**

* **Twin-peaks supervision** — DNB and AFM separation of
  prudential and conduct supervision; unique in continental
  Europe; Cyrenza outsourcing arrangements address both regulators
* **BW Boek 7 Title 17 (2006 recodification)** — modernised Dutch
  insurance contract law; art. 7:929 BW proportionate remedies
  for misrepresentation analogous to UK Insurance Act 2015
  reforms
* **Article 7:942 BW — 3-year prescription** for claims against
  insurer (specific shorter than general 5-year civil
  prescription, but longer than France's 2-year)
* **Article 7:954 BW — direct action** of injured third party
  against liability insurer — relatively broad framework
* **Wet toekomst pensioenen 2023 (Wtp) — major pension reform** —
  fundamental shift from DB to DC for new schemes; transition
  deadline 1 January 2028; very impactful for life and pension
  insurers (NN Group, ASR, Achmea, Athora)
* **Zorgverzekeringswet (Zvw)** — separate health-insurance
  regime with NZa co-supervision; basisverzekering distinct from
  general supplementary health insurance
* **Kifid (Klachteninstituut Financiële Dienstverlening)** —
  central financial-services ADR; binding for participating
  insurers (virtually all Dutch insurers participate)
* **No US-style bad-faith damages framework**; art. 6:119 BW
  wettelijke rente for delayed payment + AFM zorgplicht
  enforcement
* **DNB classifies Cyrenza usage as outsourcing under art. 3:18
  Wft**; contractual provisions support DNB notification + audit
  rights + subprocessor notification + exit strategy
* **DORA contractual provisions (Art. 30) embedded in DPA from
  January 2025** (for DORA-applicable insurers)
* **Special category data (health, biometric)** handled per
  Art. 9 GDPR + Uitvoeringswet AVG + NEN 7510 for healthcare
* **Pension-fund regime** (Pensioenwet) is separate from
  insurance regime; Cyrenza distinguishes between pension
  providers and insurance carriers

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Matter-level isolation + ethical walls for sensitive case
  management
* Default hosting in `eu-central-1` (Frankfurt); EU-only by
  default
* Foundation model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to
  source

**Contractual representations:**

* Outsourcing agreement compliant with art. 3:18 Wft + DNB
  Beleidsregel + EIOPA Guidelines
* Hosting commitment in chosen region; no transfer outside EU
  without explicit opt-in
* No reuse of tenant data for training (foundation models OR
  Cyrenza)
* DORA-compliant contract clauses for ICT-third-party-provider
  obligations (DORA-applicable insurers)
* Annual client right-to-audit + ad-hoc audit rights for DNB and
  AFM
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for breach of
  insurance secrecy + personal data breaches

**Status:** DRAFT — outside Dutch insurance-law counsel review
pending. Verification checklist (15 items) provided in section 12.

**Date:** May 2026
