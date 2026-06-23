# Cyrenza — Naleving van eisen voor Nederlandse advocatenkantoren

**Status:** CONCEPT (te valideren door een Nederlandse advocaat
gespecialiseerd in digitaal recht + beroepsethiek voordat het wordt
verspreid onder cliënten)
**Datum concept:** Mei 2026
**Bereik:** Naleving van het Cyrenza-platform voor Nederlandse
advocatenkantoren ingeschreven bij de Nederlandse Orde van Advocaten
(NOvA) + lokale Ordes
**Doelgroep:** CISO / FG (DPO) / Deken van het kantoor / Compliance
Officer; bedrijfsjurist verantwoordelijk voor de evaluatie van AI-
oplossingen; externe auditor

---

## 1. Samenvatting

Dit document beschrijft de compliance-positie van Cyrenza ten opzichte
van regelgeving en beroepsethische eisen die gelden voor Nederlandse
advocatenkantoren bij gebruik van een AI-platform voor de productie van
juridische diensten aan hun cliënten.

Cyrenza biedt een SaaS-platform voor generatieve AI gespecialiseerd per
verticaal (juridisch, financieel, commercieel + residentieel onroerend
goed, verzekeringen, advies, marketing, operations) met 187+
gespecialiseerde agenten.

**Regelgevings- en beroepsethische kaders van toepassing:**

1. **Advocatenwet (Aw)** — Wet van 23 juni 1952, houdende regelen
   betreffende advocaten en procureurs
2. **Verordening op de advocatuur (Voda)** — vastgesteld door het
   College van Afgevaardigden NOvA, regelt nadere verplichtingen
3. **Gedragsregels advocatuur** — vastgesteld door het College van
   Afgevaardigden NOvA, beschrijft gedragsnormen
4. **Verordening (EU) 2016/679 (AVG/GDPR)**
5. **Uitvoeringswet Algemene verordening gegevensbescherming (UAVG)** —
   Nederlandse implementatie
6. **Wet ter voorkoming van witwassen en financieren van terrorisme
   (Wwft)** + onderliggende regelgeving
7. **Verordening (EU) 2024/1689 (AI Act)**
8. **Wetboek van Strafrecht — esp. art. 272** (geheimhoudingsplicht)
9. **Wet bescherming bedrijfsgeheimen (Wbb)**
10. **Beleidsregels en richtlijnen van AP (Autoriteit
    Persoonsgegevens)** + NOvA

---

## 2. Beroepsethisch kader (Aw + Voda + Gedragsregels)

### 2.1 Kernwaarden van de advocatuur

Volgens **art. 10a Advocatenwet** wordt de Nederlandse advocatuur
geleid door vijf kernwaarden:

* **Onafhankelijkheid** — onafhankelijk van financiële, persoonlijke,
  zakelijke of andere belangen
* **Partijdigheid** — toegewijd aan de belangen van de cliënt binnen
  de grenzen van de wet
* **Deskundigheid** — vakbekwaam, voortdurend bijgeschoold
* **Integriteit** — eerlijk, betrouwbaar
* **Vertrouwelijkheid** — strikte geheimhoudingsplicht

Cyrenza is ontworpen om deze kernwaarden te respecteren: het platform
biedt hulpmiddelen voor besluitvorming en contentproductie, zonder de
beroepsmatige beoordeling van de advocaat te vervangen. Diensten die
met behulp van Cyrenza worden geproduceerd, zijn werk van de advocaat,
die de volledige beroepsverantwoordelijkheid draagt.

### 2.2 Geheimhoudingsplicht

**Art. 11a Advocatenwet** + **Gedragsregel 3** + **Voda art. 6.3**
verplichten advocaten tot strikte geheimhouding. Dekt:

* Identiteit van de cliënt
* Inhoud van de mandaten
* Correspondentie (behalve uitdrukkelijk niet-vertrouwelijke)
* Toevertrouwde documenten
* Aantekeningen van besprekingen
* Alle elementen waarvan de advocaat in de uitoefening van zijn
  beroep kennis krijgt

