# Cyrenza — Compliance voor Nederlandse adviesdienstverleners (strategie, management, accountancy, fiscaal advies, juridisch advies, HR- en IT-advies)

**Status:** CONCEPT (te valideren door Nederlandse advocaat
gespecialiseerd in beroepsrecht + gegevensbescherming +
aanbestedingsrecht voordat dit document onder cliënten wordt
verspreid)
**Datum concept:** Mei 2026
**Reikwijdte:** Cyrenza-platform-compliance voor Nederlandse
adviesdienstverleners — strategie- en managementadviesbureaus
(MBB-stijl en gespecialiseerde boutiques); accountants- en
accountancy-organisaties geregistreerd bij de NBA en onder toezicht
van de AFM voor wettelijke controle (Wta-vergunninghouders);
belastingadvieskantoren (vaak NOB- of RB-leden); advocatenkantoren
ingeschreven bij de NOvA met adviespraktijk; HR-adviesbureaus;
IT-consultancybedrijven; adviseurs aan de overheid
**Doelgroep:** Bestuur / partners / CISO / Functionaris voor de
Gegevensbescherming (FG) / Compliance Officer van het bureau;
interne jurist die AI-oplossingen evalueert; externe accountant;
toezichthouder (NBA, AFM, NOvA, Bureau Financieel Toezicht);
publieke aanbesteder

---

## 1. Samenvatting

Dit document beschrijft de compliance-positie van Cyrenza ten
aanzien van de regelgevende, beroepsrechtelijke en contractuele
eisen die gelden voor Nederlandse adviesdienstverleners die een
AI-platform inzetten voor de productie van professionele
dienstverlening aan hun cliënten en opdrachtgevers.

Cyrenza biedt een SaaS-platform voor generatieve AI met
verticaalspecifieke specialisatie (juridisch, financieel,
commercieel vastgoed, residentieel vastgoed, verzekering,
advies, marketing, business operations) met meer dan 187
gespecialiseerde agenten. De adviesspecialisatie omvat onder
meer strategiememo's, marktanalyses, due-diligence-rapporten,
herstructureringsplannen, post-acquisitie-integratieplannen,
overheidsstudies, en werkpapieren voor fiscaal advies en
wettelijke controle.

**Regelgevende en beroepsmatige referentiekaders:**

1. **Advocatenwet** (Wet van 23 juni 1952) — beroepsuitoefening
   advocatuur; voorbehouden werkzaamheden (artikel 23a Aw —
   procesvertegenwoordiging) en domeinmonopolie (*Nederlands
   equivalent van UPL*)
2. **Wet op het accountantsberoep (Wab, 2012)** — beroep van
   accountant; NBA-lidmaatschap verplicht; Verordening Gedrags-
   en Beroepsregels Accountants (VGBA) + Verordening
   Inzake Onafhankelijkheid (ViO)
3. **Wet toezicht accountantsorganisaties (Wta)** — vergunning AFM
   voor wettelijke controle; OOB-regime (organisaties van openbaar
   belang) met aanvullende eisen + EU-Audit Verordening 537/2014
4. **Gedragscode advocatuur (NOvA)** + **Verordening op de
   advocatuur** — ethische normen, geheimhoudingsplicht,
   onafhankelijkheid
5. **Algemene Verordening Gegevensbescherming (AVG) + Uitvoeringswet
   AVG (UAVG)** — zie nl_legal pack voor detail
6. **Wet ter voorkoming van witwassen en financieren van terrorisme
   (Wwft)** — voor accountants, belastingadviseurs, advocaten (op
   bepaalde diensten); toezicht door NBA / Bureau Financieel
   Toezicht (BFT) / Dekens van de Orde / DNB afhankelijk van
   beroep
7. **Wet bescherming bedrijfsgeheimen (Wbb, 2018)** —
   bedrijfsgeheimen; implementatie van Richtlijn 2016/943
8. **Wetboek van Strafrecht** artikelen 162a, 177, 178 (omkoping
   ambtenaren); 328ter (niet-ambtelijke omkoping); 326
   (oplichting); 420bis-quinquies (witwassen)
9. **Aanbestedingswet 2012** — voor adviesopdrachten van
   aanbestedende diensten; geheimhoudingsclausules en
   geschiktheidseisen
10. **NEN 7510 + NEN 7512 + NEN 7513** — voor adviezen in de
    zorgsector
11. **Baseline Informatiebeveiliging Overheid (BIO)** — voor
    advies aan Rijk, gemeenten, provincies, waterschappen
12. **Verordening (EU) 2024/1689 (AI-verordening)** — zie nl_legal
    pack + advies-supplement hieronder

