> **QUARANTINED — NOT CUSTOMER-READY OR ASSURANCE EVIDENCE.**

# Cyrenza — Konformität für deutsche Gewerbeimmobilien-Akteure (Investoren, Asset Manager, Makler, Property Manager)

**Status:** ENTWURF (vor Verteilung an Kunden durch deutschen
Wirtschaftsanwalt mit Schwerpunkt Immobilienrecht + Steuerrecht +
Datenschutz zu prüfen)
**Stand:** Mai 2026
**Geltungsbereich:** Cyrenza-Plattform-Konformität für deutsche
Gewerbeimmobilien-Akteure — institutionelle Investoren (offene und
geschlossene Immobilien-Spezialfonds nach KAGB; G-REIT nach REITG);
Asset Manager und Investment Manager; Gewerbe-Maklerunternehmen
(Verpflichtete nach § 2 Abs. 1 Nr. 14 GwG); Property Manager;
Projektentwickler; Bestandshalter
**Zielgruppe:** CISO / Datenschutzbeauftragter (DSB) / Geschäfts-
führer / Compliance-Officer / Geldwäschebeauftragter (GwB) der
Mandantenfirma; Inhouse-Jurist, der KI-Lösungen evaluiert; externer
Wirtschaftsprüfer; BaFin-Auditor (für KAGB-regulierte Vehikel)

---

## 1. Zusammenfassung

Dieses Dokument beschreibt die Konformitätsposition von Cyrenza
hinsichtlich der regulatorischen, steuerlichen und beruflichen
Anforderungen, die für deutsche Gewerbeimmobilien-Akteure bei
Nutzung einer KI-Plattform zur Erstellung von
Investmentmemoranden, Underwriting-Modellen, Mietvertragsanalysen,
Due-Diligence-Berichten und sonstigen Arbeitsprodukten gelten.

Cyrenza bietet eine SaaS-Plattform für generative KI mit branchen-
spezifischer Spezialisierung — der Bereich Gewerbeimmobilien wird
durch zehn Spezialagenten abgedeckt (CRE Acquisition, CRE
Underwriting, CRE Asset Management, Investment Memorandum, Lease
Abstraction, Tenant Credit Analysis, Property Valuation, Market
Analysis, Capital Markets Advisory, Portfolio Strategy), unter
Aufsicht des spezialisierten Professional-output review serviceen
`cre-professional-output-review`.

**Regulatorische und berufliche Bezugsrahmen:**

1. **BGB (Bürgerliches Gesetzbuch)** — Sachenrecht (§§ 854-1296),
   insbesondere Eigentumsübertragung an Grundstücken (§§ 873-928),
   notarielle Beurkundung (§ 311b), Hypothek + Grundschuld
   (§§ 1113-1190); Mietrecht (§§ 535-580a, mit § 578 für
   Gewerberaummiete)
2. **GBO (Grundbuchordnung)** — Grundbuchverfahren + Eintragungen
3. **GrEStG (Grunderwerbsteuergesetz)** — Realsteuerrecht der
   Bundesländer
4. **BauGB (Baugesetzbuch)** + **Landesbauordnungen (LBO)** —
   Bauplanungs- und Bauordnungsrecht
5. **BBodSchG (Bundesbodenschutzgesetz)** — Altlasten + Boden-
   verunreinigung
6. **BImSchG (Bundes-Immissionsschutzgesetz)** — Emissionen +
   Anlagengenehmigungen
7. **WHG (Wasserhaushaltsgesetz)** — Wasserrecht
8. **GEG (Gebäudeenergiegesetz, in Kraft seit 2020)** —
   Energieausweis + energetische Sanierungspflichten
9. **KAGB (Kapitalanlagegesetzbuch)** — Investmentfondsgesetz für
   Spezialfonds + offene Immobilienfonds
10. **REITG (REIT-Gesetz, in Kraft seit 2007)** — G-REIT-Regime
11. **GwG (Geldwäschegesetz)** — insbesondere § 2 Abs. 1 Nr. 14
    (Immobilienmakler) + § 2 Abs. 1 Nr. 16 (Vermittler bei
    Mietverträgen ab Schwellenwert)
12. **AWG / AWV (Außenwirtschaftsgesetz / Außenwirtschaftsverordnung)**
    — Investitionsprüfung für ausländische Investoren
13. **DSGVO + BDSG** — Datenschutz (siehe DE Legal Compliance Pack)
14. **Verordnung (EU) 2024/1689 (KI-Verordnung)** — siehe DE Legal
    Compliance Pack

---

## 2. Eigentumsübertragung + Notarielle Anforderungen
(§ 873 + § 925 + § 311b BGB)

