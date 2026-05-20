# Cyrenza — Conformità per i prestatori italiani di servizi di consulenza (strategia, management, revisione legale, dottori commercialisti, consulenza HR e IT)

**Stato:** BOZZA (da validare da avvocato italiano specializzato in
diritto delle professioni regolamentate + protezione dei dati +
diritto degli appalti pubblici prima della distribuzione ai clienti)
**Data della bozza:** Maggio 2026
**Ambito:** Conformità della piattaforma Cyrenza per i prestatori
italiani di servizi di consulenza — società di consulenza
strategica e di management (stile MBB e boutique specializzate);
società di revisione legale iscritte al Registro dei Revisori
Legali presso il MEF; studi di dottori commercialisti iscritti
all'Ordine dei Dottori Commercialisti e degli Esperti Contabili
(ODCEC); studi di avvocati iscritti al Consiglio Nazionale Forense
con prestazione di consulenza; società di consulenza HR; società
di consulenza IT; consulenza per il settore pubblico
**Audience:** Direzione Generale / Socio / CISO / DPO (Responsabile
della Protezione dei Dati) / Responsabile Compliance / Organismo
di Vigilanza ex D.Lgs. 231/2001 dello studio; giurista interno che
valuta soluzioni di IA; revisore esterno; ispettore Consob /
Banca d'Italia / IVASS; stazione appaltante pubblica

---

## 1. Sommario esecutivo

Il presente documento descrive la postura di conformità di Cyrenza
rispetto ai requisiti regolamentari, deontologici e contrattuali
applicabili ai prestatori italiani di servizi di consulenza che
utilizzano una piattaforma di IA per la produzione di prestazioni
professionali destinate ai loro clienti e committenti.

Cyrenza fornisce una piattaforma SaaS di intelligenza artificiale
generativa specializzata per verticale di mercato (legale,
finanza, immobiliare commerciale, immobiliare residenziale,
assicurazioni, consulenza, marketing, operations) con oltre 187
agenti specialistici. La specializzazione consulenza copre note
strategiche, studi di mercato, report di due diligence, piani di
ristrutturazione, piani di integrazione post-acquisizione, studi
per il settore pubblico, oltre a carte di lavoro di consulenza
fiscale e revisione legale.

**Quadri regolamentari e professionali di riferimento:**

1. **R.D.L. 27 novembre 1933, n. 1578** convertito in Legge 22
   gennaio 1934, n. 36 — ordinamento della professione forense
   (storico)
2. **Legge 31 dicembre 2012, n. 247** — nuova disciplina
   dell'ordinamento della professione forense; riserva
   professionale (*equivalente italiano del UPL*)
3. **D.Lgs. 28 giugno 2005, n. 139** — istituzione dell'Ordine dei
   Dottori Commercialisti e degli Esperti Contabili (ODCEC); riserva
   delle attività dei commercialisti e degli esperti contabili
4. **D.Lgs. 27 gennaio 2010, n. 39** — revisione legale dei conti
   annuali e consolidati; Registro dei Revisori Legali presso il
   MEF; vigilanza Consob per EIP (enti di interesse pubblico)
5. **Codice Deontologico Forense** (CNF, 2014, e successive
   modifiche)
6. **Codice Deontologico della professione di Dottore Commercialista
   e di Esperto Contabile** (CNDCEC)
7. **D.Lgs. 30 giugno 2003, n. 196** (Codice in materia di
   protezione dei dati personali) come modificato dal D.Lgs.
   101/2018 (Codice Privacy) — coordinato con RGPD