**Strafrechtelijke sanctie:** **Art. 272 Wetboek van Strafrecht**
sanctioneert met **gevangenisstraf tot een jaar of geldboete** de
opzettelijke schending van het beroepsgeheim. Hogere tuchtrechtelijke
sancties zijn mogelijk via Hof van Discipline.

**Verschoningsrecht (art. 218 Sv + art. 165 Rv)** — fundamenteel recht
om te weigeren te getuigen over informatie verkregen in beroepsmatige
hoedanigheid; ook ten opzichte van fiscale/strafrechtelijke
autoriteiten.

**Gevolgen voor het gebruik van Cyrenza:**

1. **Hosting van data in een rechtsgebied dat de geheimhoudingsplicht
   respecteert** — Cyrenza biedt hosting in Nederland (regio
   `eu-west-3` Amsterdam — in evaluatie; momenteel `eu-west-1`
   Dublin als default), Frankrijk (`eu-west-3` Parijs), Duitsland
   (`eu-central-1` Frankfurt), of Ierland (`eu-west-1` Dublin),
   waarbij rechtsgebieden vermeden worden die onverenigbaar zijn met
   het Nederlandse beroepsgeheim.

2. **Strikte isolatie tussen kantoren (multi-tenancy)** — gegevens
   van een kantoor zijn nooit toegankelijk voor een ander
   cliëntkantoor van Cyrenza. Technische beveiliging: Row-Level
   Security PostgreSQL + Weaviate per-tenant isolatie + per-tenant
   encryptie.

3. **Isolatie per zaak (matter-level isolation)** — binnen hetzelfde
   kantoor maakt Cyrenza isolatie per cliëntzaak mogelijk, waardoor
   ethische muren (Chinese walls / scheidingsmuren) voor
   belangenconflicten kunnen worden geïmplementeerd.

4. **Geen gebruik van cliëntdata voor modeltraining** — gegevens
   verwerkt door Cyrenza voor een cliëntkantoor worden NOOIT gebruikt
   om foundation modellen (Anthropic Claude, OpenAI GPT, Google
   Gemini) te trainen of te verbeteren. Contractueel vastgelegd in
   de DPA met elke modelleverancier.

5. **Verbod op toegang door Cyrenza-personeel tot cliëntdata** —
   Cyrenza-personeel heeft geen toegang tot beroepsmatige
   cliëntdata behalve op uitdrukkelijk verzoek voor technische
   ondersteuning. Elke interventie wordt geregistreerd in
   onveranderlijk audit-logboek.

6. **End-to-end versleuteling** — data versleuteld bij rust (AES-256)
   en in transit (TLS 1.3). Sleutels beheerd via KMS met periodieke
   rotatie.

### 2.3 Belangenconflicten

**Gedragsregel 7** + **Voda Hoofdstuk 7** verbieden advocaten om
tegenstrijdige belangen te vertegenwoordigen of vertrouwelijke
informatie van een cliënt te gebruiken in nadeel of zonder
toestemming.

Cyrenza faciliteert naleving:

* **Native mechanisme voor ethische muren** — kantoren kunnen
  scheidingsmuren configureren tussen praktijkgroepen
* **Detectie van conflicten** — agent `legal-conflict-checker`
* **Onveranderlijk audit-logboek** van cross-matter toegang
* **Validatie door kantoorbeheerder** voor het opheffen van een
  scheidingsmuur

### 2.4 NOvA-standpunten over AI

De **Nederlandse Orde van Advocaten (NOvA)** heeft AI-richtlijnen
ontwikkeld:

* **NOvA Advies AI-Tools 2024** — pleit voor verstandig gebruik;
  benadrukt verifieer-plicht
* **Cyber-toolkit** — algemene IT-beveiligingsrichtlijn

Algemene normen NOvA:

* **Vakbekwaamheid (Gedragsregel 1)** — een advocaat die AI gebruikt
  moet de beperkingen begrijpen en producties systematisch
  verifiëren (jurisprudentiële verwijzingen, citaten, juridische
  analyses)
* **Informatieplicht aan cliënt** — informeer de cliënt over het
  gebruik van AI-tools in productie van diensten