### 2.1 Konstitutive Eintragung im Grundbuch

Der Eigentumserwerb an einem Grundstück erfolgt nach **deutschem
Sachenrecht** durch:

1. **Auflassung** — dingliche Einigung der Vertragsparteien über
   den Eigentumsübergang (§ 925 BGB); muss vor einem Notar
   erklärt werden
2. **Eintragung im Grundbuch** — konstitutiv (§ 873 BGB); vor
   Eintragung ist der Eigentumsübergang noch nicht erfolgt
3. **Vormerkung** — sichert den Übertragungsanspruch des Käufers
   zwischen Beurkundung und Eintragung (§ 883 BGB); im
   Praxisstandard

Der schuldrechtliche Kaufvertrag (§ 433 BGB) und die
sachenrechtliche Auflassung sind getrennt — Trennungsprinzip /
Abstraktionsprinzip.

### 2.2 Notarielle Beurkundungspflicht (§ 311b BGB)

**§ 311b Abs. 1 Satz 1 BGB:** Verträge, durch die sich der eine
Teil verpflichtet, das Eigentum an einem Grundstück zu übertragen
oder zu erwerben, müssen **notariell beurkundet** werden.
Verstoßen sie gegen diese Form, sind sie **nichtig** (§ 125 BGB).

Geltungsbereich:
* Grundstückskaufverträge
* Schenkungen von Grundstücken
* Verpflichtungen zur Begründung von Erbbaurechten
* Vorverträge zu vorgenannten Verträgen
* Grundstücksbezogene Auseinandersetzungsverträge

**Auswirkungen auf Cyrenza-Einsatz:** Cyrenza-erstellte Vertrags-
entwürfe (LOI, Term Sheets, Vorverträge, Kaufvertragsmanuskripte)
sind reine **Dokumenten-Vorbereitung** — die rechtsverbindliche
Beurkundung erfolgt durch einen unabhängigen Notar. Der spezialisierte
Professional-output review service `cre-professional-output-review` markiert jedes
Memo, das die Beurkundungspflicht übersieht, als **blocking issue**.

### 2.3 Auflassungsvormerkung-Praxis

In der Praxis erfolgt zwischen Beurkundung und Eintragung eine
zeitliche Lücke (typischerweise 4-12 Wochen). Schutz erfolgt über:

* **Vormerkung** — geschützte Rangstellung des Käufers
* **Notaranderkonto** — Treuhandzahlungsabwicklung
* **Lastenfreistellungserklärungen** der Gläubiger des Verkäufers

Cyrenza-Templates für Kaufvertragsentwürfe enthalten standardmäßig
Vormerkungs- + Treuhand-Klauseln zur notariellen Prüfung.

---

## 3. Grundbuch + Rechtliche Due Diligence

### 3.1 Grundbuchführung + Drei Abteilungen

Das Grundbuch wird vom **Amtsgericht** (Grundbuchamt) ordnungs-
gemäß geführt und gliedert sich in:

* **Bestandsverzeichnis** — Grundstücksbeschreibung
* **Abteilung I (Eigentum)** — Eigentümer + Eigentums-Überträge
* **Abteilung II (Lasten + Beschränkungen)** — Dienstbarkeiten,
  Wohnrechte, Vorkaufsrechte, Verfügungsbeschränkungen, Vormerkungen
* **Abteilung III (Hypotheken + Grundschulden + Rentenschulden)**
  — dingliche Sicherheiten

### 3.2 Öffentlicher Glaube des Grundbuchs (§ 891 + § 892 BGB)

Eine Eintragung im Grundbuch wird zugunsten desjenigen, für den
sie erfolgt ist, vermutet (§ 891 BGB). Ein gutgläubiger Erwerber
wird in seinem Vertrauen auf das Grundbuch geschützt (§ 892 BGB)
— **Title Insurance ist daher in Deutschland nicht marktüblich**;
der öffentliche Glaube tritt funktional an deren Stelle.

### 3.3 Cyrenza-Beitrag zur rechtlichen Due Diligence

Cyrenza-Agenten unterstützen:
* **Grundbuchauszug-Analyse** — automatisierte Strukturierung der
  drei Abteilungen + Belastungs-Identifikation
* **Erbbaurechts-Analyse** — separater Erbbaugrundbuch-Auszug;
  Restlaufzeit + Heimfallregelungen + Erbbauzins-Anpassung
* **Dienstbarkeiten-Bewertung** — Wegerechte, Leitungsrechte,
  Wohnrechte; Auswirkung auf Verkehrswert
* **Vorkaufsrechte** — gemeindliches Vorkaufsrecht (§§ 24-28 BauGB);
  privates Vorkaufsrecht (§§ 1094 ff. BGB)