---

## 2. Beroepsrechtelijk kader voor adviesdienstverleners

### 2.1 Voorbehouden werkzaamheden en onbevoegde uitoefening (UPL-equivalenten)

Drie centrale voorbehouden werkzaamheden voor adviesdienstverleners:

**(a) Voorbehoud advocatuur — artikel 23a Advocatenwet**

Procesvertegenwoordiging in burgerlijke en strafrechtelijke
procedures (en bestuursrechtelijk in bepaalde gevallen) is
voorbehouden aan in Nederland ingeschreven advocaten. Juridisch
advies (consultatie) is in Nederland niet zelf voorbehouden —
deze brede markttoegang onderscheidt Nederland van Duitsland en
Frankrijk. Het beroepsmatig uitoefenen van het beroep van
advocaat zonder inschrijving is strafbaar (artikel 184 Sr +
Awoa).

**(b) Voorbehoud accountancy — Wab + Wta**

* Het voeren van de titel registeraccountant (RA) of
  accountant-administratieconsulent (AA) is voorbehouden aan
  NBA-leden (Wab artikel 41)
* Het uitvoeren van wettelijke controle (jaarrekeningcontrole van
  ondernemingen die daartoe verplicht zijn) is voorbehouden aan
  accountantsorganisaties met AFM-vergunning (Wta artikel 5)
* Voor OOB-controle gelden aanvullende eisen (Wta + EU-Audit
  Verordening 537/2014): roulatie van controlepartner en kantoor;
  black-list non-audit diensten; 70%-cap voor toegestane
  non-audit-diensten

**(c) Voorbehoud Wwft-meldingsplicht**

Een functioneel voorbehoud: alleen Wwft-meldingsplichtige
instellingen (waaronder accountants, belastingadviseurs en
advocaten op bepaalde diensten) zijn aangewezen om ongebruikelijke
transacties te melden bij de FIU-Nederland.

**Implicaties voor inzet van Cyrenza:**

Cyrenza is GEEN advocaat, GEEN accountant, GEEN belastingadviseur.
Cyrenza is een hulpmiddel dat de professional ondersteunt bij de
productie van zijn dienstverlening. De beroepsrechtelijke
verantwoordelijkheid voor inhoud, kwaliteit en geschiktheid van de
dienstverlening blijft volledig bij de tekenbevoegde
beroepsbeoefenaar.

* Output-templates bevatten standaard de vermelding: "Geproduceerd
  met behulp van Cyrenza-AI; finale professionele beoordeling en
  verantwoordelijkheid liggen bij de ondertekenende
  beroepsbeoefenaar"
