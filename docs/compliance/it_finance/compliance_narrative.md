# Cyrenza — Conformità per i prestatori italiani di servizi finanziari (banche d'investimento, asset management, PE/VC)

**Stato:** BOZZA (da validare con avvocato italiano specializzato in
diritto bancario, finanziario e protezione dei dati prima della
distribuzione ai clienti)
**Data della bozza:** Maggio 2026
**Ambito:** Conformità della piattaforma Cyrenza per i prestatori
italiani di servizi finanziari sottoposti alla vigilanza Consob
(Commissione Nazionale per le Società e la Borsa) e Banca d'Italia —
banche d'investimento (imprese di investimento — SIM), società di
gestione del risparmio (SGR), società di intermediazione mobiliare,
fondi di Private Equity / Venture Capital, boutique M&A, advisor di
corporate finance
**Audience target:** RSI / DPO / Amministratore Delegato / Responsabile
della Funzione di Conformità (Compliance Officer); giurista interno
che valuta soluzioni di IA; revisore legale dei conti; ispettore
Consob / Banca d'Italia

---

## 1. Sintesi esecutiva

Il presente documento descrive il posizionamento di conformità di
Cyrenza rispetto alle esigenze regolatorie e professionali applicabili
ai prestatori italiani di servizi finanziari che utilizzino una
piattaforma di intelligenza artificiale per la produzione di
prestazioni finanziarie destinate ai propri clienti.

Cyrenza fornisce una piattaforma SaaS di IA generativa specializzata
per verticali (legale, finanza, assicurazioni, immobiliare commerciale,
immobiliare residenziale, consulenza, marketing, operazioni aziendali)
con oltre 187 agenti specialisti.

**Quadri regolatori e professionali di riferimento:**

1. **D.Lgs. 24 febbraio 1998, n. 58 — Testo Unico della Finanza
   (TUF)** — quadro maestro del mercato finanziario italiano,
   recepimento di MiFID II + MiFIR; servizi di investimento,
   appello al pubblico risparmio, abuso di mercato, OPA
2. **Regolamento Consob 14 maggio 1999, n. 11971 — Regolamento
   Emittenti** — disciplina applicativa del TUF in materia di emittenti
   quotati, obblighi informativi, comunicazioni al mercato
3. **Regolamento Consob 29 ottobre 2007, n. 16190 + Regolamento
   Consob 15 febbraio 2018, n. 20307 — Regolamento Intermediari** —
   disciplina applicativa del TUF in materia di intermediari, conduct
   of business, requisiti organizzativi, esternalizzazione
4. **D.Lgs. 1° settembre 1993, n. 385 — Testo Unico Bancario (TUB)** —
   disciplina bancaria; vigilanza Banca d'Italia + BCE (MUS)
5. **Regolamento (UE) 596/2014 (MAR — Market Abuse Regulation)** —
   direttamente applicabile; TUF e Regolamento Emittenti forniscono
   la sovrapposizione nazionale
6. **Regolamento (UE) 2017/1129 (Prospectus Regulation)** —
   direttamente applicabile
7. **MiFID II (Direttiva 2014/65/UE) + MiFIR (Regolamento (UE)
   600/2014)** — recepimento in diritto italiano via TUF + Regolamento
   Intermediari Consob