**WICHTIG:** Cyrenza ersetzt nicht die Beurteilung des Notars
oder des Wirtschaftsanwalts. Die Bewertung der rechtlichen
Risiken bleibt beim mandatierten Berufsträger.

---

## 4. Grunderwerbsteuer (GrEStG) + Share-Deal-Strukturierung

### 4.1 GrEStG-Sätze nach Bundesland

Die Grunderwerbsteuer wird auf Bundesebene geregelt (GrEStG), die
Sätze werden jedoch **von den Ländern** festgesetzt. Aktuelle Sätze
(Stand 2026, jährlich zu verifizieren):

| Bundesland | Satz |
|---|---|
| Bayern, Sachsen | 3,5 % |
| Hamburg | 4,5 % |
| Bremen, Niedersachsen, Rheinland-Pfalz, Sachsen-Anhalt | 5 % |
| Baden-Württemberg, Berlin, Hessen, Mecklenburg-Vorpommern | 5–6 % |
| Brandenburg, Nordrhein-Westfalen, Saarland, Schleswig-Holstein,
  Thüringen | 6,5 % |

Die GrESt ist typischerweise die größte einzelne Transaktionskosten-
position nach Maklergebühren — die Bundeslandwahl ist für
gewerbliche Investoren materiell.

### 4.2 Asset-Deal vs. Share-Deal (§ 1 GrEStG)

* **§ 1 Abs. 1 Nr. 1 GrEStG** — Asset-Deal: Übertragung des
  Grundstücks selbst
* **§ 1 Abs. 2a GrEStG** — Personengesellschaft: ≥ 90 % der Anteile
  innerhalb von 10 Jahren auf neue Gesellschafter
* **§ 1 Abs. 2b GrEStG (in Kraft seit 01.07.2021)** — Kapital-
  gesellschaft: ≥ 90 % der Anteile innerhalb von 10 Jahren auf
  neue Gesellschafter (analog zur Personengesellschaft)
* **§ 1 Abs. 3 GrEStG** — mittelbarer Erwerb: ≥ 90 % der Anteile
  einer grundbesitzhaltenden Gesellschaft

**Reform 2021 (GrEStG-Novelle):** Schwelle reduziert von 95 % auf
90 %; Beobachtungszeitraum ausgeweitet von 5 auf 10 Jahre. Die
Reform hat klassische Share-Deal-Strukturen erheblich verteuert.

### 4.3 Konzernklausel (§ 6a GrEStG)

Konzerninterne Umstrukturierungen können unter strengen Voraus-
setzungen steuerfrei sein:
* 95 %-Beherrschung + 5-jährige Vor- und Nachhaltefrist
* BFH-Rechtsprechung bestätigt restriktive Auslegung
* § 42 AO Missbrauchsklausel als parallele Eingriffsnorm

**Reviewer-Pflichtprüfung:** Jedes Investment-Memo zu deutschem
Asset oder Share-Deal-Erwerb muss die GrESt-Auswirkung explizit
adressieren — Schweigen ist ein **major issue**.

---

## 5. Gewerbeimmobilien-Mietrecht (Gewerberaummiete)

### 5.1 Gesetzlicher Rahmen

Die Gewerberaummiete wird primär durch das BGB geregelt, mit
deutlich geringerem Mieterschutz als Wohnraummiete:

* **§§ 535-580a BGB** — allgemeines Mietrecht
* **§ 578 BGB** — partielle Anwendbarkeit auf Gewerberaummiete
* **§ 550 BGB** — Schriftformerfordernis für Mietverträge mit
  Laufzeit > 1 Jahr

Anders als bei Wohnraum gibt es **kein Mietpreisbremsen-
Pendant** und **keine besonderen Kündigungsschutzvorschriften** für
Gewerberäume — die Vertragsfreiheit dominiert.

### 5.2 Schriftform (§ 550 BGB) — Schriftformproblematik

§ 550 BGB verlangt für Mietverträge mit Laufzeit von mehr als
einem Jahr **Schriftform**. Bei Verstoß:

* Vertrag ist **nicht** unwirksam
* Vertrag wird auf **unbestimmte Zeit** umgewandelt
* Damit ordentliche **Kündigung nach gesetzlichen Fristen** möglich
  (§ 580a BGB — typischerweise 6 Monate zum Quartalsende)

Folge: **massiver Wertverlust** bei vorzeitig kündbarem Mietvertrag.
Die "Schriftformproblematik" ist eines der wichtigsten Risiken im
deutschen CRE-Underwriting.