* **Voorzichtigheidsplicht** — vertrouw AI geen taken toe die menselijk
  oordeel vereisen
* **Systematische verificatie van producties** — advocaat moet elke
  AI-productie herlezen en verifiëren voordat deze in cliëntdienst
  wordt opgenomen

Cyrenza integreert technische voorzieningen om naleving te faciliteren:

* **Automatisch reviewer-systeem (artifact reviewer)**
* **Provenance markers (PROV markers)**
* **Vertrouwens-indicatoren**

---

## 3. Bescherming van persoonsgegevens (AVG + UAVG)

### 3.1 Algemeen kader

Cyrenza verwerkt persoonsgegevens in het kader van het service. De
onderneming treedt op als **verwerker (processor) in de zin van art.
4.8 AVG** namens haar cliënten (kantoren), die **verantwoordelijken
(controllers) zijn in de zin van art. 4.7 AVG**.

**Rechtsgrondslagen voor verwerking:**

* Uitvoering van de overeenkomst (art. 6.1.b AVG)
* Gerechtvaardigd belang van de verwerkingsverantwoordelijke (art.
  6.1.f AVG) — verbetering van de service, beveiliging
* Toestemming (art. 6.1.a AVG) — optionele functionaliteiten

### 3.2 Categorieën verwerkte data

* **Gebruikersidentificatiegegevens** — naam, achternaam,
  zakelijk e-mailadres, functie, kantoor
* **Beroepsmatige data toevertrouwd door de cliënt** — juridische
  documenten, aantekeningen, analyses, communicatie, processtukken
  (sommige kunnen persoonsgegevens van derden bevatten)
* **Technische data** — toegangslogs, prestatiemetrieken

**Bijzondere persoonsgegevens** (art. 9 AVG + art. 22 UAVG) —
Cyrenza kan bijzondere persoonsgegevens verwerken bij gebruik door
advocaten. Verwerking wordt geregeld door:

* Algemeen regime AVG + UAVG
* Wet kwaliteit, klachten en geschillen zorg (Wkkgz) voor
  gezondheidsdata
* Wet politiegegevens (Wpg) voor politiedata indien advocaten in
  strafzaken werken

### 3.3 Datalocatie + internationale doorgiftes

**Beschikbare opslagregio's voor Nederlandse kantoren:**

* **Nederland (Amsterdam)** — `eu-west-3` (in evaluatie; gepland H2
  2026)
* **Ierland (Dublin)** — `eu-west-1` (huidige default)
* **Duitsland (Frankfurt)** — `eu-central-1`
* **Frankrijk (Parijs)** — `eu-west-3`

**Doorgifte buiten EU:**

Verbintenis om data van het cliëntkantoor niet buiten EU door te
geven zonder uitdrukkelijke toestemming, behalve:

* API-aanroepen naar foundation modellen — standaard in Europese
  regio's; doorgifte buiten EU alleen als gevraagd model niet
  beschikbaar is in EU regio en met toestemming van tenant
* Technische ondersteuning — toegang door Cyrenza-personeel buiten
  EU alleen op uitdrukkelijk verzoek + volledige traceerbaarheid

**Waarborgen voor doorgifte buiten EU (art. 46 AVG):**