8. **D.Lgs. 21 novembre 2007, n. 231** (antiriciclaggio) come
   modificato dal D.Lgs. 90/2017 e successive modifiche; obblighi
   per dottori commercialisti, revisori, avvocati (su determinate
   operazioni); supervisione UIF (Unità di Informazione Finanziaria
   presso Banca d'Italia)
9. **D.Lgs. 8 giugno 2001, n. 231** (responsabilità amministrativa
   degli enti per illeciti penali) — Modello di Organizzazione,
   Gestione e Controllo (MOG-231) + Organismo di Vigilanza (OdV);
   il pilastro italiano della compliance penale corporate
10. **Legge 6 novembre 2012, n. 190** (anticorruzione) + Piano
    Nazionale Anticorruzione + ANAC (Autorità Nazionale
    Anticorruzione)
11. **D.Lgs. 14 marzo 2013, n. 33** (trasparenza) — per consulenti
    della PA e amministrazioni
12. **D.Lgs. 18 maggio 2018, n. 51** + ACN (Agenzia per la
    Cybersicurezza Nazionale) — strategia nazionale di
    cybersicurezza; Perimetro di Sicurezza Nazionale Cibernetica
13. **Codice dei Contratti Pubblici (D.Lgs. 31 marzo 2023, n. 36)**
    — appalti pubblici; consulenza alle stazioni appaltanti
14. **Regolamento (UE) 2024/1689 (Regolamento UE sull'IA)** — vedi
    pack it_legal + supplemento consulenza qui di seguito

---

## 2. Quadro delle professioni regolamentate di consulenza

### 2.1 Riserve professionali ed esercizio abusivo (equivalenti UPL)

Tre riserve professionali centrali per la consulenza:

**(a) Riserva forense — Legge 247/2012**

L'attività professionale di rappresentanza e assistenza, anche
stragiudiziale, su materie giuridiche è riservata agli avvocati
iscritti all'albo (con eccezioni per altre professioni legali). La
prestazione di consulenza legale come attività professionale
abituale richiede l'iscrizione. L'esercizio abusivo della
professione è sanzionato dall'art. 348 c.p. (fino a 3 anni di
reclusione + multa).

**(b) Riserva dei commercialisti — D.Lgs. 139/2005**

Sono riservate ai dottori commercialisti e agli esperti contabili
iscritti all'ODCEC determinate attività professionali (tenuta della
contabilità, predisposizione di bilanci, dichiarazioni dei redditi
in determinati casi, perizie, ecc.). L'art. 348 c.p. sanziona
l'esercizio abusivo.

**(c) Riserva della revisione legale — D.Lgs. 39/2010**

La revisione legale dei conti annuali e consolidati è riservata
ai revisori legali iscritti nel Registro presso il MEF e alle
società di revisione iscritte. Vigilanza Consob per EIP +
Reg. UE 537/2014. Sanzioni penali e amministrative per chi svolge
revisione senza iscrizione.

**Implicazioni per il deployment di Cyrenza:**

Cyrenza NON è avvocato, NON è dottore commercialista, NON è
revisore legale. Cyrenza è uno strumento che assiste il
professionista nella produzione delle sue prestazioni. La
responsabilità deontologica per il contenuto, la qualità e
l'idoneità della prestazione resta integralmente in capo al
professionista mandatario.

* I template di output recano per default la dicitura: "Prodotto
  con assistenza di Cyrenza-IA; valutazione professionale finale
  e responsabilità competono al professionista firmatario"
* Gli agenti reviewer segnalano gli output che lambiscono una
  riserva professionale (ad esempio: "Questa affermazione contiene
  una qualificazione giuridica concreta — verifica da parte di un
  avvocato richiesta")
* Per le società di consulenza prive di professionisti regolamentati
  interni, salvaguardie esplicite impediscono all'IA di produrre
  pareri legali nel senso della Legge 247/2012 o dichiarazioni di
  revisione (Cyrenza fornisce struttura + opzioni + domande da
  porre al professionista; non la qualificazione giuridica o di
  revisione)

### 2.2 Segreto professionale (art. 622 c.p. + deontologie)

Avvocati (Codice Deontologico Forense art. 13), dottori
commercialisti (Codice Deontologico CNDCEC art. 5), revisori legali
(D.Lgs. 39/2010 art. 9-bis) sono soggetti a segreto professionale.
L'art. 622 c.p. sanziona la rivelazione di segreto professionale
con reclusione fino a 1 anno o multa fino a 516 EUR
(perseguibile a querela).

Per le società di consulenza non regolamentate (strategia,
management, HR, IT), il segreto professionale non è penalmente
sanzionato in via diretta ma contrattuale (NDA + obbligo
implicito di riservatezza). La protezione dei segreti commerciali
(D.Lgs. 11 maggio 2018, n. 63, in attuazione della Direttiva
2016/943) si applica anche.

Meccanismi Cyrenza:

* **Isolamento multi-tenant** (PostgreSQL Row-Level Security +
  isolamento Weaviate per tenant + cifratura per tenant a riposo
  + in transito)
* **Isolamento per incarico (matter-level)** — all'interno dello
  stesso tenant, separazione per cliente e per engagement
* **Subincaricati (fornitori LLM) vincolati contrattualmente** —
  Accordo di Nomina al Trattamento (art. 28 RGPD) con clausole di
  riservatezza estese; divieto espresso di riutilizzo dei dati
  per addestramento
* **Log di audit immutabili** documentanti ogni accesso ai dati
  dell'incarico

### 2.3 Indipendenza (revisori + EIP + servizi diversi dalla revisione)

I revisori vigilati da Consob per gli EIP, sottoposti al
Reg. UE 537/2014 + D.Lgs. 39/2010, devono rispettare requisiti
rafforzati di indipendenza:

* Lista nera dei servizi vietati per cliente di revisione
* Tetto compensi servizi diversi = 70 % della media triennale
  dei compensi di revisione
* Rotazione del responsabile dell'incarico e della società di
  revisione
* Comitato per il controllo interno + Audit Committee
  consultati per la pre-approvazione dei servizi diversi

Cyrenza supporta:

* **Classificazione dell'incarico** (revisione legale / servizi
  diversi / fuori perimetro) a livello di pratica