**Cyrenza-Reviewer-Pflicht:** Jedes Lease-Abstraktions- oder
Underwriting-Memo zu deutscher Gewerbeimmobilie muss den
Schriftformstatus explizit ausweisen — Schweigen ist ein
**major issue**.

### 5.3 Indexmiete + Wertsicherungsklauseln

* **VPI-Indexierung** (Verbraucherpreisindex) Standard
* **Preisklauselgesetz (PrKG)** — Anti-Inflations-Regelung;
  Genehmigungspflicht historisch (jetzt liberalisiert für VPI-
  basierte Klauseln mit ≥ 10-Jahres-Laufzeit)
* **Wertsicherung** durch Schwellenwertklauseln + Anpassungs-
  klauseln

### 5.4 Nebenkosten + Betriebskosten (BetrKV)

* **Kaltmiete** — Grundmiete
* **Warmmiete** — inklusive Nebenkosten
* **BetrKV (Betriebskostenverordnung)** — abschließender Katalog
  der umlegbaren Kosten (auf Wohnraum direkt anwendbar; auf
  Gewerberaum mit Vereinbarung)

---

## 6. Steuerlicher Rahmen — Laufende Besteuerung

### 6.1 Grundsteuer

* **Bundesgesetz** + **Landesregelungen** seit Grundsteuerreform
  (Bundesverfassungsgericht 2018 → Reform 2019; in Kraft seit
  01.01.2025)
* Bundesländer mit Bundesmodell vs. Bayern (Flächenmodell) +
  Baden-Württemberg (modifiziertes Bodenwertmodell) + Hamburg /
  Hessen / Niedersachsen (eigene Modelle)
* Hebesätze gemeindlich festgesetzt — erhebliche Streuung

### 6.2 Körperschaftsteuer + Gewerbesteuer

* **KStG-Satz 15 %** + Solidaritätszuschlag 5,5 %
* **GewSt-Hebesätze** gemeindlich; effektive Belastung typisch
  14-17 %
* **Erweiterte Kürzung für Grundstücksunternehmen (§ 9 Nr. 1
  Satz 2 GewStG)** — kritisch für Bestandshalter; befreit von GewSt
  auf Grundstückseinnahmen, Voraussetzungen streng zu prüfen

### 6.3 Umsatzsteuer (USt)

* **Vermietung von Gewerbeimmobilien** — steuerbefreit nach
  § 4 Nr. 12 a) UStG
* **Optierung zur Steuerpflicht (§ 9 UStG)** — bei Vermietung an
  vorsteuerabzugsberechtigte Unternehmer; ermöglicht
  Vorsteuerabzug aus Investitionen
* **Veräußerung** — Geschäftsveräußerung im Ganzen (§ 1 Abs. 1a
  UStG) für vermietete Bestandsobjekte typischerweise nicht
  steuerbar

### 6.4 G-REIT-Regime (REITG)

* **G-REIT (German REIT)** — REIT-Gesetz vom 28.05.2007
* Voraussetzungen: REIT-AG; Börsennotierung; ≥ 75 % Aktiva +
  Erträge aus Immobilien; ≥ 90 % Gewinnausschüttung; max. 49 %
  Einzelaktionärsbesitz
* **Wohnimmobilien ausgeschlossen** (Mietpreisbremsen-Politik) —
  G-REIT auf Gewerbe fokussiert
* Steuerbefreiung auf REIT-Ebene; volle Besteuerung beim
  Anteilseigner

---

## 7. Bauplanungs- + Umweltrecht

### 7.1 Bauplanungsrecht (BauGB)

* **Bauleitplanung** — Flächennutzungsplan (vorbereitend) +
  Bebauungsplan (verbindlich)
* **§ 30 BauGB** — qualifizierter Bebauungsplan
* **§ 34 BauGB** — Innenbereich (Einfügen in nähere Umgebung)
* **§ 35 BauGB** — Außenbereich (privilegierte + sonstige Vorhaben;
  restriktiv)
* **Vorhaben- und Erschließungspläne (§ 12 BauGB)** — Investoren-
  initiierte Planung

### 7.2 Bauordnungsrecht (Landesbauordnungen)

Jedes Bundesland hat eigene LBO (Landesbauordnung) — formelle
Anforderungen an Baugenehmigungen, Abstandsflächen, Brandschutz,
Stellplätze. Erhebliche Variation.

### 7.3 Umweltrecht

* **BBodSchG** — Bodenschutz; Sanierungspflicht bei Altlasten;
  Veranlasser-Prinzip + Zustands-/Verhaltensstörer-Haftung
  (§ 4 BBodSchG)
* **BImSchG** — Anlagengenehmigung für emissionsrelevante
  Nutzungen
* **WHG** — Wasserschutz; Wasserschutzgebiete; Einleitungs-
  genehmigungen