* Standaardcontractbepalingen (SCC's) van de Europese Commissie
  (Besluit 2021/914)
* Transfer Impact Assessment (TIA) conform HvJEU-uitspraak Schrems II
  (C-311/18, 16 juli 2020)
* Aanvullende technische maatregelen (end-to-end encryptie,
  pseudonimisering)
* Geen doorgifte naar de Verenigde Staten van data die onder het
  Nederlandse beroepsgeheim valt zonder uitdrukkelijke afspraak +
  versterkte DPA

### 3.4 Rechten van betrokkenen

Cyrenza biedt technische middelen om rechten te ondersteunen:

* **Inzagerecht** (art. 15 AVG) — API-endpoint + GDPR export
* **Recht op rectificatie** (art. 16 AVG)
* **Recht op vergetelheid** (art. 17 AVG) — endpoint
  `/v1/gdpr/data-purge` met volledige cascade + termijn 30 dagen
* **Recht op beperking** (art. 18 AVG)
* **Recht op dataportabiliteit** (art. 20 AVG)
* **Recht van bezwaar** (art. 21 AVG)
* **Geautomatiseerde besluitvorming** (art. 22 AVG) — Cyrenza neemt
  geen zuiver geautomatiseerde besluiten met juridisch effect

### 3.5 Beveiliging van verwerking (art. 32 AVG)

* **Versleuteling** — AES-256 in rust; TLS 1.3 in transit; sleutel-
  rotatie 90 dagen
* **Pseudonimisering** — waar technisch mogelijk
* **Beschikbaarheid** — SLA 99,9%; dagelijkse backups; PRA jaarlijks
  getest
* **Beveiligingstests** — pen-test ieder kwartaal door externe
  gekwalificeerde derde; jaarlijkse SOC 2 Type II audit; ISO 27001
  + ISO 27018 certificering
* **Indringerdetectie** — SIEM 24/7 + speciaal SOC-team
* **Incidentbeheer** — gedocumenteerde procedure + AP-melding
  binnen 72u (art. 33 AVG) + melding aan cliëntkantoren binnen 24u

### 3.6 Melding van inbreuken (art. 33-34 AVG)

* **AP** — 72 uur
* **Cliëntkantoor** — 24 uur
* **Betrokkenen** (art. 34 AVG) — onder verantwoordelijkheid van
  cliëntkantoor met assistentie van Cyrenza

### 3.7 Functionaris voor Gegevensbescherming (FG)

Cyrenza heeft een FG aangesteld; coördinaten gecommuniceerd in DPA
met elk cliëntkantoor.

### 3.8 Toezichthouder — Autoriteit Persoonsgegevens (AP)

De **Autoriteit Persoonsgegevens (AP)**, gevestigd in
Bezuidenhoutseweg 30, 2594 AV Den Haag, is de bevoegde autoriteit
voor Cyrenza in Nederland.

Cyrenza werkt volledig samen met de AP. Cliëntkantoren behouden hun
recht om bij de AP te klagen.

---

## 4. Wwft (Witwasvoorkomings- en
financieringvanterrorismevoorkomingsregels)

### 4.1 Toepasselijk kader voor Nederlandse advocaten

Nederlandse advocaten zijn onderworpen aan de Wwft conform **art. 1a
Wwft + art. 1 lid 1 onder b sub 12 Wwft** wanneer zij:

* Onroerend goed transacties of financiële transacties uitvoeren
  voor de cliënt
* Vennootschappen oprichten, beheren, of administreren
* Trusts oprichten, beheren, of administreren
* Beleggingsfondsen oprichten, beheren, of administreren
* Aan- of verkoop van ondernemingen, aandelen, of effecten

De toezichthouder is de **NOvA + Bureau Financieel Toezicht (BFT)**
+ **FIU-Nederland** (Financial Intelligence Unit; ontvangt MOT's —
Meldingen Ongebruikelijke Transacties).

### 4.2 Bijdrage van Cyrenza aan Wwft-naleving

* **Cliëntidentificatie (CDD — Customer Due Diligence)** — agent
  `legal-client-onboarding` produceert gestructureerde KYC-dossiers
* **Risicobeoordeling** — risicoclassificatie (laag / standaard /
  hoog)
* **Documentatie van due diligence** — automatische audit trails
* **Sanctiefiltering** — optionele integratie met geconsolideerde
  sanctielijsten (EU, OFAC, VN)

**BELANGRIJK:** Cyrenza vervangt niet het oordeel van de advocaat
over de kwalificatie van een situatie als ongebruikelijk in de zin
van art. 16 Wwft. De MOT bij FIU-Nederland blijft beslissing van
de advocaat.

### 4.3 Bewaring van Wwft-data

Conform **art. 33 Wwft** moeten advocaten de documentatie **5 jaar**
bewaren vanaf het einde van de zakelijke relatie.