* Reviewer-agenten signaleren outputs die een voorbehouden
  werkzaamheid raken (bijvoorbeeld: "Deze uitspraak bevat een
  oordeel met betrekking tot een wettelijke jaarrekeningcontrole —
  validatie door RA/AA met AFM-vergunning vereist")
* Voor consultancy-bureaus zonder eigen beroepsregistreerde
  professionals worden expliciete vangrails gehanteerd zodat de
  AI geen accountantsverklaring of procesvertegenwoordiging
  produceert

### 2.2 Geheimhoudingsplicht (artikel 218 Sv + beroepsregels)

Advocaten (Advocatenwet artikel 11a + Gedragsregel 3),
accountants (VGBA + artikel 26 Wab) en notarissen hebben een
geheimhoudingsplicht die een **wettelijk verschoningsrecht**
oplevert (artikel 218 Sv). Belastingadviseurs hebben in beperkte
mate informeel verschoningsrecht (afhankelijk van rechtspraak).
Strafrechtelijke schending van geheimhoudingsplicht: artikel 272
Sr (max. 1 jaar gevangenisstraf of geldboete vierde categorie).

Voor consultancy-bureaus zonder beroepsrechtelijke
geheimhoudingsplicht (strategie, management, HR, IT) is
geheimhouding contractueel (NDA + impliciete discretieplicht). De
Wet bescherming bedrijfsgeheimen (Wbb) biedt aanvullende
bescherming.

Cyrenza-mechanismen:

* **Multi-tenant-isolatie** (PostgreSQL Row-Level Security +
  Weaviate-tenant-isolatie + tenant-specifieke encryptie at-rest
  + in-transit)
* **Dossier-niveau-isolatie (matter-level)** — binnen dezelfde
  tenant scheiding per cliënt en per opdracht
* **Subverwerkers (LLM-aanbieders) contractueel gebonden** —
  verwerkersovereenkomst (artikel 28 AVG) met aangescherpte
  geheimhoudingsclausules; uitdrukkelijk verbod op hergebruik van
  data voor modeltraining
* **Audit-logs** met onveranderbare schrijftoegang documenteren
  elke toegang tot dossiergegevens

### 2.3 Onafhankelijkheid (Wta + ViO + OOB-regime)

Accountantsorganisaties met AFM-vergunning voor wettelijke
controle moeten voldoen aan onafhankelijkheidsvereisten op grond
van:

* **Verordening Inzake Onafhankelijkheid (ViO, NBA)** — bedreigingen-
  en waarborgenmodel
* **Wta artikel 24a-24c + Bta** — onafhankelijkheid voor
  controlecliënten
* **EU-Audit Verordening 537/2014** voor OOB — verbod op
  black-list non-audit diensten + roulatie + 70%-cap

Cyrenza ondersteunt:

* **Opdrachtclassificatie** (wettelijke controle / non-audit /
  buiten reikwijdte) op dossierniveau
* **Reviewer** signaleert outputs die een onafhankelijkheidsrisico
  kunnen activeren (bijvoorbeeld: het voeren van administratie
  voor een controlecliënt)
* **Information barriers (Chinese walls)** tussen audit-teams en
  advisory-teams binnen dezelfde tenant

---

## 3. Opdrachtaanvaarding + scope-conformiteit

### 3.1 Opdrachtaanvaarding op grond van VGBA / NOvA / NOB-leidraad

Verplichte controles vóór opdrachtaanvaarding:

* Bekwaamheid + capaciteit van het bureau
* Onafhankelijkheid (in het bijzonder voor wettelijke controle)
* Conflictonderzoek (cliëntconflict, materieel conflict)
* Wwft-risicobeoordeling (zie sectie 5)
* Vrijwaring tegen integriteitrisico's (PEP, Wwft-screening)

Cyrenza biedt:

* Opdracht-onboarding-workflow met VGBA / NOvA / NOB-conforme
  checklist
* Conflict-tool tegen cliëntenbase van de tenant
* Opdrachtbevestigings-templates met geheimhoudingsclausules en
  honorarium-afspraken (vrije onderhandeling — Nederland kent geen
  vaste honorariumtarieven voor adviesdiensten)

### 3.2 Opdrachtbevestiging (engagement letter)

Verplichte vermeldingen:

* Reikwijdte van de opdracht (scope-of-work)
* Honorarium (uurtarief / vaste prijs / hybride + voorschot)
* Aansprakelijkheidsbeperking (voor accountants Wta-conforme
  beperking; voor advocaten NOvA-conform; voor consultancy
  contractueel met algemene voorwaarden)
* Geheimhouding en IT-beveiliging

Cyrenza-tool `consulting-engagement-letter-builder` genereert
opdrachtbevestigingen conform de NBA-leidraad
opdrachtaanvaarding + NOvA-richtlijnen + NOB best practice.

### 3.3 Scope-creep-controle

Cyrenza-mechanismen:

* Scope opgeslagen in `engagement_metadata`
* Reviewer signaleert outputs die buiten de gedocumenteerde scope
  vallen
* Wijzigingsverzoek-workflow voor scope-uitbreidingen, met
  geregistreerde toestemming van cliënt

---

## 4. Vertrouwelijkheid + verwerking van cliëntgegevens

### 4.1 Drie lagen van vertrouwelijkheid

1. **Beroepsgeheim met verschoningsrecht** (artikel 218 Sv —
   advocaten, accountants, notarissen) — strafrechtelijk
   beschermd via artikel 272 Sr
2. **Bedrijfsgeheim** (Wbb 2018) — voor cliënt-bedrijfsgeheimen:
   strategie, financiële data, R&D, M&A
3. **Persoonsgegevens-bescherming** (AVG + UAVG) — bij
   persoonsgegevens (HR-advies, customer-analytics, dossiers van
   de overheid)

### 4.2 Wet bescherming bedrijfsgeheimen (Wbb, 2018)

De implementatie van Richtlijn 2016/943 vereist **redelijke
maatregelen om geheimhouding te waarborgen** (artikel 1
sub a Wbb). Dossiergegevens in een AI-platform moeten daarom
technisch en organisatorisch beschermd zijn.

Cyrenza-maatregelen als bewijs van redelijke bescherming:

* Encryptie at-rest (AES-256) + in-transit (TLS 1.3)
* Tenant-isolatie op database- en vector-store-niveau
* RBAC + ABAC met minimaal-rechten-principe
* Audit-logs van alle toegang (forensisch traceerbaar)
* SOC 2 + ISO 27001-certificeringen als externe attestaties

### 4.3 Levenscyclus dossiergegevens

* **Verzameling** — via Vault (upload, connector-sync, conversatie);
  elk gegevenspunt geclassificeerd (publiek / intern / vertrouwelijk
  / hoog-vertrouwelijk)
* **Opslag** — binnen tenant-perimeter; Amsterdam (`eu-west-1`
  Dublin als dichtstbijzijnde + gespiegeld vanuit Frankfurt
  `eu-central-1` als optie) standaard voor Nederlandse cliënten
* **Verwerking** — door erkende LLM-aanbieders onder
  verwerkersovereenkomst; geen hergebruik voor modeltraining
* **Bewaartermijn** — instelbaar per opdracht; standaard 7 jaar
  voor accountancy-werkpapieren (artikel 2:10 BW + fiscale
  bewaarplicht artikel 52 AWR); 5 jaar Wwft (artikel 33 Wwft); 5
  jaar advocatuur-dossiers volgens NOvA-richtlijn; 5 jaar voor
  pure advisering
* **Verwijdering** — automatisch bij vervaldatum; op verzoek
  cliënt eerder (artikel 17 AVG)

---

## 5. Wet ter voorkoming van witwassen en financieren van terrorisme (Wwft)

### 5.1 Status van meldingsplichtige instelling

De Wwft (artikel 1 sub a) wijst onder meer aan als
meldingsplichtige instellingen:

* **Accountants en accountantsorganisaties**
* **Belastingadviseurs**
* **Advocaten** (bij specifieke diensten — onroerend goed,
  vermogensbeheer, rekeningen, oprichting/beheer van rechtspersonen,
  trusts en vergelijkbare structuren, koop/verkoop van
  ondernemingen)
* **Trustkantoren** (Wtt 2018)

Toezichthouders: NBA voor accountants, BFT (Bureau Financieel
Toezicht) voor belastingadviseurs, Dekens van de Orde voor
advocaten, DNB voor trustkantoren. Voor pure consultancy-bureaus
(strategie, IT) geen directe meldingsplicht maar mogelijk
indirecte verplichtingen via cliënten in de financiële sector.

### 5.2 Belangrijkste verplichtingen

* Cliëntonderzoek (CDD / KYC) en uiteindelijk-belanghebbende —
  artikelen 3-4 Wwft + UBO-register
* Risicogebaseerd cliëntonderzoek — artikel 3 Wwft + Leidraad NBA
* Verscherpt cliëntonderzoek voor PEP en hoogrisicolanden —
  artikelen 8-9 Wwft
* Melding ongebruikelijke transactie aan FIU-Nederland —
  artikel 16 Wwft
* Bewaartermijn 5 jaar — artikel 33 Wwft
* Interne procedures + Wwft-functionaris — artikel 2c Wwft

### 5.3 Bijdrage Cyrenza

* Agent `consulting-client-onboarding` produceert gestructureerd
  KYC-dossier met standaard controles (PEP, EU- en VN-sanctielijsten,
  UBO)
* Risico-tagging met audit trail
* Reviewer signaleert indicatoren voor melding ongebruikelijke
  transactie — de beslissing tot melding bij FIU-Nederland blijft
  bij de Wwft-functionaris

---

## 6. Anti-corruptie + omkoping

### 6.1 Wettelijk kader

* **Wetboek van Strafrecht artikelen 177, 178** — actieve omkoping
  van Nederlandse en buitenlandse ambtenaren
* **Artikelen 162a, 363** — passieve omkoping
* **Artikel 328ter** — niet-ambtelijke omkoping (commercial
  bribery)
* **Wet op de Economische Delicten** — economische delicten
  inclusief witwassen, fiscale fraude
* **Sancties personen rechtspersonen — artikel 51 Sr** — boetes
  oplopend tot 9 mln euro of 10% jaaromzet
* **OECD-Verdrag tegen omkoping + UNCAC**
* **Wet huis voor klokkenluiders + Wet bescherming klokkenluiders
  (2023)** — implementatie EU-richtlijn 2019/1937

### 6.2 Risico's specifiek voor advies

Adviesbureaus zijn bijzonder kwetsbaar:

* Overheidsopdrachten — risico's bij aanbestedingsprocedures
* Internationale opdrachten — overtredingen mogelijk van
  buitenlandse anti-corruptiewetten (FCPA, UK Bribery Act)
* Partnerships en bemiddelingscommissies
* Voordelen, geschenken, hospitality

### 6.3 Cyrenza-ondersteuning

* Templates voor anti-omkopingsbeleid conform OECD-richtlijnen +
  ISO 37001:2016
* Agent `consulting-anti-corruption-due-diligence` voor third-party
  due diligence (cliënten, leveranciers, partners)
* Reviewer-controle van outputs op verdachte formuleringen
  (betalingsinstructies zonder tegenprestatie, schijncommissies)
* Audit-trail van alle aanbevelingen in het dossier — forensisch
  bruikbaar

---

## 7. Gegevensbescherming (AVG + UAVG) voor advies

### 7.1 Rol in AVG-architectuur

* Het adviesbureau is doorgaans **verwerker** (artikel 28 AVG)
  van persoonsgegevens van cliënten — bijvoorbeeld HR-data bij
  herstructurering, klantgegevens bij customer-analytics,
  patiëntgegevens bij zorgconsulting
* Bij eigen doelbepaling (eigen leadsdatabase, marketingadvies met
  eigen targetingmodel) is het adviesbureau **verwerkings-
  verantwoordelijke** (artikel 4 lid 7 AVG)
* Cyrenza is **subverwerker** of verwerker afhankelijk van de
  configuratie

### 7.2 Risico's specifiek voor advies

* HR-data — voorzichtigheid bij bijzondere persoonsgegevens
  artikel 9 AVG (gezondheid, vakbondslidmaatschap, etnische
  herkomst) en strafrechtelijke gegevens artikel 10 AVG
* Cliënt-data en profilering — artikel 22 AVG voor geautomatiseerde
  besluitvorming
* Overheidsdata — UAVG artikel 23 + sectorspecifieke wetgeving
  (Wpg politie, Wjsg justitie, Wbsn-z BSN)
* Internationale opdrachten — derde-landen-doorgifte (artikelen
  44 e.v. AVG; Schrems II)

### 7.3 Cyrenza-maatregelen

* Verwerkersovereenkomst (artikel 28 AVG) als standaard
* TIA + EU-modelcontracten + aanvullende technische maatregelen
  voor US-LLM-aanbieders
* DPIA-templates voor hoog-risico-verwerkingen
* Pseudonimisering + minimale gegevensverwerking per default
* Coördinatie met Autoriteit Persoonsgegevens (AP) voor
  meldingen van datalekken en eventueel voorafgaand overleg

---

## 8. AI-governance voor advies

### 8.1 Beroepsrechtelijke aspecten

Geen Nederlandse beroepsregeling (Advocatenwet, Wab, NOB-leidraad)
verbiedt expliciet AI-gebruik. De principes blijven gelijk:

* Onafhankelijke professionele beoordeling van AI-output
* Geen overname van AI-resultaten zonder controle
* Beroepsgeheim + gegevensbescherming bij AI-gebruik
* Honorering — efficiëntiewinsten transparant naar cliënt

Beroepsverenigingscommunicaties 2024-2026 (NOvA, NBA, NOB):

* AI als hulpmiddel, niet als beroepsuitoefening
* Verantwoordelijkheid blijft bij de professional
* Cliëntinformatie over AI-inzet aanbevolen, in bepaalde
  configuraties beroepsmatig verwacht

### 8.2 AI-verordening (EU 2024/1689) voor advies

Adviesbureaus zijn doorgaans **gebruiksverantwoordelijke
(deployer)** in de zin van artikel 26 AI-verordening.
Hoogrisico-classificatie mogelijk voor:

* HR-advies met sollicitanten-screening (Bijlage III §4)
* Krediet-scoring-advies voor banken (Bijlage III §5(b))
* Overheidsadvies over uitkeringsbeoordeling (Bijlage III §5(a))
* Onderwijsadvies met toelatingsbesluiten (Bijlage III §3)

Verplichtingen gebruiksverantwoordelijke:

* Effectbeoordeling op grondrechten (FRIA, artikel 27)
* Menselijk toezicht (artikel 14 + 26)
* Documentatie ernstige incidenten (artikel 73)
* Markering aan betrokkenen (artikel 50 voor synthetische inhoud)

Cyrenza ondersteunt:

* Risicoclassificatie per opdracht
* Reviewers + provenance-markeringen als verklaarbaarheidslaag
* FRIA-templates aangepast aan Nederlands recht
* Incidentdocumentatie in `incident_log`

### 8.3 Toezichthouders

* **Autoriteit Persoonsgegevens (AP)** — primaire AVG-toezichthouder;
  in 2024 ook aangewezen voor AI-toezicht in Nederland (samen met
  RDI — Rijksinspectie Digitale Infrastructuur)
* **RDI (Rijksinspectie Digitale Infrastructuur)** — markt- en
  productveiligheid digitale dienstverlening
* **AFM** — voor financiële diensten (waaronder accountancy)
* **NBA + Wta-toezicht via AFM** voor accountants
* **DNB** — prudentieel toezicht banken, verzekeraars,
  pensioenfondsen + Wwft-toezicht trustkantoren

---

## 9. Datalokalisatie + hosting

### 9.1 Beschikbare regio's

* **Amsterdam (via Frankfurt + Dublin)** — primaire EU-regio's
  voor Nederlandse cliënten; vanaf 2027 directe Amsterdam-regio
  geprojecteerd
* **Frankfurt** — `eu-central-1` (standaard voor Nederlandse
  cliënten)
* **Dublin** — `eu-west-1` (optie)
* **Frankfurt + Dublin** — hoge-beschikbaarheidsoptie

### 9.2 Beperkingen grensoverschrijdende doorgifte

Per default geen doorgifte buiten de EU. Opties:

* **Delegatie aan US-FedRAMP-gecertificeerde aanbieder** voor
  specifieke gebruikssituaties (met tenant-opt-in)
* **Tenant-opt-in via `cross_border_inference_consent`** voor
  AI-inferentie bij internationale modelaanbieders
* Volledige Schrems-II-conformiteit (TIA uitgevoerd; SCC's +
  aanvullende technische maatregelen)

### 9.3 BIO + overheidsadvies

Voor adviesopdrachten aan Rijk, gemeenten, provincies en
waterschappen:

* Conformiteit met Baseline Informatiebeveiliging Overheid (BIO)
  is standaardvereiste in aanbestedingen
* Cyrenza heeft BIO-conformiteitsverklaring met mapping van SOC 2
  + ISO 27001 op BIO-controls
* Voor staatsgeheime en zeer-vertrouwelijke informatie geldt
  aanvullend AIVD-toezicht; Cyrenza is niet ingericht voor
  staatsgeheime informatie maar ondersteunt BIO-niveau "Hoog"

---

## 10. Certificeringen + audits

* **SOC 2 Type II** — jaarlijkse audit; rapport beschikbaar onder
  NDA
* **ISO 27001:2022** — geldig
* **ISO 27018:2019** — geldig (bescherming persoonsgegevens in
  cloud)
* **NEN 7510:2017** (informatiebeveiliging in de zorg) — voor
  zorgconsultancy; mapping beschikbaar
* **BIO (Baseline Informatiebeveiliging Overheid)** —
  conformiteitsverklaring beschikbaar; doel volledige BIO-Hoog-
  attestatie 2027
* **ISO 37001:2016** (anti-omkoping management) — mapping
  beschikbaar
* **ISO 42001:2023** (AI-managementsysteem) — doel 2027

---

## 11. Contractuele bepalingen

In het Master Service Agreement (MSA) voor Nederlandse
adviesbureaus:

1. **Verwerkersovereenkomst conform artikel 28 AVG** met
   aangescherpte geheimhoudingsclausules ter bescherming van
   beroepsgeheim (artikel 272 Sr — voor LLM-aanbieders die data
   van met verschoningsrecht beschermde beroepsbeoefenaren
   verwerken)
2. **Geheimhouding** met Wbb-conforme beschermingsmaatregelen
3. **Auditrechten** — jaarlijks door cliënt + ad-hoc bij gegronde
   aanleiding + aanvullende auditrechten voor toezichthouders
   (NBA, AFM, NOvA, BFT) op verzoek
4. **Datalokalisatie** — Frankfurt/Dublin standaard; contractueel
   afdwingbaar
5. **Subverwerker-notificatie** — voorafgaande informatie bij
   nieuwe LLM-aanbieder; bezwaarrecht
6. **Beëindigingsrechten** + **gegevensportabiliteit** + **overdracht**
   in standaardformaten (DOCX, XLSX, PDF, JSON, CSV)
7. **Aansprakelijkheidsbeperking** — proportioneel en passend bij
   het toepasselijk regime; wettelijke controle: geen beperking
   voor tuchtrechtelijk verwijtbare fouten; pure advisering:
   contractueel plafond op 12 maanden honoraria behoudens opzet
   en datalek
8. **Verzekering** — beroepsaansprakelijkheid + Cyber + datalek
   met marktconforme limieten
9. **Reversibiliteit** — 30 dagen bewaartermijn na restitutie en
   gecertificeerde verwijdering

---

## 12. Verificatielijst voor externe advocaat

| # | Punt | Status |
|---|---|---|
| 1 | Juistheid verwijzingen Advocatenwet / Wab / Wta / Wwft | Te verifiëren |
| 2 | Aansluiting op actuele NOvA Gedragsregels / VGBA / ViO / NOB-leidraad | Te verifiëren |
| 3 | Behandeling beroepsgeheim + verschoningsrecht (artikel 218 Sv + 272 Sr) voor LLM-subverwerkers | Te verifiëren |
| 4 | Onafhankelijkheidsmechanismen voor Wta-vergunninghouders, in het bijzonder OOB + non-audit-cap | Te verifiëren |
| 5 | Cyrenza-vangrails voor consultancy-bureaus zonder beroepsregistreerde professionals (risico onbevoegde uitoefening) | Te verifiëren |
| 6 | Juistheid Wwft-drempels + bewaartermijnen (5 jaar artikel 33 Wwft; UBO-koppeling) | Te verifiëren |
| 7 | Voldoening anti-omkoping-workflows aan Sr 177/178/328ter + ISO 37001 + Wet bescherming klokkenluiders 2023 | Te verifiëren |
| 8 | Helderheid AVG-rollen (verwerker vs verwerkingsverantwoordelijke per opdrachttype) | Te verifiëren |
| 9 | Hoogrisico-classificatie AI-verordening (HR / krediet / overheid / onderwijs) | Te verifiëren |
| 10 | Conformiteit Wbb (artikel 1 sub a — redelijke maatregelen) van beschermingsmaatregelen | Te verifiëren |
| 11 | BIO-conformiteit voor adviesopdrachten aan overheid | Te verifiëren |
| 12 | Coördinatie AP + RDI voor AI-systemen met persoonsgegevens | Te verifiëren |
| 13 | Validatie MSA-bepalingen (aansprakelijkheidsbeperking, verzekering) | Te verifiëren |
| 14 | Information-barrier-mechanismen voor multi-cliëntconflicten (audit / advisory split bij Wta-organisaties) | Te verifiëren |
| 15 | Bescherming grensoverschrijdende doorgifte (in het bijzonder NL-US voor US-LLM-aanbieders) | Te verifiëren |

---

## 13. Bijlagen

### Bijlage A — Begrippenlijst

* **NBA** — Nederlandse Beroepsorganisatie van Accountants
* **NOvA** — Nederlandse Orde van Advocaten
* **NOB** — Nederlandse Orde van Belastingadviseurs
* **RB** — Register Belastingadviseurs
* **Wab** — Wet op het accountantsberoep
* **Wta** — Wet toezicht accountantsorganisaties
* **VGBA** — Verordening Gedrags- en Beroepsregels Accountants
* **ViO** — Verordening Inzake Onafhankelijkheid
* **OOB** — Organisatie van Openbaar Belang
* **Wwft** — Wet ter voorkoming van witwassen en financieren van
  terrorisme
* **BFT** — Bureau Financieel Toezicht
* **FIU** — Financial Intelligence Unit
* **UBO** — Ultimate Beneficial Owner / Uiteindelijk
  Belanghebbende
* **AVG** — Algemene Verordening Gegevensbescherming
* **UAVG** — Uitvoeringswet AVG
* **AP** — Autoriteit Persoonsgegevens
* **RDI** — Rijksinspectie Digitale Infrastructuur
* **Wbb** — Wet bescherming bedrijfsgeheimen
* **AFM** — Autoriteit Financiële Markten
* **DNB** — De Nederlandsche Bank
* **BIO** — Baseline Informatiebeveiliging Overheid
* **FG** — Functionaris voor de Gegevensbescherming (DPO)
* **DPIA** — Data Protection Impact Assessment
* **TIA** — Transfer Impact Assessment
* **FRIA** — Fundamental Rights Impact Assessment
* **PEP** — Politiek Prominent Persoon

### Bijlage B — Contactgegevens

* **Cyrenza-FG** — gecommuniceerd in de verwerkersovereenkomst
* **Cyrenza-beveiligingsteam** — gecommuniceerd in het raamcontract
* **Noodprocedure (beveiligingsincident)** — 24/7-hotline
  gecommuniceerd in de verwerkersovereenkomst

---

## English Summary

This document is the Dutch Consulting compliance narrative for
Cyrenza, the AI platform serving Dutch consulting service providers
— strategy and management consultancies (MBB-style and specialised
boutiques); audit firms registered with the NBA and supervised by
the AFM under the Wta (with additional EU-Audit Regulation 537/2014
requirements for OOB clients); tax-advisory firms (NOB / RB); law
firms with consulting practice registered with the NOvA; HR
consultancies; IT consultancies; public-sector consultancies.

**Frameworks addressed:**

1. **Reserved-practice perimeters (UPL equivalents)** — Advocatenwet
   article 23a (court representation reserved for bar-registered
   advocaten — but legal *advice* itself is not reserved in the
   Netherlands, a notable contrast with DE/FR/IT); Wab + Wta
   (chartered-accountant title and statutory audit reserved); art.
   184 Sr criminal sanction for unlicensed practice
2. **Confidentiality** — beroepsgeheim and verschoningsrecht
   (art. 218 Sv) for advocates, accountants and notaries; art.
   272 Sr criminal sanction for breach (LLM providers contractually
   bound); Wbb (Trade Secrets Act 2018) implementing Directive
   2016/943
3. **AML / CFT** — Wwft; accountants, tax advisors and lawyers (on
   specific operations) directly subject; FIU-Nederland reporting;
   5-year retention; supervisory split: NBA for accountants, BFT
   for tax advisors, Dekens for lawyers, DNB for trust offices
4. **Anti-corruption** — Sr arts. 177, 178 (foreign and Dutch
   public-sector bribery), 162a + 363 (passive bribery), 328ter
   (commercial bribery); Wet op de Economische Delicten; art. 51 Sr
   corporate criminal liability; OECD Convention; UNCAC; Wet
   bescherming klokkenluiders 2023 implementing EU Whistleblower
   Directive
5. **Data protection** — AVG + UAVG; consultancies typically act
   as processor; controller status when running their own
   targeting / lead databases; AP coordination with RDI for
   AI-system supervision
6. **AI Act compliance** — high-risk classification possible for
   HR-screening consulting (Annex III §4), credit-scoring on behalf
   of banks (Annex III §5(b)), welfare-assessment consulting for
   public sector (Annex III §5(a)), education-admission consulting
   (Annex III §3); FRIA + human oversight + serious-incident
   documentation required for deployers
7. **Public-sector requirements** — Baseline Informatiebeveiliging
   Overheid (BIO) for advisories to Rijk / municipalities /
   provinces / water boards
8. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO 27018:2019;
   NEN 7510 mapping (health-sector consulting); BIO conformity
   (statement available, full BIO-Hoog target 2027 — critical for
   Dutch public-sector consulting); ISO 37001:2016 mapping
   (anti-bribery); ISO 42001:2023 AI management system target 2027

**Netherlands-specific notes:**

* Distinctive Dutch UPL stance: legal *advice* is not itself a
  reserved activity (only court representation is). This makes the
  Dutch market more permissive for non-lawyers giving legal
  advisory work than DE/FR/IT — but the Cyrenza guardrail still
  flags any apparent court-representation, accountant-attestation
  or formal tax-advisory output that strays into reserved
  territory
* Verschoningsrecht (art. 218 Sv) confers a procedural privilege
  beyond ordinary AVG confidentiality; LLM providers handling
  privileged-profession data are bound by enhanced confidentiality
  clauses
* Wta + ViO independence regime applies to AFM-licensed audit
  organisations; the Dutch OOB regime requires EU-Audit Regulation
  537/2014 contractual posture
* Wwft supervisory split is unusual: BFT supervises tax advisors,
  NBA supervises accountants, Dekens supervise lawyers — Cyrenza
  audit-rights clauses cover all four
* AP (Autoriteit Persoonsgegevens) coordinates with RDI for AI
  Act supervision in the Netherlands; this is the Dutch
  distinctive governance layer
* Frankfurt + Dublin are default regions for Dutch tenants;
  Amsterdam direct hosting projected 2027; BIO pathway required
  for public-sector consulting

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Matter-level isolation + Information Barriers (Chinese walls)
  for conflict management — critical for audit / advisory split
  inside Wta-licensed audit firms
* Default hosting in `eu-central-1` (Frankfurt) + `eu-west-1`
  (Dublin); EU-only by default
* Foundation model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to
  source

**Contractual representations:**

* Verwerkersovereenkomst under Art. 28 AVG + criminal-confidentiality
  clause (art. 272 Sr) for LLM providers handling
  verschoningsrecht-covered data
* Hosting commitment in chosen region; no transfer outside EU
  without explicit opt-in
* No reuse of tenant data for training (foundation models OR
  Cyrenza)
* Annual client right-to-audit + ad-hoc audit rights + audit access
  for NBA / AFM / NOvA / BFT supervisory bodies on request
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees for pure consulting;
  no cap for tuchtrechtelijk verwijtbare fouten on statutory
  audit mandates; uncapped for breach of professional
  confidentiality + personal data breaches

**Status:** DRAFT — outside Dutch regulated-professions counsel
review pending. Verification checklist (15 items) provided in
section 12.

**Date:** May 2026