* **GEG (Gebäudeenergiegesetz)** — Energieausweis bei Verkauf +
  Vermietung; energetische Sanierungspflicht; Heizungstausch-
  Anforderungen (Reform 2024)

### 7.4 Cyrenza-Beitrag

CRE-Agenten markieren in jedem Investment-Memo:
* Bebauungsplan-Status + Nutzungsrechte
* Altlastenverdacht aus Vornutzungs-Analyse
* GEG-Konformität + Sanierungsbedarf

---

## 8. Investitionsprüfung für ausländische Investoren (AWG / AWV)

### 8.1 Geltungsbereich

Das **Außenwirtschaftsgesetz (AWG)** in Verbindung mit der
**Außenwirtschaftsverordnung (AWV)** ermächtigt das BMWK
(Bundesministerium für Wirtschaft und Klimaschutz), den Erwerb
deutscher Unternehmen durch Investoren aus Drittstaaten zu prüfen
und gegebenenfalls zu untersagen.

* **Sektorübergreifende Prüfung (§ 55 AWV)** — bei ≥ 25 %
  Stimmrechtsanteil eines Nicht-EU-Investors an deutschem
  Unternehmen
* **Sektorspezifische Prüfung (§ 60 AWV)** — bei verteidigungs-
  oder sicherheitsrelevanten Sektoren ab ≥ 10 % Schwelle

### 8.2 CRE-spezifische Berührungspunkte

Reine Immobilieninvestitionen sind grundsätzlich **außerhalb** des
AWG-Anwendungsbereichs. Aber:
* Erwerb eines deutschen Asset Managers oder REIT-Manager
* Erwerb von Immobilien mit kritischer Infrastruktur (Rechenzentren,
  Energieanlagen, Telekommunikation, Häfen, Flughäfen)
* Anlagen in Sicherheitsbereichen

**Cyrenza-Beitrag:** AWG-Risikoflag in jedem Investment-Memo zu
ausländischem Erwerber; Empfehlung der freiwilligen Unbedenklich-
keitsbescheinigung (§ 58 AWV) bei Grenzfällen.

---

## 9. Geldwäschebekämpfung für Immobilienakteure (GwG)

### 9.1 Verpflichtete im Sinne des GwG

Im Bereich Gewerbeimmobilien sind Verpflichtete im Sinne des
**§ 2 Abs. 1 GwG**:

* **§ 2 Abs. 1 Nr. 14 GwG** — Immobilienmakler bei Vermittlung
  von Kauf-/Verkaufsverträgen sowie Mietverträgen mit
  Monatsmiete ≥ 10.000 EUR
* **§ 2 Abs. 1 Nr. 16 GwG** — Vermittler bei Mietverträgen ab
  Schwellenwert
* **Notare** (separate Berufsregelungen — § 2 Abs. 1 Nr. 10 GwG)

### 9.2 KYC + Sorgfaltspflichten (§§ 10 ff. GwG)

* **Identifizierung des Vertragspartners** + des wirtschaftlich
  Berechtigten (§ 11 + § 3 GwG)
* **Risikobasierter Ansatz** (§ 4 GwG) — drei Stufen
* **Verstärkte Sorgfaltspflichten** (§ 15 GwG) — bei PEP, Hochrisiko-
  Drittstaaten, ungewöhnlichen Transaktionen
* **Vereinfachte Sorgfaltspflichten** (§ 14 GwG) — bei niedrigen
  Risiken
* **Verdachtsmeldung an FIU** (§ 43 GwG) — Pflicht bei Verdacht
  auf Geldwäsche / Terrorismusfinanzierung

### 9.3 Aufbewahrungsfrist (§ 8 GwG)

Verpflichtete müssen die Identifizierungs- und Transaktions-
dokumente **5 Jahre** aufbewahren — Beginn:
* Identifizierung: ab Beendigung der Geschäftsbeziehung
* Einzeltransaktion: ab Durchführung

Cyrenza konfiguriert für deutsche CRE-Mandanten standardmäßig
**5-Jahres-Aufbewahrung** für KYC-Akten + Sorgfaltsdokumente +
Verdachtsmeldungs-Belege, mit Sperrung gegen vorzeitige Löschung.

### 9.4 Aufsichtsbehörde

* **BaFin** für Finanzinstitute (Bank- + Versicherungssektor)
* **Länderaufsicht** für Immobilienmakler (Gewerbeämter / nach
  Landesrecht zuständige Behörden)
* **FIU (Financial Intelligence Unit)** — Verdachtsmeldungen

### 9.5 Cyrenza-Beitrag zur GwG-Compliance