Cyrenza configureert automatisch een retentieperiode van 5 jaar voor
KYC-dossiers + Wwft due diligence-documenten, met blokkade tegen
voortijdige verwijdering.

---

## 5. AI Act — Europese Verordening 2024/1689

### 5.1 Toepassing op Cyrenza en gebruikende kantoren

Verordening (EU) 2024/1689 trad in werking op 1 augustus 2024 met
gefaseerde toepassing (2025-2027).

**Classificatie van Cyrenza:** Algemene-doel AI-systeem (GPAI) in de
zin van art. 3.63 AI Act, gebaseerd op foundation modellen. Als
integrator (art. 25) neemt Cyrenza op zich:

* Technische documentatie (art. 53)
* Beleid betreffende auteursrecht (art. 53.1.c)
* Transparantie (art. 53.1.d)
* Markering van door AI gegenereerde output (art. 50.2)

**Hoog-risico toepassingen (Bijlage III):**

* Bijlage III §8.a — AI-systemen bedoeld voor gebruik door of namens
  rechterlijke instanties. Kantoren die diensten leveren aan
  rechterlijke instanties handelen als **deployer** (art. 3.4) en
  nemen op zich:
  - Fundamental Rights Impact Assessment (FRIA) (art. 27)
  - Adequate menselijk toezicht (art. 14)
  - Documentatie van ernstige incidenten (art. 73)

Cyrenza biedt het technische kader (uitgebreide logs, geïntegreerde
mechanismen voor menselijk toezicht, automatische waarschuwingen).

### 5.2 Nederlandse implementatie van de AI Act

* **AP + Rijksinspectie Digitale Infrastructuur (RDI)** — coördinatie
  voor AI Act-implementatie
* **DNB + AFM** — voor financiële diensten
* **Wetsvoorstel UAI (Uitvoeringswet AI Act)** — in parlementaire
  behandeling; verwacht 2025
* **Algemene Rekenkamer** — recente publicaties over AI in
  publieke sector

### 5.3 Informatieplicht aan cliënt (art. 50 AI Act)

Voor gebruikende kantoren:
* Aanbeveling: vermelding opnemen in opdrachtbevestigingen of
  algemene voorwaarden waarin AI-gebruik in productie van diensten
  wordt vermeld

---

## 6. Certificeringen en audits

* **SOC 2 Type II** — jaarlijkse audit; rapport beschikbaar onder NDA
* **ISO 27001:2022** — geldig
* **ISO 27018:2019** — geldig
* **BIO (Baseline Informatiebeveiliging Overheid)** — voor
  publiek-sector deployments; in beoordeling (target 2027)
* **NEN 7510** — voor gezondheidsdata — Nederlandse zorg-specifieke
  norm; optioneel voor kantoren met substantiële gezondheidsrechtelijke
  praktijk
* **Pen-test ieder kwartaal** — externe gekwalificeerde derde
* **Jaarlijkse audit ISO 27001 + 27018** — geaccrediteerde
  certificeringsorganisatie

---

## 7. Controleposture

### 7.1 Bestuur

* Bestuurscommissie Beveiliging — kwartaalmatig
* Geformaliseerd informatiebeveiligingsbeleid + jaarlijkse herziening
* Acceptable Use Policy + verplichte jaarlijkse training

### 7.2 Identiteit en toegangsbeheer

* SSO verplicht voor toegang tot Cyrenza control plane
* MFA verplicht voor beheerders
* Principe van minimum-privilege
* Kwartaalmatige herziening van toegangsrechten
* Intrekking binnen één uur na beëindiging van dienstverband

### 7.3 Databescherming

* Encryptie in rust AES-256 (KMS, rotatie 90 dagen)
* Encryptie in transit TLS 1.3 minimum
* Tokenisatie van gevoelige identifiers in logs
* Anonimisering/pseudonimisering voor ontwikkeling + tests

### 7.4 Cliëntvertrouwelijkheid

* Strikte multi-tenancy — Row-Level Security PostgreSQL +
  Weaviate per-tenant isolatie + per-tenant encryptie
* Optionele isolatie per zaak
* Geen "machine learning op cliëntdata" zonder uitdrukkelijke opt-in