8. **D.Lgs. 21 novembre 2007, n. 231 — Decreto Antiriciclaggio** —
   recepimento delle direttive AMLD; vigilanza Banca d'Italia + Consob
   + IVASS + UIF (Unità di Informazione Finanziaria, presso Banca
   d'Italia)
9. **D.Lgs. 8 giugno 2001, n. 231 — Responsabilità amministrativa
   degli enti** — responsabilità penale-amministrativa delle persone
   giuridiche per reati commessi nel loro interesse o a loro vantaggio;
   considerazione molto rilevante per il mercato italiano (OBBLIGO
   DI MODELLO ORGANIZZATIVO 231 + ORGANISMO DI VIGILANZA — ODV)
10. **Codice di Autodisciplina (Comitato per la Corporate Governance,
    Borsa Italiana — gennaio 2020)** — comply-or-explain per le
    società quotate
11. **Provvedimento Banca d'Italia 25 marzo 2015 + Circolare 285/2013**
    — disposizioni di vigilanza per le banche
12. **Regolamento (UE) 2022/2554 (DORA — Digital Operational Resilience
    Act)** — applicabile dal 17 gennaio 2025; recepimento nazionale
    via Banca d'Italia + Consob + IVASS
13. **GDPR + D.Lgs. 196/2003 (Codice Privacy, modificato dal D.Lgs.
    101/2018)** — protezione dei dati (vedi pack it_legal)
14. **Regolamento (UE) 2024/1689 (Regolamento IA)** — vedi pack
    it_legal + supplemento finanza qui di seguito (Allegato III §5(b)
    credito + §5(c) assicurazioni)

---

## 2. Quadro prudenziale — Consob + Banca d'Italia + IVASS

### 2.1 Architettura di vigilanza italiana

* **Consob (Commissione Nazionale per le Società e la Borsa)** —
  vigilanza sui mercati finanziari, intermediari, emittenti, abuso di
  mercato, OPA
* **Banca d'Italia** — vigilanza prudenziale bancaria; coopera con la
  BCE nel Meccanismo di Vigilanza Unico (MVU/SSM) per le banche
  significative; UIF (Unità di Informazione Finanziaria) è incardinata
  presso Banca d'Italia
* **IVASS (Istituto per la Vigilanza sulle Assicurazioni)** —
  vigilanza assicurativa
* **COVIP** — vigilanza fondi pensione
* **AGCM (Autorità Garante della Concorrenza e del Mercato)** —
  competenza in materia di concorrenza + pratiche commerciali scorrette
* **Garante per la protezione dei dati personali** — protezione dei
  dati personali
* **AgID (Agenzia per l'Italia Digitale)** — coordina l'attuazione
  italiana del Regolamento IA (in attesa di nomina formale come
  autorità nazionale di vigilanza IA)
* Cooperazione Consob-Banca d'Italia formalizzata tramite protocolli
  d'intesa; la BCE supervisiona le banche significative

### 2.2 Implicazioni del deployment di Cyrenza

Cyrenza è progettata come piattaforma di IA che assiste i prestatori
finanziari nella produzione delle loro prestazioni professionali, senza
sostituire la loro responsabilità regolatoria o professionale. Le
prestazioni prodotte con Cyrenza restano quelle del prestatore
finanziario, che ne assume l'integrale responsabilità regolatoria.

**Principali considerazioni regolatorie:**

1. **Esternalizzazione (outsourcing) — art. 6 TUF + Regolamento
   Intermediari Consob + Circolare Banca d'Italia 285/2013 Parte I
   Titolo IV Capitolo 3** — l'utilizzo di Cyrenza può qualificarsi
   come esternalizzazione di funzioni essenziali o importanti a seconda
   dell'ambito. Le EBA Guidelines on Outsourcing Arrangements
   (EBA/GL/2019/02) sono i riferimenti applicabili agli intermediari
   bancari.
   * Valutazione richiesta: l'uso di Cyrenza è "esternalizzazione di
     funzioni essenziali o importanti"?
   * Se sì, Consob / Banca d'Italia dispongono di diritti di audit +
     notifica preventiva + esame dei contratti
   * Cyrenza fornisce un DPA standardizzato con diritti/obblighi
     conformi alle esigenze Consob / Banca d'Italia + EBA Guidelines

2. **Registro delle esternalizzazioni** — secondo le EBA Guidelines +
   ESMA + Circolare Banca d'Italia, tutte le esternalizzazioni
   materiali devono essere iscritte in un registro centrale. Cyrenza
   fornisce un modello di iscrizione + metadati richiesti.

3. **Quadro DORA (da gennaio 2025)** — DORA stabilisce esigenze
   uniformi per la resilienza operativa digitale delle entità
   finanziarie. I contratti Cyrenza (DPA) integrano le clausole
   contrattuali obbligatorie dell'art. 30 DORA:
   * Descrizione precisa di funzioni e servizi ICT forniti
   * Luogo di esecuzione delle funzioni/servizi
   * Condizioni di modifica o risoluzione
   * Sicurezza dell'informazione (integrità, riservatezza)
   * Disponibilità, prestazioni, capacità
   * Cooperazione con le autorità competenti
   * Diritti di accesso, ispezione, audit
   * Notifica degli incidenti ICT gravi
   * Diritto di risoluzione + misure di uscita

4. **Riservatezza + segreto professionale (art. 7 TUB — segreto
   d'ufficio Banca d'Italia ; art. 4 TUF — segreto d'ufficio Consob)**
   — i prestatori finanziari sono soggetti a un segreto professionale
   rafforzato. I meccanismi di Cyrenza (isolamento multi-tenant,
   cifratura, non riutilizzo dei dati per addestramento dei modelli)
   sostengono il rispetto di questo obbligo.

### 2.3 D.Lgs. 231/2001 — Responsabilità amministrativa degli enti

Il **D.Lgs. 231/2001** è una considerazione caratteristica del
mercato italiano, di assoluta rilevanza per gli intermediari
finanziari:

* L'ente risponde penalmente-amministrativamente per reati commessi
  da soggetti apicali o subordinati nel suo interesse o a suo vantaggio
* L'esimente principale è l'adozione + l'efficace attuazione di un
  **Modello Organizzativo 231** + **Organismo di Vigilanza (OdV)**
* Reati presupposto rilevanti per gli intermediari finanziari:
  * Reati di abuso di mercato (art. 25-sexies)
  * Reati tributari (art. 25-quinquiesdecies)
  * Reati di riciclaggio + autoriciclaggio (art. 25-octies)
  * Corruzione tra privati (art. 25-ter, lett. s-bis)
  * Reati informatici (art. 24-bis)
  * Reati di criminalità organizzata (art. 24-ter)
* Il deployment di Cyrenza deve essere considerato nel Modello 231
  come strumento informatico utilizzato in processi sensibili (es.
  M&A, IPO, antiriciclaggio); l'OdV deve poter accedere ai log di
  audit Cyrenza

**Cyrenza supporta:**
* Audit log immutabili a disposizione dell'OdV
* Documentazione dei controlli effettuati (Reviewer agents)
* Tracciabilità delle decisioni e delle fonti (PROV markers)
* Possibilità di estrazione strutturata per ispezioni 231

### 2.4 Aspettative Consob + Banca d'Italia su IA nel settore finanziario

Consob, Banca d'Italia e IVASS hanno formulato aspettative sull'uso
dell'IA nel settore finanziario:

* **Consob — Quaderni di finanza sull'IA + ML** — analisi regolatoria
* **Banca d'Italia — Quaderni di Economia e Finanza + Note di stabilità
  finanziaria** — analisi sistemica e vigilanza
* **IVASS — Lettera al mercato sull'utilizzo di sistemi di IA** —
  governance, validazione, supervisione umana
* **AgID — Linee Guida** sull'uso dell'IA nella PA + linee guida
  sectoriali per il finanziario in elaborazione
* **EIOPA + ESMA + EBA Joint Guidelines** sull'IA nel settore
  finanziario — in elaborazione

Cyrenza supporta:
* **Gestione dei rischi di modello** — marker di provenance (PROV),
  agenti revisori, indicatori di confidenza, registri di audit
* **Spiegabilità** — tutte le affermazioni sono ricondotte alle fonti
* **Supervisione umana** — nessuna decisione puramente automatizzata
  con effetti giuridici / regolatori; tutti gli output richiedono
  verifica umana

---

## 3. Conformità MAR + abuso di mercato

### 3.1 MAR (Regolamento (UE) 596/2014) direttamente applicabile

MAR è direttamente applicabile in Italia; il TUF + Regolamento
Emittenti Consob forniscono i complementi nazionali.

**Aree coperte:**
* Operazioni con informazioni privilegiate (art. 14 + 8 MAR; art.
  184 + 187-bis TUF)
* Informazioni privilegiate + comunicazioni (art. 17 MAR; art. 114
  TUF + art. 65 ss. Regolamento Emittenti)
* Manipolazione del mercato (art. 12 + 15 MAR; art. 185 + 187-ter TUF)
* Operazioni di amministratori e dirigenti (Internal Dealing — art. 19
  MAR + art. 114 TUF + art. 152-sexies ss. Regolamento Emittenti)

### 3.2 Implicazioni per il deployment di Cyrenza

1. **Protezione delle informazioni privilegiate** — durante l'uso di
   Cyrenza per dossier di fusione-acquisizione, IPO, ristrutturazione,
   ecc., si applicano le regole MAR sull'inside information. I
   meccanismi Cyrenza (isolamento multi-tenant, accesso a livello di
   pratica, barriere informative) sostengono la conformità.

2. **Registro degli insider (art. 18 MAR + art. 115-bis TUF)** — i
   prestatori finanziari devono mantenere registri degli insider. I
   log di audit Cyrenza sostengono la documentazione dell'accesso a
   informazioni privilegiate.

3. **Periodi di blocco (closed periods) — art. 19 MAR** — 30 giorni
   prima della pubblicazione del bilancio annuale e semestrale. L'uso
   di Cyrenza per la preparazione di comunicazioni deve tenere conto
   di questi periodi.

4. **Comunicazioni privilegiate — art. 17 MAR + art. 114 TUF** —
   Consob opera tramite il sistema SDIR / NIS (Network Information
   System). L'uso di Cyrenza per preparare comunicazioni deve
   preservare la riservatezza fino alla pubblicazione.

### 3.3 Barriere informative (chinese walls)

Cyrenza fornisce meccanismi nativi per l'implementazione di barriere
informative:

* **Isolamento multi-tenant** a livello di piattaforma (PostgreSQL
  Row-Level Security + isolamento per tenant in Weaviate + cifratura
  per tenant)
* **Accesso a livello di pratica** all'interno dello stesso tenant —
  critico per la separazione dei team consulenziali (es. buy-side vs
  sell-side di un M&A; underwriter vs ricercatore di una IPO)
* **Registro di audit immutabile** — tutti gli accessi cross-pratica
  sono documentati in un registro immutabile
* **Validazione del Compliance Officer + Organismo di Vigilanza**
  per il sollevamento della barriera

---

## 4. Antiriciclaggio (D.Lgs. 231/2007)

### 4.1 Ambito per i prestatori finanziari

I prestatori finanziari italiani sono "soggetti obbligati" ai sensi
dell'**art. 3 D.Lgs. 231/2007** con obblighi antiriciclaggio
esaustivi:

* Adeguata verifica della clientela (KYC) — art. 17 ss. D.Lgs.
  231/2007
* Adeguata verifica rafforzata per relazioni di alto rischio — art. 24
* Adeguata verifica semplificata per basso rischio — art. 23
* Identificazione del titolare effettivo (con accesso al Registro
  dei Titolari Effettivi presso la CCIAA) — art. 20-21
* Segnalazione di operazione sospetta (SOS) all'**UIF (Unità di
  Informazione Finanziaria, presso Banca d'Italia)** — art. 35 ss.
* Conservazione documentale — art. 31 (10 anni dalla cessazione del
  rapporto continuativo o dall'esecuzione dell'operazione occasionale)
* Valutazione del rischio + presidi interni + Responsabile
  antiriciclaggio — art. 16 + 18

Autorità di vigilanza: Banca d'Italia (banche + intermediari
finanziari) + Consob (servizi di investimento + gestione del
risparmio) + IVASS (assicurazioni) + UIF per l'analisi delle SOS.

### 4.2 Apporto di Cyrenza alla conformità antiriciclaggio

* **KYC strutturato** — gli agenti `legal-client-onboarding` e
  `finance-client-onboarding` producono fascicoli KYC strutturati con
  controlli standard (PEP, sanzioni, liste consolidate UE + ONU +
  OFAC, accesso al Registro Titolari Effettivi)
* **Valutazione del rischio** — strumenti di analisi per la
  classificazione del rischio di riciclaggio del cliente (basso /
  standard / alto)
* **Documentazione delle adeguate verifiche** — tracce di audit
  automatiche per ogni adeguata verifica effettuata
* **Filtraggio sanzioni** — integrazione opzionale con basi
  consolidate (UE, OFAC, ONU)

**IMPORTANTE:** Cyrenza non sostituisce il giudizio del Responsabile
antiriciclaggio quanto alla qualificazione di una situazione come
sospetta. La SOS all'UIF resta una decisione interna del prestatore.

### 4.3 Conservazione dei dati antiriciclaggio

Conformemente all'**art. 31 D.Lgs. 231/2007**, i soggetti obbligati
devono conservare i documenti di identificazione e di transazione
per **10 anni** dalla cessazione del rapporto continuativo o
dall'esecuzione dell'operazione occasionale. Tale termine è più lungo
rispetto alla maggior parte degli stati membri UE (5 anni) ed è una
specificità italiana.

Cyrenza configura automaticamente un periodo di retention di 10 anni
per fascicoli KYC + documenti di adeguata verifica antiriciclaggio,
con blocco contro la cancellazione anticipata.

---

## 5. Disciplina OPA — TUF + Regolamento Emittenti

Per l'uso di Cyrenza in transazioni M&A con obiettivi quotati:

* **Art. 106 TUF — OPA obbligatoria** al raggiungimento del 30% del
  capitale con diritto di voto, o per acquisti aggiuntivi
* **Art. 102 TUF — OPA volontaria** — comunicazione preventiva alla
  Consob + documento d'offerta
* **Art. 104 TUF — passivity rule** — divieto di compiere atti
  ostativi durante l'OPA, salvo autorizzazione assembleare
* **Art. 111 TUF — squeeze-out** al 95% del capitale + diritto di
  acquisto / diritto di vendita
* **Codice di Autodisciplina (Comitato Corporate Governance)** —
  raccomandazioni specifiche di governance durante OPA

Cyrenza supporta i workflow OPA mediante:
* Reviewer specializzato (`system-reviewer-finance-ma` con contenuto
  specifico IT)
* Template per documenti d'offerta Consob, lettere d'impegno, fairness
  opinion, relazioni del consiglio
* Gestione delle informazioni privilegiate via barriere informative

---

## 6. Regolamento IA (AI Act) — Specificità del settore finanziario

### 6.1 Applicazione ai prestatori finanziari

Regolamento (UE) 2024/1689 — secondo l'ambito di applicazione:

* **Applicazione ad alto rischio (Allegato III §5(b))** — sistemi di
  IA per la valutazione dell'affidabilità creditizia o l'assegnazione
  di rating (esclusi i sistemi di rilevamento delle frodi):
  **ALTO RISCHIO**
* **Applicazione ad alto rischio (Allegato III §5(c))** — sistemi di
  IA per la valutazione del rischio + tariffazione nelle assicurazioni
  vita + salute: **ALTO RISCHIO**

Per il deployment di Cyrenza nel settore finanziario:
* **Cyrenza è integratore GPAI (art. 25)** — nessuna classificazione
  ad alto rischio propria
* **Il deployer della piattaforma Cyrenza** per valutazione del
  credito o consulenza in investimenti può rientrare nella
  classificazione ad alto rischio — allora si impongono obblighi
  aggiuntivi:
  * Valutazione di impatto sui diritti fondamentali (FRIA, art. 27)
  * Supervisione umana (art. 14)
  * Documentazione di incidenti gravi (art. 73)

### 6.2 AgID + Consob + Banca d'Italia + IVASS come autorità nazionali
del Regolamento IA

* **AgID (Agenzia per l'Italia Digitale)** è candidata al ruolo di
  autorità nazionale coordinatrice per il Regolamento IA (in attesa
  di nomina formale)
* **Consob + Banca d'Italia + IVASS** sono le autorità settoriali per
  i sistemi di IA dispiegati nel settore finanziario, in coordinamento
  con AgID e il Garante (protezione dati)
* Comunicazioni congiunte e linee guida settoriali in elaborazione

---

## 7. Residenza dei dati + hosting

### 7.1 Regioni disponibili per i prestatori italiani

* **Milano** — `eu-south-1` (per default per i tenant italiani, in
  linea con le aspettative Consob / Banca d'Italia sulla residenza
  dei dati)
* **Roma AWS Local Zone** — opzione
* **Francoforte** — `eu-central-1` (opzione)
* **Parigi** — `eu-west-3` (opzione)
* **Dublino** — `eu-west-1` (opzione, per fondi con strutture
  cross-border)

### 7.2 Trasferimenti fuori UE

Per default, nessun trasferimento fuori UE. Opzioni:
* **Inferenza transfrontaliera** mediante opt-in del tenant
  (`cross_border_inference_consent`) per modelli non disponibili in
  regione UE
* Piena conformità Schrems-II (TIA effettuata; SCC + misure tecniche
  supplementari)

### 7.3 Rischio di concentrazione dei fornitori cloud

Esigenze Banca d'Italia + Consob + EBA per evitare il rischio di
concentrazione:
* Strategia Cyrenza multi-cloud (Google Cloud + AWS + opzioni Azure)
* Strategia di uscita documentata nel DPA
* Portabilità dei dati garantita in formati standard (JSON, CSV,
  DOCX, XLSX)

### 7.4 ACN — Agenzia per la Cybersicurezza Nazionale

L'**ACN (Agenzia per la Cybersicurezza Nazionale)** ha competenza in
materia di cybersicurezza per i soggetti rientranti nel Perimetro di
Sicurezza Nazionale Cibernetica (PSNC) — alcuni intermediari
finanziari possono esservi inclusi. Cyrenza dispone di roadmap per
allineamento ai requisiti ACN (notifica incidenti gravi entro 1 ora,
validazione fornitori 5G/cloud).

---

## 8. Certificazioni + audit

* **SOC 2 Type II** — audit annuale; rapporto disponibile sotto NDA
* **ISO 27001:2022** — in vigore
* **ISO 27018:2019** — in vigore
* **AgID Qualificazione SaaS Cloud** — in valutazione; obiettivo Q3
  2026 (per prestatori che servono PA italiana)
* **ACN — Allineamento PSNC** — roadmap 2027 per intermediari nel
  Perimetro di Sicurezza Nazionale Cibernetica
* **Conformità DORA** (Regolamento (UE) 2022/2554; in vigore gennaio
  2025)
* **Conformità EBA GL/2019/02** sull'esternalizzazione
* **Pen-test trimestrale** — da terzo esterno qualificato
* **Audit annuale ISO 27001 + 27018** — da organismo certificatore
  accreditato Accredia

---

## 9. Disposizioni contrattuali

Nel Master Service Agreement (MSA) per i prestatori italiani:

1. **Accordo di esternalizzazione conforme al Regolamento Intermediari
   Consob + Circolare Banca d'Italia 285/2013** — quando l'uso di
   Cyrenza costituisce un'esternalizzazione materiale:
   * Supporto a notifiche Consob / Banca d'Italia
   * Diritti di audit Consob + Banca d'Italia + BCE (quando applicabile)
   * Notifica di sub-fornitura successiva
   * Procedure di escalation + emergenza
2. **Diritti di audit** — annuali da parte del cliente + ad-hoc per
   motivo legittimo
3. **Localizzazione dei dati** — Milano per default; impegno
   contrattuale
4. **Clausole contrattuali conformi a DORA** (per entità finanziarie)
5. **Diritti di risoluzione** + **portabilità dei dati** + **transizione**
   conformi alle esigenze Consob / Banca d'Italia / EBA
6. **Assicurazione** — RC professionale + cyber + violazione dati con
   massimali di mercato
7. **Allineamento al Modello 231** — clausole sulla cooperazione
   con l'OdV del cliente, accesso ai log di audit, supporto in caso di
   ispezioni 231

---

## 10. Lista di verifica per avvocato consulente esterno

| # | Punto da verificare | Stato |
|---|---|---|
| 1 | Esattezza dei riferimenti TUF + Regolamento Emittenti + Regolamento Intermediari | Da verificare |
| 2 | Coerenza con la pratica recente di implementazione MAR | Da verificare |
| 3 | Coerenza con le aspettative Consob / Banca d'Italia sull'esternalizzazione + Circolare 285/2013 | Da verificare |
| 4 | Adeguatezza delle clausole contrattuali di esternalizzazione (SIM + SGR + banche) | Da verificare |
| 5 | Conformità contrattuale DORA (da gennaio 2025) | Da verificare |
| 6 | Conformità alle EBA Guidelines + ESMA sull'esternalizzazione | Da verificare |
| 7 | Esattezza delle soglie + tempi antiriciclaggio (D.Lgs. 231/2007 — 10 anni retention) | Da verificare |
| 8 | Adeguatezza della conformità al Regolamento IA (classificazione alto rischio) | Da verificare |
| 9 | Coerenza con le aspettative Consob + Banca d'Italia + IVASS sull'IA + AgID | Da verificare |
| 10 | Adeguatezza delle clausole di riservatezza (art. 7 TUB + art. 4 TUF) | Da verificare |
| 11 | Meccanismi di barriere informative per conflitti multi-mandato | Da verificare |
| 12 | Coerenza con il Modello Organizzativo 231 del cliente (accesso OdV ai log) | Da verificare |
| 13 | Conformità delle certificazioni (AgID Qualificazione SaaS + ACN-PSNC obiettivi) | Da verificare |
| 14 | Validazione delle clausole contrattuali del MSA (limitazione di responsabilità, assicurazione) | Da verificare |
| 15 | Adeguatezza delle procedure di reversibilità (30 giorni cancellazione vs esigenze Consob / Banca d'Italia) | Da verificare |

---

## 11. Allegati

### Allegato A — Glossario

* **Consob** — Commissione Nazionale per le Società e la Borsa
* **Banca d'Italia** — vigilanza prudenziale bancaria + UIF
* **IVASS** — Istituto per la Vigilanza sulle Assicurazioni
* **COVIP** — Commissione di Vigilanza sui Fondi Pensione
* **AGCM** — Autorità Garante della Concorrenza e del Mercato
* **AgID** — Agenzia per l'Italia Digitale
* **ACN** — Agenzia per la Cybersicurezza Nazionale
* **UIF** — Unità di Informazione Finanziaria (presso Banca d'Italia)
* **TUF** — D.Lgs. 58/1998 Testo Unico della Finanza
* **TUB** — D.Lgs. 385/1993 Testo Unico Bancario
* **D.Lgs. 231/2007** — Decreto Antiriciclaggio
* **D.Lgs. 231/2001** — Responsabilità amministrativa degli enti
* **OdV** — Organismo di Vigilanza (231/2001)
* **SIM** — Società di Intermediazione Mobiliare
* **SGR** — Società di Gestione del Risparmio
* **MAR** — Regolamento (UE) 596/2014 (Market Abuse Regulation)
* **MiFID II** — Markets in Financial Instruments Directive II
* **DORA** — Digital Operational Resilience Act (Regolamento (UE)
  2022/2554)
* **EBA / ESMA / EIOPA** — European Banking / Securities and Markets /
  Insurance and Occupational Pensions Authority
* **MVU/SSM** — Meccanismo di Vigilanza Unico (BCE)
* **PSNC** — Perimetro di Sicurezza Nazionale Cibernetica
* **OPA** — Offerta Pubblica di Acquisto
* **SOS** — Segnalazione di Operazione Sospetta
* **SDIR / NIS** — Sistema di Diffusione Informazioni Regolamentate
  / Network Information System (Consob)
* **DPO** — Data Protection Officer / Responsabile della Protezione
  dei Dati
* **DPA** — Data Processing Agreement
* **TIA** — Transfer Impact Assessment

### Allegato B — Coordinate

* **DPO Cyrenza** — comunicato nel DPA
* **Team sicurezza Cyrenza** — comunicato nel contratto quadro
* **Procedura d'urgenza (incidente di sicurezza)** — hotline 24/7
  comunicata nel DPA

---

## English Summary

This document is the Italian Finance compliance narrative for Cyrenza,
the AI platform serving Italian financial-services firms supervised by
Consob (Commissione Nazionale per le Società e la Borsa), Banca
d'Italia, and IVASS — investment banks (SIM), asset managers (SGR),
PE/VC funds, M&A advisers, corporate-finance boutiques.

**Frameworks addressed:**

1. **Securities + investment-services law** — TUF (D.Lgs. 58/1998 —
   Consolidated Finance Act); Regolamento Emittenti (Consob 11971/1999);
   Regolamento Intermediari (Consob 16190/2007 + 20307/2018); TUB
   (D.Lgs. 385/1993 — Consolidated Banking Act); Banca d'Italia
   Circular 285/2013
2. **Market conduct** — MAR (EU 596/2014) + TUF + Regolamento Emittenti
   national overlay; MiFID II + MiFIR; insider information; ad-hoc
   disclosure (SDIR/NIS); chinese walls; closed periods; Internal
   Dealing
3. **Outsourcing** — Regolamento Intermediari Consob; Banca d'Italia
   Circular 285/2013 Part I Title IV Chapter 3; EBA Outsourcing
   Guidelines 2019/02; DORA (in force 17 January 2025) for digital
   operational resilience
4. **Italy-distinctive: Corporate criminal liability (D.Lgs. 231/2001)**
   — administrative-criminal liability of entities for crimes committed
   in their interest; mitigated by adoption of Modello Organizzativo
   231 + Organismo di Vigilanza (OdV); applies to AML, market-abuse,
   tax, IT crimes — major consideration for finance firms; Cyrenza
   audit logs and reviewer outputs feed OdV oversight
5. **AML** — D.Lgs. 231/2007; UIF reporting (suspicious transaction
   reports — SOS); 10-year retention (longer than EU norm of 5 years —
   Italy specificity)
6. **Takeovers** — TUF art. 102-112 + Regolamento Emittenti; 30%
   mandatory bid (art. 106); 95% squeeze-out / sell-out (art. 111);
   passivity rule (art. 104)
7. **Corporate governance** — Codice di Autodisciplina (Comitato per
   la Corporate Governance, Borsa Italiana — January 2020 update);
   comply-or-explain
8. **AI Act compliance** — credit-scoring (Annex III §5(b)) + life-/
   health-insurance pricing (Annex III §5(c)) classified HIGH RISK;
   FRIA + human oversight + serious-incident documentation required
   for deployers; AgID candidate national coordinating authority
9. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO 27018:2019;
   AgID Qualificazione SaaS Cloud target Q3 2026; ACN-PSNC alignment
   roadmap 2027

**Italy-specific notes:**

* **D.Lgs. 231/2001** is the dominant Italian-specific consideration:
  every finance firm needs a Modello Organizzativo 231 covering AI use;
  Cyrenza supports OdV access to immutable audit logs + reviewer outputs
* AML retention is **10 years** (vs 5 years in most EU member states) —
  Cyrenza configures retention accordingly
* Consob + Banca d'Italia + IVASS classify Cyrenza usage as
  outsourcing per Regolamento Intermediari + Circolare 285/2013;
  contractual provisions support audit rights, subprocessor
  notification, exit strategy
* DORA contractual provisions (Art. 30 — ICT third-party providers,
  subcontractor notification, audit rights, exit right) embedded in
  DPA from January 2025
* Milan (`eu-south-1`) is default region for Italian tenants;
  cross-border to US blocked by default; opt-in via tenant parameter
* AgID coordinates national AI implementation; ACN handles cyber for
  Perimetro di Sicurezza Nazionale Cibernetica entities

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Matter-level isolation + Information Barriers (Chinese walls) for
  conflict-of-interest management — critical for sell-side / buy-side /
  underwriter / researcher separation
* Default hosting in `eu-south-1` (Milan); EU-only by default
* Foundation model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to source
* Audit-log surface designed for OdV / 231 inspection access

**Contractual representations:**

* Outsourcing agreement compliant with Regolamento Intermediari Consob
  + Banca d'Italia Circular 285/2013
* Hosting commitment in chosen region; no transfer outside EU without
  explicit opt-in
* No reuse of tenant data for training (foundation models OR Cyrenza)
* DORA-compliant contract clauses for ICT-third-party-provider
  obligations
* Annual client right-to-audit + ad-hoc audit rights for Consob +
  Banca d'Italia + ECB
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for breach of
  banking secrecy + personal data breaches
* OdV cooperation clauses — access to audit logs, support for 231
  inspections, notification of relevant events

**Status:** DRAFT — outside Italian banking-law counsel review pending.
Verification checklist (15 items) provided in section 10.

**Date:** May 2026