* `cre-acquisition` und `cre-tenant-credit` Agenten erstellen
  strukturierte KYC-Akten für Käufer / Verkäufer / Mieter
* PEP-Screening + Sanktionslisten-Filter (EU + OFAC + UN)
* Risikoklassifizierung des Vertragspartners
* Audit-Trail jeder durchgeführten Sorgfaltsprüfung

**WICHTIG:** Cyrenza ersetzt nicht die Beurteilung des Geldwäsche-
beauftragten hinsichtlich der Qualifizierung einer Situation als
verdächtig.

---

## 10. KI-Verordnung (EU AI Act) — CRE-Spezifika

### 10.1 Anwendung auf CRE-Akteure

EU KI-Verordnung 2024/1689 — Risikoklassifizierung relevant:

* **PropTech KI mit automatischer Mietpreis-Festsetzung** —
  potentiell als algorithmische Preisbildung mit DSGVO-Bezug
* **KI-Bewertungstools (AVM, Automated Valuation Models)** —
  Beurteilungs-KI; nicht per se Hochrisiko, aber DSGVO + BaFin-
  Modellrisiko-Erwartungen relevant für KAGB-Vehikel
* **KI-Tenant-Screening** — wenn auf Mieter-Bonität gerichtet,
  potentiell **Hochrisiko nach Anhang III Nr. 5(b)** (Kredit-
  würdigkeit) — siehe Reviewer-Hinweise

### 10.2 Cyrenza-Position

* **Cyrenza ist GPAI-Integrator (Art. 25)** — keine eigene
  Hochrisiko-Klassifizierung
* **Anwender (Deployer)** der Cyrenza-Plattform für Tenant-
  Screening / Mietpreis-Festsetzung kann Hochrisiko-Klassifizierung
  treffen — dann gelten zusätzliche Pflichten:
  * Folgenabschätzung der Grundrechte (FRIA, Art. 27)
  * Menschliche Aufsicht (Art. 14)
  * Dokumentation schwerwiegender Vorfälle (Art. 73)

---

## 11. Datenresidenz + Hosting

### 11.1 Verfügbare Regionen

* **Frankfurt** — `eu-central-1` (Standard für deutsche Mandanten)
* **Paris** — `eu-west-3` (Option)
* **Dublin** — `eu-west-1` (Option)
* **Frankfurt + Backup-Region** — Hochverfügbarkeitsoption

### 11.2 Datenübertragung außerhalb der EU

Per Standard keine Datenübertragung außerhalb der EU. Optionen
(mit Tenant-Opt-In via `cross_border_inference_consent`):
* US-FedRAMP-zertifizierte Provider für KI-Inferenz
* Schrems-II-Compliance (TIA + SCCs + zusätzliche technische
  Maßnahmen)

### 11.3 KAGB-Anforderungen für regulierte Vehikel

Spezialfonds + offene Immobilienfonds nach KAGB unterliegen den
**KAIT (Kapitalverwaltungsaufsichtliche Anforderungen an die IT)**
der BaFin — IT-Auslagerung erfordert:
* Risikobewertung
* BaFin-Anzeige bei wesentlicher Auslagerung
* Audit-Rechte für KVG + BaFin
* Exit-Strategie

Cyrenza-DPA enthält Standardklauseln zur KAIT-Konformität.

---

## 12. Zertifizierungen + Audits

* **SOC 2 Type II** — jährliches Audit; Bericht unter NDA verfügbar
* **ISO 27001:2022** — gültig
* **ISO 27018:2019** — gültig
* **BSI C5:2020** (Cloud Computing Compliance Criteria Catalogue)
  — in Beurteilung; Ziel Q3 2026
* **TISAX** — Stufe 3 angestrebt 2027
* **DORA-Konformität** für KAGB-regulierte Mandanten (Verordnung
  (EU) 2022/2554, ab Januar 2025)

---

## 13. Vertragliche Bestimmungen

Im Master Service Agreement (MSA) für deutsche Gewerbeimmobilien-
Akteure:

1. **Auftragsverarbeitungsvertrag (AVV / DPA)** nach Art. 28
   DSGVO + § 62 BDSG
2. **GwG-Mitwirkung** — bei Cyrenza-erstellten KYC-Akten:
   Verfügbarkeit + Audit-Recht des Mandanten + 5-Jahres-Speicherung
3. **KAIT-konforme Auslagerungsvertrag-Klauseln** — für KAGB-
   regulierte Mandanten (BaFin-Anzeige, Prüfungsrechte, Subunter-
   nehmer-Notifikation, Exit-Strategie)
4. **Daten-Lokalisierung** — Standard Frankfurt; vertraglich
   verbindlich