### 7.5 Ethische muren

* Native mechanisme voor multi-praktijk kantoren
* Onveranderlijk audit-logboek van cross-matter toegang
* Validatie door kantoorbeheerder voor opheffing

### 7.6 Incidentbeheer

* Gedocumenteerd responsplan + jaarlijks getest
* SOC-team 24/7
* SLA voor melding: 24u kantoren / 72u AP / onmiddellijk (< 4u) voor
  ernstige incidenten

### 7.7 Audit + journaling

* Toegangslogs 12 maanden (uitbreidbaar tot 7 jaar)
* Onveranderlijke logs (write-once) voor kritieke operaties
* Export beschikbaar via API
* Anomaliedetectie door SIEM + real-time waarschuwingen

---

## 8. Contractuele verklaringen en garanties

In het Master Service Agreement (MSA):

1. **Naleving** — AVG, AI Act, Nederlandse en Europese regelgeving
2. **Hosting** — gekozen regio (default Ierland; Nederland H2 2026);
   geen doorgifte buiten EU zonder toestemming
3. **Geen hergebruik van data** — geen training van modellen, geen
   verbetering van Cyrenza voor andere kantoren zonder opt-in
4. **Subverwerkers** — lijst gecommuniceerd + voorafgaande melding
   van wijzigingen
5. **Auditrecht cliënt** — jaarlijks, fysiek of remote, met aankondiging
6. **Reversibiliteit** — restitutie in standaard formaat; volledige
   verwijdering binnen 30 dagen
7. **Aansprakelijkheidsbeperking** — 12 maanden vergoedingen
   (standaard SaaS B2B); ongelimiteerd voor schending beroepsgeheim
   + persoonsgegevens
8. **Beroepsverzekering** — beroepsaansprakelijkheid + cyber +
   datalek

---

## 9. Verificatielijst voor externe advocaat-adviseur (DRAFT review)

| # | Te verifiëren punt | Status |
|---|---|---|
| 1 | Juistheid van Aw + Voda + Gedragsregels-verwijzingen | Te verifiëren |
| 2 | Coherentie met recente jurisprudentie over beroepsgeheim + WvSr art. 272 | Te verifiëren |
| 3 | Coherentie met recente NOvA-standpunten over AI | Te verifiëren |
| 4 | Juistheid van Wwft drempels + termijnen | Te verifiëren |
| 5 | Validatie van structuur verwerkingsverantwoordelijke / verwerker voor Cyrenza | Te verifiëren |
| 6 | Conformiteit van AP-meldingsprocedure (72u + 24u kantoor) | Te verifiëren |
| 7 | Juistheid van AI Act-verwijzingen (vooral Bijlage III §8.a) | Te verifiëren |
| 8 | Adequaatheid van vermelding over doorgifte buiten EU post-Schrems II | Te verifiëren |
| 9 | Validatie van operationele aanbevelingen | Te verifiëren |
| 10 | Coherentie van Wwft retentie (5 jaar — overeenkomend met Frankrijk; korter dan Spanje/Italië 10 jaar) | Te verifiëren |
| 11 | Conformiteit van procedure FIU-Nederland + MOT | Te verifiëren |
| 12 | Validatie van vermelde certificeringen (BIO target 2027) | Te verifiëren |
| 13 | Validatie van MSA contractuele clausules | Te verifiëren |
| 14 | Adequaatheid van governance voor Nederlands AI Act-implementatiewet | Te verifiëren |
| 15 | Verificatie van reversibiliteitsprocedure (30 dagen vs ordevoorschriften) | Te verifiëren |
| 16 | Adequaatheid van verschoningsrecht-bescherming (art. 218 Sv + art. 165 Rv) in technische set-up | Te verifiëren |

---

## 10. Bijlagen

### Bijlage A — Verklarende woordenlijst