* **Reviewer** segnala gli output che potrebbero generare
  conflitto di indipendenza (ad esempio: tenuta contabile per
  cliente di revisione)
* **Information barrier (muraglie cinesi)** tra team revisione e
  team consulenza dello stesso tenant

---

## 3. Accettazione dell'incarico + conformità del perimetro

### 3.1 Accettazione dell'incarico secondo le deontologie

Verifiche obbligatorie pre-accettazione:

* Competenza + capacità dello studio
* Indipendenza (in particolare revisori)
* Verifica assenza conflitti di interesse
* Valutazione del rischio antiriciclaggio (vedi sezione 6)
* Compatibilità con il MOG-231 del cliente (per consulenza in
  materie sensibili 231)

Cyrenza fornisce:

* Workflow di accettazione con checklist conforme CNF / CNDCEC /
  Consob
* Strumento di verifica conflitti contro la base clienti del tenant
* Template di lettera di incarico con clausole compenso conformi
  (libera pattuizione per consulenza, regolamentazione MEF per
  revisione)

### 3.2 Lettera di incarico

Menzioni obbligatorie:

* Perimetro dell'incarico (scope-of-work)
* Compenso (modo di calcolo + tariffa + spese + IVA)
* Limitazione di responsabilità (negoziabile per consulenza, con
  limiti dell'ordinamento; non negoziabile per revisione legale
  salvo nei limiti di legge)
* Clausole di riservatezza e sicurezza informatica

Cyrenza-tool `consulting-engagement-letter-builder` genera lettere
di incarico conformi alle prassi CNDCEC + CNF + Assirevi.

### 3.3 Controllo dello scope creep

Meccanismi Cyrenza:

* Perimetro memorizzato in modo strutturato in `engagement_metadata`
* Reviewer segnala output che eccedono il perimetro documentato
* Workflow di addendum per estensioni di perimetro, con
  consenso del cliente tracciato

---

## 4. Riservatezza + trattamento dei dati del cliente

### 4.1 Tre livelli di riservatezza

1. **Segreto professionale penale** (art. 622 c.p.) — per
   avvocati, dottori commercialisti, revisori legali
2. **Segreto commerciale** (D.Lgs. 63/2018) — per segreti
   commerciali del cliente: strategia, dati finanziari, R&S, M&A
3. **Protezione dei dati personali** (RGPD + D.Lgs. 196/2003 come
   modificato) — quando dati di carattere personale (consulenza
   HR, customer-analytics, fascicoli del settore pubblico)

### 4.2 D.Lgs. 63/2018 sui segreti commerciali

L'attuazione della Direttiva 2016/943 esige **misure
ragionevolmente adeguate a mantenere la segretezza** (art. 98
c.p.i. come modificato). I dati dell'incarico in una piattaforma
di IA devono pertanto essere protetti tecnicamente e
organizzativamente.

Misure Cyrenza come prova di protezione ragionevole:

* Cifratura a riposo (AES-256) + in transito (TLS 1.3)
* Isolamento tenant a livello database e vector store
* RBAC + ABAC con minimo privilegio
* Log di audit di tutti gli accessi (tracciabilità forense)
* Certificazioni SOC 2 + ISO 27001 come attestazioni esterne

### 4.3 Ciclo di vita dei dati dell'incarico

* **Raccolta** — via Vault (caricamento, sync connettori,
  conversazione); ogni dato classificato (pubblico / interno /
  confidenziale / altamente-confidenziale)
* **Memorizzazione** — nel perimetro tenant; Milano
  (`eu-south-1`) per default per clienti italiani
* **Trattamento** — da fornitori LLM autorizzati sotto Accordo di
  Nomina; nessun riutilizzo per addestramento
* **Conservazione** — configurabile per incarico; standard 10 anni
  per documentazione contabile (art. 2220 c.c.) ; 10 anni
  antiriciclaggio (D.Lgs. 231/2007 art. 31); 5 anni Agenzia delle
  Entrate
* **Cancellazione** — automatica alla scadenza; su richiesta del
  cliente prima (art. 17 RGPD)