5. **DORA-Vertragsbestandteile** — für KAGB-regulierte Mandanten
6. **Audit-Rechte** — jährlich durch Mandant + ad-hoc bei
   begründetem Anlass
7. **Beendigungsrechte** + **Daten-Portabilität** + **Übergabe**
8. **Versicherung** — Berufshaftpflicht + Cyber + Daten-Lecks

---

## 14. Verifizierungsliste für externen Wirtschaftsanwalt

| # | Prüfpunkt | Status |
|---|---|---|
| 1 | Genauigkeit der BGB / GBO-Verweise zu Eigentumsübertragung + Notarialform | Zu prüfen |
| 2 | Aktualität der GrEStG-Sätze nach Bundesland (jährliche Verifikation) | Zu prüfen |
| 3 | Konsistenz mit GrEStG-Novelle 2021 (90 %-Schwelle, 10-Jahres-Beobachtungszeitraum, § 1 Abs. 2b) | Zu prüfen |
| 4 | Korrektheit der Schriftformproblematik-Darstellung (§ 550 BGB) | Zu prüfen |
| 5 | Konsistenz mit aktueller BetrKV-Praxis bei Gewerberaummiete | Zu prüfen |
| 6 | Genauigkeit der erweiterten Kürzung für Grundstücksunternehmen (§ 9 Nr. 1 Satz 2 GewStG) | Zu prüfen |
| 7 | Korrektheit der GEG-Anforderungen (Reform 2024) | Zu prüfen |
| 8 | Genauigkeit der AWG / AWV-Investitionsprüfungs-Schwellen | Zu prüfen |
| 9 | Konsistenz mit GwG-Verpflichteten-Schwellen für Immobilienmakler (§ 2 Abs. 1 Nr. 14) + 10.000 EUR Mietschwelle | Zu prüfen |
| 10 | 5-Jahres-Aufbewahrungsfrist (§ 8 GwG) korrekt konfiguriert | Zu prüfen |
| 11 | Angemessenheit der KI-Verordnungs-Konformität für CRE-Anwendungen (Tenant Screening, AVM) | Zu prüfen |
| 12 | KAIT-Konformität für KAGB-regulierte Mandanten | Zu prüfen |
| 13 | DORA-Vertragsbestandteile (für KAGB-regulierte Mandanten) | Zu prüfen |
| 14 | Validierung der MSA-Vertragsbestimmungen (Haftungsbeschränkung, Versicherung) | Zu prüfen |
| 15 | Cross-Border-Datenübertragungsschutz (DE-US-Datenflüsse für US-Modellanbieter) | Zu prüfen |

---

## 15. Anhänge

### Anhang A — Glossar

* **AVM** — Automated Valuation Model
* **AWG / AWV** — Außenwirtschaftsgesetz / -verordnung
* **BBodSchG** — Bundesbodenschutzgesetz
* **BetrKV** — Betriebskostenverordnung
* **BGB** — Bürgerliches Gesetzbuch
* **BImSchG** — Bundes-Immissionsschutzgesetz
* **BMWK** — Bundesministerium für Wirtschaft und Klimaschutz
* **BSI C5** — Cloud Computing Compliance Criteria Catalogue (BSI)
* **DORA** — Digital Operational Resilience Act
* **DPA** — Data Processing Agreement / Auftragsverarbeitungsvertrag
* **DSB** — Datenschutzbeauftragter
* **DSGVO + BDSG** — Datenschutz-Grundverordnung + Bundesdaten-
  schutzgesetz
* **FIU** — Financial Intelligence Unit Deutschland
* **G-REIT** — Deutscher Real-Estate-Investment-Trust
* **GBO** — Grundbuchordnung
* **GEG** — Gebäudeenergiegesetz
* **GewSt** — Gewerbesteuer
* **GrESt / GrEStG** — Grunderwerbsteuer / -gesetz
* **GwB** — Geldwäschebeauftragter
* **GwG** — Geldwäschegesetz
* **KAGB** — Kapitalanlagegesetzbuch
* **KAIT** — Kapitalverwaltungsaufsichtliche Anforderungen an die IT
* **KStG** — Körperschaftsteuergesetz
* **KVG** — Kapitalverwaltungsgesellschaft
* **LBO** — Landesbauordnung
* **PEP** — politisch exponierte Person
* **PrKG** — Preisklauselgesetz
* **PROV** — Provenance-Marker (Cyrenza-Quellen-Tracking)
* **RETT** — Real Estate Transfer Tax (Grunderwerbsteuer)
* **REITG** — REIT-Gesetz
* **TIA** — Transfer Impact Assessment
* **USt / UStG** — Umsatzsteuer / -gesetz
* **VPI** — Verbraucherpreisindex
* **WHG** — Wasserhaushaltsgesetz