* **NOvA** — Nederlandse Orde van Advocaten
* **Voda** — Verordening op de advocatuur
* **Aw** — Advocatenwet
* **AP** — Autoriteit Persoonsgegevens
* **FG** — Functionaris voor Gegevensbescherming (DPO)
* **DPA** — Data Processing Agreement
* **MOT** — Melding Ongebruikelijke Transactie
* **FIU-Nederland** — Financial Intelligence Unit Netherlands
* **BFT** — Bureau Financieel Toezicht
* **Wwft** — Wet ter voorkoming van witwassen en financieren van
  terrorisme
* **BIO** — Baseline Informatiebeveiliging Overheid
* **TIA** — Transfer Impact Assessment
* **FRIA** — Fundamental Rights Impact Assessment
* **Verschoningsrecht** — Right to refuse to testify (legal
  professional privilege equivalent)

### Bijlage B — Coördinaten

* **Cyrenza FG** — gecommuniceerd in DPA
* **Cyrenza beveiligingsteam** — gecommuniceerd in raamwerkcontract
* **Spoedprocedure (beveiligingsincident)** — 24/7 hotline
  gecommuniceerd in DPA

---

## English Summary

This document is the Dutch Legal compliance narrative for Cyrenza,
the AI platform serving Dutch law firms registered with the Nederlandse
Orde van Advocaten (NOvA) + local Orders.

**Frameworks addressed:**

1. **Profession of advocaat** — Advocatenwet (Aw — 1952); Verordening
   op de advocatuur (Voda); Gedragsregels advocatuur of NOvA; five
   core values codified in art. 10a Aw (independence, partisanship,
   competence, integrity, confidentiality)
2. **Professional secrecy** — Art. 11a Aw + Gedragsregel 3 + Voda
   art. 6.3 (strict confidentiality); Art. 272 Wetboek van
   Strafrecht (criminal sanction: up to 1 year prison or fine);
   Verschoningsrecht (right to refuse to testify) under art. 218 Sv
   + art. 165 Rv — fundamental privilege also against tax/criminal
   authorities
3. **Data protection** — GDPR + UAVG; AP (Autoriteit
   Persoonsgegevens) supervisory authority; 72-hour breach
   notification (Cyrenza commits to 24-hour notification to client
   firms)
4. **AML** — Wwft (Wet ter voorkoming van witwassen en financieren
   van terrorisme); 5-year retention of CDD documents (matches
   France; shorter than Spain/Italy 10 years); FIU-Nederland
   reporting via MOT (Melding Ongebruikelijke Transactie); NOvA
   + BFT supervisory role
5. **EU AI Act 2024/1689** — phased application 2025-2027; AP + RDI
   coordination + DNB/AFM for financial; Wetsvoorstel UAI in
   parliamentary process; Annex III §8a covers AI used by/for
   judicial authorities; FRIA + human oversight obligations
6. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO 27018:2019;
   BIO (Baseline Informatiebeveiliging Overheid) target 2027 for
   public-sector deployments; NEN 7510 optional for healthcare-law
   practices

**Netherlands-specific notes:**

* The Dutch verschoningsrecht is one of the strongest professional
  privileges in Europe, including against tax + criminal
  investigations; Cyrenza's technical posture preserves this
* Strong notarial tradition: BV/NV share transfers + real estate +
  company formations require notariële akte (notarial deed)
* Dutch corporate governance Code 2022 has detailed comply-or-explain
  provisions on diversity (gender + cognitive)
* Dutch market features unique defensive mechanisms (Stichting
  Continuiteit) for listed companies, subject to Hoge Raad RNA/Stork
  doctrine

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Matter-level isolation + ethical walls for conflict-of-interest
  management
* Default hosting in `eu-west-1` (Dublin); Dutch Amsterdam region
  (`eu-west-3` planned H2 2026); options for Frankfurt and Paris
* Cross-border AI inference disabled by default; opt-in
* Foundation model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to
  source

**Contractual representations:**

* Hosting commitment in chosen region; no transfer outside EU without
  explicit opt-in
* No reuse of tenant data for training (foundation models OR Cyrenza)
* Annual client right-to-audit
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for professional
  secrecy + personal data breaches

**Status:** DRAFT — outside Dutch counsel review pending. Verification
checklist (16 items) provided in section 9.

**Date:** May 2026