---

## 5. Antiriciclaggio (D.Lgs. 231/2007) per la consulenza

### 5.1 Status di soggetto obbligato

Il D.Lgs. 231/2007 (come modificato dal D.Lgs. 90/2017 e successive
modifiche) elenca tra i soggetti obbligati:

* **Art. 3 comma 4 — professionisti** : dottori commercialisti,
  esperti contabili, consulenti del lavoro, revisori legali e
  società di revisione, notai, avvocati
* Per gli avvocati, l'obbligo si attiva su determinate operazioni
  (immobiliari, gestione di denaro, conti, valori e altri beni,
  costituzione e gestione di società, fiducie e strutture
  giuridiche analoghe, compravendita di aziende)

Autorità: UIF (Unità di Informazione Finanziaria presso Banca
d'Italia). Per società di consulenza pura (strategia, IT): non sono
soggetti obbligati diretti ma possono ricevere richieste indirette
via clienti del settore finanziario.

### 5.2 Obblighi principali

* Adeguata verifica della clientela (KYC) e del titolare effettivo
  — art. 17 D.Lgs. 231/2007 + Registro dei Titolari Effettivi
* Valutazione del rischio antiriciclaggio — art. 16 + 23
* Verifica rafforzata per PEP e Paesi ad alto rischio — art. 24
* Segnalazione di operazione sospetta all'UIF — art. 35
* Conservazione 10 anni — art. 31
* Procedure interne + responsabile antiriciclaggio + funzione
  antiriciclaggio nei soggetti maggiori — art. 16

### 5.3 Apporto Cyrenza

* Agente `consulting-client-onboarding` produce dossier KYC
  strutturato con controlli standard (PEP, sanzioni UE + ONU,
  titolarità effettiva)
* Tagging del rischio con audit trail
* Reviewer segnala indici di operazione sospetta — la decisione
  di segnalazione all'UIF resta al responsabile antiriciclaggio
  dello studio

---

## 6. D.Lgs. 231/2001 — responsabilità amministrativa degli enti

### 6.1 Quadro normativo

* **D.Lgs. 8 giugno 2001, n. 231** — responsabilità amministrativa
  degli enti per illeciti penali commessi da soggetti apicali o
  subordinati nell'interesse o a vantaggio dell'ente
* **Modello di Organizzazione, Gestione e Controllo (MOG-231)** +
  **Organismo di Vigilanza (OdV)** — l'adozione di un modello
  efficacemente attuato è esimente / attenuante
* **Reati presupposto** (catalogo in continua espansione): reati
  societari, market abuse, antiriciclaggio, corruzione
  internazionale e nazionale, frode informatica, ricettazione,
  sicurezza sul lavoro, ambientali, tributari (introdotti dalla
  L. 157/2019), reati contro la pubblica amministrazione,
  trasparenza e corruzione, reati cyber (art. 24-bis)
* **Sanzioni**: pecuniarie (quote da 25.823 a 1.549.371 EUR +
  meccanismo quote/importo); interdittive (sospensione attività,
  revoca autorizzazioni, divieto contrattare con la PA, esclusione
  agevolazioni)

### 6.2 Ruolo della consulenza nella 231

Le società di consulenza sono coinvolte sotto un doppio profilo:

1. **Come destinatarie del 231** — devono adottare il proprio
   MOG-231 + nominare il proprio OdV; particolarmente sensibili
   alle aree reati cyber, market abuse (per consulenze di M&A),
   anticorruzione, antiriciclaggio
2. **Come prestatrici di servizi** — supportano i clienti nella
   redazione, aggiornamento, monitoraggio del MOG-231; l'attività
   di consulenza 231 è cardine del mercato italiano

### 6.3 Riferimenti tecnici

* **Linee Guida Confindustria** sui modelli 231 — riferimento
  prassi
* **UNI ISO 37001:2016** — sistemi di gestione anticorruzione
  (certificabile)
* **UNI ISO 37301:2021** — sistemi di gestione della compliance
* **Linee Guida ANAC** per il settore pubblico

### 6.4 Apporto Cyrenza

* Template di MOG-231 per categoria di rischio (società di
  consulenza, manifatturiere, finanza, sanità, immobiliare)
* Agente `consulting-mog231-builder` per redazione della parte
  generale + parti speciali
* Mapping reati presupposto + processi sensibili
* Reviewer verifica coerenza con linee guida Confindustria + ANAC
* Audit trail di tutte le raccomandazioni dell'incarico —
  forensicamente utilizzabile per dimostrare efficace attuazione

---

## 7. Anticorruzione — Legge 190/2012 + D.Lgs. 33/2013

### 7.1 Quadro normativo

* **Legge 6 novembre 2012, n. 190** (Severino) — quadro generale
  anticorruzione; Piano Triennale di Prevenzione della Corruzione
  e della Trasparenza (PTPCT); Responsabile della Prevenzione
  della Corruzione e Trasparenza (RPCT)
* **D.Lgs. 14 marzo 2013, n. 33** — trasparenza e accesso civico
* **D.Lgs. 25 maggio 2016, n. 97** — accesso civico generalizzato
  (FOIA-italiano)
* **ANAC (Autorità Nazionale Anticorruzione)** — vigilanza +
  sanzioni
* **Codice Penale** artt. 318-321 (corruzione di pubblico
  ufficiale + incaricato di pubblico servizio); art. 2635 c.c.
  (corruzione tra privati); art. 322 c.p. (istigazione)
* **Reati presupposto 231** — corruzione attiva e passiva
  introdotta nel 231 (art. 25)

### 7.2 Conseguenze per la consulenza

* Incarichi del settore pubblico — rischi in fase di gara
* Incarichi internazionali — violazioni potenziali di leggi estere
  (FCPA, UK Bribery Act)
* Procacciatori d'affari + commissioni di intermediazione
* Benefici, regali, ospitalità

### 7.3 Apporto Cyrenza

* Template di PTPCT per amministrazioni e enti pubblici
* Agente `consulting-anti-corruption-due-diligence` per screening
  dei terzi (clienti, fornitori, partner)
* Reviewer controlla gli output per formulazioni sospette
  (istruzioni di pagamento senza controprestazione, false
  commissioni)
* Pista di audit di tutte le raccomandazioni dell'incarico

---

## 8. Protezione dei dati (RGPD + Codice Privacy) per la consulenza

### 8.1 Ruolo nell'architettura RGPD

* Lo studio di consulenza è regolarmente **responsabile del
  trattamento per conto** (art. 28 RGPD) per i dati personali
  dei clienti — ad esempio: dati HR in una ristrutturazione,
  fascicoli clienti in customer-analytics, dati sanitari in
  consulenza healthcare
* In caso di finalità propria (database leads, consulenza
  marketing con targeting proprio), lo studio è **titolare del
  trattamento** (art. 4-7 RGPD)
* Cyrenza è **subresponsabile** o responsabile a seconda della
  configurazione

### 8.2 Rischi propri della consulenza

* Dati HR — vigilanza su categorie particolari art. 9 RGPD
  (salute, appartenenza sindacale, origine etnica)
* Dati clienti e profilazione — art. 22 RGPD per decisioni
  automatizzate
* Dati del settore pubblico — D.Lgs. 196/2003 + provvedimenti
  Garante per le PA
* Incarichi internazionali — trasferimenti extra-UE (art. 44 e ss.
  RGPD; Schrems II)

### 8.3 Misure Cyrenza

* Accordo di Nomina al Trattamento conforme art. 28 RGPD come
  standard
* TIA + clausole contrattuali tipo UE + misure tecniche aggiuntive
  per fornitori LLM US
* Template di Valutazione d'Impatto sulla Protezione dei Dati
  (DPIA / VIPD) — art. 35 RGPD
* Pseudonimizzazione + minimizzazione dei dati per default
* Coordinamento con il Garante per la protezione dei dati personali
  (notifiche violazione, eventuale consultazione preventiva)

---

## 9. Governance dell'IA per la consulenza

### 9.1 Aspetti deontologici

Nessuna deontologia italiana (CNF, CNDCEC, Codice di Comportamento
del Revisore Legale) vieta esplicitamente l'uso di IA. I principi
restano invariati:

* Valutazione professionale indipendente dell'output IA
* Nessuna assunzione dei risultati IA senza controllo
* Segreto professionale + protezione dei dati nell'uso dell'IA
* Fatturazione — guadagni di efficienza IA trasparenti per il
  cliente

Comunicazioni professionali 2024-2026 (CNF, CNDCEC, Assirevi):

* IA come strumento, non come esercizio professionale
* Responsabilità conservata in capo al professionista
* Informazione del cliente sull'uso dell'IA raccomandata, in
  alcune configurazioni attesa dalla deontologia

### 9.2 Regolamento UE sull'IA per la consulenza

Le società di consulenza sono di norma **deployer** (art. 26 Reg.
UE sull'IA). Classificazione alto rischio possibile per:

* Consulenza HR con screening di candidati (Allegato III §4)
* Consulenza scoring del credito per banche (Allegato III §5(b))
* Consulenza al settore pubblico su valutazione di prestazioni
  sociali (Allegato III §5(a))
* Consulenza educazione con decisioni di ammissione (Allegato III §3)

Obblighi del deployer:

* Valutazione d'impatto sui diritti fondamentali (FRIA, art. 27)
* Sorveglianza umana (art. 14 + 26)
* Documentazione di incidenti gravi (art. 73)
* Marcatura nei confronti delle persone (art. 50 per contenuti
  sintetici)

### 9.3 ACN + AGID

* **ACN (Agenzia per la Cybersicurezza Nazionale)** — strategia
  nazionale di cybersicurezza; Perimetro di Sicurezza Nazionale
  Cibernetica per soggetti critici; sandbox IA in coordinamento
  con AGID
* **AGID (Agenzia per l'Italia Digitale)** — Linee Guida per la
  trasformazione digitale della PA; standard cloud per la PA

Cyrenza incorpora questi principi per default e mantiene
coordinamento con ACN per consulenze a soggetti del Perimetro.

---

## 10. Residenza dei dati + hosting

### 10.1 Regioni disponibili

* **Milano** — `eu-south-1` (per default per clienti italiani;
  particolarmente rilevante per settore pubblico + soggetti del
  Perimetro)
* **Parigi** — `eu-west-3` (opzione)
* **Francoforte** — `eu-central-1` (opzione)
* **Milano + regione di backup** — opzione alta disponibilità

### 10.2 Limitazioni transfrontaliere

Per default, nessun trasferimento al di fuori dell'UE. Opzioni:

* **Delega a fornitore certificato US-FedRAMP** per casi d'uso
  specifici (con opt-in tenant)
* **Opt-in tenant via `cross_border_inference_consent`** per
  inferenza IA su fornitori internazionali
* Conformità Schrems II completa (TIA realizzato; CCT + misure
  tecniche aggiuntive)

### 10.3 PA e Perimetro di Sicurezza Nazionale Cibernetica

Per incarichi PA / soggetti del Perimetro:

* Hosting conforme alle Linee Guida AGID per il cloud nella PA
* Qualificazione AGID come fornitore SaaS in corso (target 2027)
* Documentazione di mapping SOC 2 + ISO 27001 con indicatori
  AGID + ACN

---

## 11. Certificazioni + audit

* **SOC 2 Type II** — audit annuale; report disponibile sotto NDA
* **ISO 27001:2022** — vigente
* **ISO 27018:2019** — vigente (protezione dei dati personali nel
  cloud)
* **ISO 37001:2016** (sistemi di gestione anticorruzione) —
  certificazione opzionale; mapping disponibile per documentazione
  cliente
* **ISO 37301:2021** (sistemi di gestione della compliance) —
  mapping disponibile
* **Qualificazione AGID per fornitori SaaS della PA** — target
  2027 (critico per consulenza al settore pubblico)
* **ISO 42001:2023** (sistema di gestione dell'IA) — target 2027

---

## 12. Pattuizioni contrattuali

Nel Master Service Agreement (MSA) per studi italiani di
consulenza:

1. **Accordo di Nomina al Trattamento conforme art. 28 RGPD** con
   clausole di riservatezza estese coprenti il segreto
   professionale (art. 622 c.p.) — fornitori LLM vincolati
   contrattualmente
2. **Riservatezza** con misure conformi al segreto commerciale
   (D.Lgs. 63/2018)
3. **Diritti di audit** — annuali da parte del cliente + ad-hoc
   per motivo legittimo + diritti di audit aggiuntivi per autorità
   di vigilanza (Consob per EIP, ANAC per consulenza PA, ordini
   professionali) su richiesta
4. **Localizzazione dei dati** — Milano per default;
   contrattualmente vincolante
5. **Notifica subincaricati** — informazione preventiva di ogni
   nuovo fornitore LLM; diritto di opposizione
6. **Diritti di recesso** + **portabilità dei dati** + **restituzione**
   in formati standard (DOCX, XLSX, PDF, JSON, CSV)
7. **Limitazione di responsabilità** — proporzionata e conforme al
   regime applicabile; revisione legale: nessuna limitazione per
   colpa professionale grave; consulenza pura: limite contrattuale
   a 12 mesi di onorari salvo dolo + violazione di dati
8. **Assicurazione** — RC professionale + Cyber + violazione di
   dati con massimali conformi al mercato
9. **Reversibilità** — 30 giorni di conservazione post-restituzione
   poi cancellazione certificata

---

## 13. Lista di verifica per avvocato esterno

| # | Punto | Stato |
|---|---|---|
| 1 | Esattezza dei rinvii a Legge 247/2012 / D.Lgs. 139/2005 / D.Lgs. 39/2010 | Da verificare |
| 2 | Coerenza con il Codice Deontologico Forense / CNDCEC / Codice di Comportamento del Revisore Legale aggiornati | Da verificare |
| 3 | Trattamento del segreto professionale art. 622 c.p. per subincaricati LLM | Da verificare |
| 4 | Meccanismi di indipendenza per revisori, in particolare EIP + servizi diversi | Da verificare |
| 5 | Salvaguardie Cyrenza per società di consulenza senza professionisti regolamentati (rischio art. 348 c.p.) | Da verificare |
| 6 | Esattezza delle soglie antiriciclaggio + termini di conservazione (10 anni D.Lgs. 231/2007) | Da verificare |
| 7 | Conformità del MOG-231 + OdV ai requisiti D.Lgs. 231/2001 + Linee Guida Confindustria | Da verificare |
| 8 | Conformità Legge 190/2012 + D.Lgs. 33/2013 + linee guida ANAC dei workflow anticorruzione | Da verificare |
| 9 | Chiarezza dei ruoli RGPD (responsabile per conto vs titolare a seconda dell'incarico) | Da verificare |
| 10 | Classificazione alto rischio Reg. UE sull'IA (HR / scoring / settore pubblico / educazione) | Da verificare |
| 11 | Conformità D.Lgs. 63/2018 (segreti commerciali) delle misure di protezione | Da verificare |
| 12 | Requisiti AGID + ACN per consulenza alla PA + soggetti del Perimetro | Da verificare |
| 13 | Validazione delle pattuizioni MSA (limitazione di responsabilità, assicurazione) | Da verificare |
| 14 | Meccanismi information barrier per conflitti multi-cliente (in particolare audit / consulenza in società di revisione) | Da verificare |
| 15 | Protezione trasferimenti transfrontalieri (in particolare IT-US per fornitori LLM US) | Da verificare |

---

## 14. Allegati

### Allegato A — Glossario

* **CNF** — Consiglio Nazionale Forense
* **CNDCEC** — Consiglio Nazionale dei Dottori Commercialisti e
  degli Esperti Contabili
* **ODCEC** — Ordine dei Dottori Commercialisti e degli Esperti
  Contabili
* **MEF** — Ministero dell'Economia e delle Finanze
* **Consob** — Commissione Nazionale per le Società e la Borsa
* **EIP** — Ente di Interesse Pubblico
* **MOG-231** — Modello di Organizzazione, Gestione e Controllo
* **OdV** — Organismo di Vigilanza
* **ANAC** — Autorità Nazionale Anticorruzione
* **RPCT** — Responsabile della Prevenzione della Corruzione e
  Trasparenza
* **PTPCT** — Piano Triennale di Prevenzione della Corruzione e
  della Trasparenza
* **UIF** — Unità di Informazione Finanziaria (Banca d'Italia)
* **AGID** — Agenzia per l'Italia Digitale
* **ACN** — Agenzia per la Cybersicurezza Nazionale
* **DPO** — Data Protection Officer / Responsabile della Protezione
  dei Dati
* **DPIA / VIPD** — Data Protection Impact Assessment /
  Valutazione d'Impatto sulla Protezione dei Dati
* **TIA** — Transfer Impact Assessment
* **FRIA** — Fundamental Rights Impact Assessment
* **PEP** — Persona Politicamente Esposta
* **PA** — Pubblica Amministrazione

### Allegato B — Recapiti

* **DPO Cyrenza** — comunicato nell'Accordo di Nomina
* **Team sicurezza Cyrenza** — comunicato nel contratto quadro
* **Procedura di emergenza (incidente di sicurezza)** — hotline
  24/7 comunicata nell'Accordo di Nomina

---

## English Summary

This document is the Italian Consulting compliance narrative for
Cyrenza, the AI platform serving Italian consulting service
providers — strategy and management consultancies (MBB-style and
specialised boutiques); statutory audit firms registered with the
MEF Register and supervised by Consob for EIP engagements;
chartered-accountancy firms registered with the ODCEC; law firms
with consulting practice; HR consultancies; IT consultancies;
public-sector consultancies.

**Frameworks addressed:**

1. **Reserved-practice perimeters (UPL equivalents)** — R.D.L.
   1578/1933 + Law 247/2012 (legal-services reserved practice for
   bar-registered lawyers); D.Lgs. 139/2005 (chartered-accountant
   reserved practice for ODCEC-registered professionals);
   D.Lgs. 39/2010 (statutory audit reserved for MEF Register-listed
   auditors); art. 348 c.p. criminal sanction for unlicensed
   practice (up to 3 years + fine)
2. **Confidentiality** — art. 622 c.p. criminal-law confidentiality
   for lawyers, chartered accountants, statutory auditors (LLM
   providers contractually bound); D.Lgs. 63/2018 trade-secret
   regime (transposing Directive 2016/943)
3. **AML / CFT** — D.Lgs. 231/2007 (as amended by D.Lgs. 90/2017);
   chartered accountants, statutory auditors and lawyers (on
   specific operations) directly subject; UIF reporting; 10-year
   retention
4. **Corporate criminal liability — D.Lgs. 231/2001** — the
   Italian distinctive: Modello di Organizzazione, Gestione e
   Controllo (MOG-231) + Organismo di Vigilanza (OdV) is the
   exempting / mitigating circumstance for entity-level criminal
   liability; expanding catalogue of predicate offences (corporate,
   market abuse, AML, corruption — including art. 25 corruption
   added 2001 + art. 24-bis cyber, art. 25-quinquesdecies
   tax-related introduced by L. 157/2019); particularly significant
   for consultancies because (a) they themselves must adopt MOG-231,
   and (b) MOG-231 advisory is a major Italian consulting market
5. **Anti-corruption** — Law 190/2012 (Severino) + D.Lgs. 33/2013
   transparency; ANAC supervision; PTPCT for public bodies; arts.
   318-321 c.p. (public-sector bribery) + 2635 c.c. (private-sector
   bribery); particularly acute for consultancies with public-sector
   mandates and international engagements
6. **Data protection** — RGPD + D.Lgs. 196/2003 as modified by
   D.Lgs. 101/2018; consultancies typically act as processor for
   client personal data; controller status when running their own
   targeting / lead databases; coordination with the Garante per
   la protezione dei dati personali
7. **AI Act compliance** — high-risk classification possible for
   HR-screening consulting (Annex III §4), credit-scoring on behalf
   of banks (Annex III §5(b)), welfare-assessment consulting for
   public sector (Annex III §5(a)), education-admission consulting
   (Annex III §3); FRIA + human oversight + serious-incident
   documentation required for deployers
8. **Public-sector requirements** — AGID Linee Guida for cloud in
   the PA; ACN coordination for Perimetro di Sicurezza Nazionale
   Cibernetica subjects
9. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO 27018:2019;
   ISO 37001:2016 + 37301:2021 mappings available; AGID
   qualification target 2027 (critical for Italian public-sector
   consulting); ISO 42001:2023 AI management system target 2027

**Italy-specific notes:**

* Three reserved-practice frameworks bite at once: legal services
  (Law 247/2012), chartered accountancy (D.Lgs. 139/2005) and
  statutory audit (D.Lgs. 39/2010). Consultancies without in-house
  lawyers / commercialisti / revisori must structure work to stay
  outside these reserves; Cyrenza guardrails flag outputs
  approaching these boundaries
* Art. 622 c.p. criminal confidentiality drives a stricter
  contractual posture than RGPD alone — LLM providers bound by
  enhanced confidentiality clauses
* D.Lgs. 231/2001 corporate criminal liability is the Italian
  distinctive: MOG-231 + OdV adoption brings exempting /
  mitigating circumstance; consulting on MOG-231 design and
  attestation is a substantial Italian consulting market in
  itself
* Law 190/2012 + ANAC PTPCT framework drive the public-sector
  anti-corruption posture; private-sector covered by D.Lgs.
  231/2001 art. 25
* Milan (`eu-south-1`) is default region; PA + Perimetro di
  Sicurezza Nazionale Cibernetica require AGID + ACN-coordinated
  posture

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Matter-level isolation + Information Barriers (Chinese walls)
  for conflict management — critical for audit / advisory split
  inside MEF-registered audit firms
* Default hosting in `eu-south-1` (Milan); EU-only by default
* Foundation model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to
  source

**Contractual representations:**

* DPA under Art. 28 RGPD + criminal-confidentiality clause
  (art. 622 c.p.) for LLM providers
* Hosting commitment in chosen region; no transfer outside EU
  without explicit opt-in
* No reuse of tenant data for training (foundation models OR
  Cyrenza)
* Annual client right-to-audit + ad-hoc audit rights + audit access
  for Consob, ANAC and professional ordini on request
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees for pure consulting;
  no cap for professional gross-negligence on statutory audit
  mandates; uncapped for breach of professional confidentiality +
  personal data breaches

**Status:** DRAFT — outside Italian regulated-professions counsel
review pending. Verification checklist (15 items) provided in
section 13.

**Date:** May 2026