### Anhang B — Kontakte

* **Cyrenza-DSB** — im DPA mitgeteilt
* **Cyrenza-Sicherheitsteam** — im Rahmenvertrag mitgeteilt
* **Notfallverfahren (Sicherheitsvorfall)** — 24/7-Hotline im DPA
  mitgeteilt

---

## English Summary

This document is the German Commercial Real Estate compliance
narrative for Cyrenza, the AI platform serving German CRE actors —
institutional investors (KAGB-regulated open-ended and special
real-estate funds; G-REITs); asset managers; commercial real-estate
brokers (AML obligated entities under § 2(1) No. 14 GwG); property
managers; developers; long-term holders.

**Frameworks addressed:**

1. **Property law** — BGB §§ 873/925 (transfer requires notarial
   declaration of conveyance plus Grundbuch registration);
   § 311b BGB (notarial deed mandatory for property purchase
   contracts; void if not notarised); GBO (land-register
   procedure)
2. **Land register + good faith** — Grundbuch organised in three
   divisions (ownership / encumbrances / mortgages); §§ 891-892 BGB
   public-faith doctrine — title insurance NOT customary in
   Germany (functional substitute via good-faith protection)
3. **Real Estate Transfer Tax** — GrEStG; rates set by Länder
   ranging 3.5 % (Bavaria, Saxony) to 6.5 % (NRW, Brandenburg, etc.);
   § 1(2b) GrEStG (in force 01.07.2021) — share-deal anti-
   avoidance reform reduced threshold from 95 % to 90 % and
   extended look-back from 5 to 10 years
4. **Commercial leases (Gewerberaummiete)** — BGB §§ 535-580a +
   § 578; § 550 BGB written-form requirement (Schriftform-
   problematik) — breach converts long-term lease to indefinite
   terminable on statutory notice; major valuation issue
5. **Tax framework** — Grundsteuerreform 2025 (constitutional
   reform); § 9 No. 1 sentence 2 GewStG extended deduction for
   property-holding companies; § 4 No. 12(a) UStG VAT-exempt
   commercial leases with § 9 UStG opt-in
6. **Planning + environmental** — BauGB federal framework + state
   Landesbauordnungen; BBodSchG soil-contamination liability;
   GEG (Building Energy Act) — 2024 reform on heating systems
7. **Foreign investment screening** — AWG / AWV screening regime;
   sectoral 10 % threshold, cross-sector 25 % threshold;
   CRE-specific touchpoints (data centres, critical infrastructure)
8. **AML for CRE** — § 2(1) No. 14 GwG: brokers obligated above
   EUR 10,000 monthly rent threshold; 5-year retention
   under § 8 GwG; FIU reporting
9. **G-REIT regime** — REITG (in force 2007); residential property
   excluded; 75 % asset/income test; 90 % distribution; max 49 %
   single-shareholder ownership
10. **AI Act** — credit-scoring (Annex III §5(b)) potentially
    triggered by tenant-screening AI; FRIA + human oversight +
    serious-incident documentation required for deployers
11. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO
    27018:2019; BSI C5:2020 target Q3 2026; TISAX Level 3 target
    2027; DORA contract clauses for KAGB-regulated mandates

**Germany-specific notes:**

* Frankfurt (`eu-central-1`) is default region for German tenants;
  cross-border to US blocked by default
* Title insurance not customary; Grundbuch öffentlicher Glaube
  serves as functional substitute
* GrESt is typically the largest single transaction cost after
  brokerage; share-deal structuring heavily restricted post-2021
* Schriftform compliance is the single most important lease-
  underwriting issue for German commercial property
* CRE professional-output review service `cre-professional-output-review`
  enforces DE-specific blocking / major issues at synthesis time

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Frankfurt hosting default; EU-only by default
* 5-year retention for AML / KYC artefacts (broker-obligated
  entities under § 2(1) No. 14 GwG)
* Foundation model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to
  source

**Contractual representations:**

* DPA aligned with Art. 28 GDPR + § 62 BDSG
* KAIT-compliant outsourcing clauses for KAGB-regulated tenants
* DORA-compliant clauses for KAGB-regulated tenants from
  January 2025
* Hosting commitment in Frankfurt; no transfer outside EU without
  explicit opt-in
* No reuse of tenant data for training (foundation models OR
  Cyrenza)
* Annual client right-to-audit + ad-hoc audit rights
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for AML breach
  + personal data breaches

**Status:** DRAFT — outside German real-estate / tax / data-
protection counsel review pending. Verification checklist
(15 items) provided in section 14.

**Date:** May 2026
