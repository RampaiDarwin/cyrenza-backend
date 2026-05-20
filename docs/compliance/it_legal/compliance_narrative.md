# Cyrenza — Conformità ai requisiti applicabili agli studi legali italiani

**Stato:** BOZZA (da validare con avvocato italiano specializzato in diritto
del digitale + deontologia professionale prima della distribuzione ai clienti)
**Data della bozza:** Maggio 2026
**Ambito:** Conformità della piattaforma Cyrenza per studi legali italiani
iscritti agli ordini degli avvocati italiani (Consiglio Nazionale Forense
+ ordini territoriali)
**Audience:** CISO / DPO / Decano dello studio / Comitato etico interno;
giurista interno responsabile della valutazione di soluzioni IA giuridica;
auditor esterno

---

## 1. Sintesi esecutiva

Il presente documento descrive la postura di conformità di Cyrenza rispetto
ai requisiti normativi e deontologici applicabili agli studi legali italiani
quando utilizzano una piattaforma di IA per la produzione di prestazioni
giuridiche destinate ai loro clienti.

Cyrenza fornisce una piattaforma SaaS di intelligenza artificiale generativa
specializzata per verticale (legale, finanza, immobiliare commerciale +
residenziale, assicurazioni, consulenza, marketing, operazioni) con 187+
agenti specialisti.

**Quadri normativi e deontologici di riferimento:**

1. **Legge Forense — L. 247/2012** (Nuova disciplina dell'ordinamento della
   professione forense)
2. **Codice Deontologico Forense (CDF)** — adottato dal Consiglio Nazionale
   Forense (CNF), modificato successivamente
3. **Regolamento (UE) 2016/679 (RGPD)**
4. **D.Lgs. 196/2003 modificato da D.Lgs. 101/2018 (Codice Privacy)**
5. **D.Lgs. 231/2007 (Antiriciclaggio + finanziamento del terrorismo)** +
   relativi regolamenti UIF
6. **D.Lgs. 14/2019 (Codice della Crisi d'Impresa e dell'Insolvenza — CCII)**
7. **Regolamento (UE) 2024/1689 (AI Act)**
8. **Codice Penale — esp. art. 622** (sanzione penale del segreto
   professionale)
9. **Provvedimenti del Garante per la protezione dei dati personali**

---

## 2. Quadro deontologico (L. 247/2012 + CDF)

### 2.1 Principi essenziali della professione forense

La professione forense in Italia si esercita nel rispetto dei principi
essenziali stabiliti dalla **L. 247/2012** + **CDF**:

* **Indipendenza** (art. 3 L. 247/2012 + art. 9 CDF) — l'avvocato deve
  esercitare in piena autonomia ed indipendenza
* **Lealtà, probità, dignità, decoro, diligenza, competenza**
* **Riservatezza** (art. 13 CDF)
* **Difesa dei diritti e degli interessi della parte assistita**

Cyrenza è progettata per preservare questi principi: la piattaforma
fornisce strumenti di supporto alla decisione e alla produzione di
contenuti, senza sostituirsi al giudizio professionale dell'avvocato. Le
prestazioni prodotte con l'aiuto di Cyrenza sono opera dell'avvocato,
che ne assume la responsabilità professionale integrale.

### 2.2 Segreto professionale

Il **CDF art. 13** dispone che il segreto professionale dell'avvocato è
**assoluto e illimitato nel tempo**. Copre:

* L'identità del cliente
* L'oggetto e il contenuto dell'incarico
* Le corrispondenze (salvo quelle "non riservate" espressamente designate)
* I documenti consegnati
* Le note di colloquio
* Tutti gli elementi di cui l'avvocato è venuto a conoscenza nel corso
  della propria attività

**Sanzione penale:** L'**articolo 622 del Codice Penale** sanziona con
**reclusione fino a un anno o multa fino a € 516** la rivelazione del
segreto professionale (procedibile a querela). Sanzioni disciplinari più
severe sono previste dal CDF.

**Conseguenze per l'utilizzo di Cyrenza:**

1. **Hosting dei dati in giurisdizione rispettosa del segreto
   professionale** — Cyrenza offre hosting in Italia (regione `eu-west-3`
   Milano in valutazione; `eu-west-1` Dublino di default), Francia, Germania,
   o Irlanda, evitando giurisdizioni incompatibili.

2. **Isolamento stretto tra studi (multi-tenancy)** — i dati di uno studio
   non sono mai accessibili ad altro studio cliente. Sicurezza tecnica:
   Row-Level Security PostgreSQL + isolamento Weaviate per tenant +
   crittografia per tenant.

3. **Isolamento per pratica (matter-level isolation)** — all'interno
   dello stesso studio, Cyrenza permette l'isolamento per pratica del
   cliente, facilitando l'implementazione di muraglie cinesi (ethical
   walls) per conflitti d'interesse.

4. **Nessun uso dei dati del cliente per addestramento dei modelli** —
   i dati trattati da Cyrenza per uno studio cliente NON sono mai
   utilizzati per addestrare o migliorare i modelli di fondazione
   (Anthropic Claude, OpenAI GPT, Google Gemini). Impegno contrattuale.

5. **Divieto di accesso del personale Cyrenza ai dati del cliente** —
   il personale Cyrenza non ha accesso ai dati professionali degli studi
   clienti salvo richiesta esplicita per supporto tecnico. Ogni
   intervento è tracciato in log di audit inalterabile.

6. **Crittografia end-to-end** — dati cifrati a riposo (AES-256) e in
   transito (TLS 1.3). Chiavi gestite via KMS con rotazione periodica.

### 2.3 Conflitti d'interesse

L'**articolo 24 CDF** vieta all'avvocato di assumere incarichi in conflitto
d'interesse o di utilizzare informazioni riservate di un cliente in
pregiudizio o senza consenso.

Cyrenza facilita la conformità:

* **Meccanismo nativo di muraglie cinesi**
* **Rilevamento dei conflitti** — agente `legal-conflict-checker`
* **Audit log inalterabile** degli accessi cross-matter
* **Validazione amministratore** dello studio per la rimozione di una
  muraglia

### 2.4 Lavori del Consiglio Nazionale Forense (CNF) sull'IA

Il CNF ha avviato lavori sull'utilizzo dell'intelligenza artificiale
nell'esercizio professionale. Orientamenti in corso:

* **Dovere di competenza** — l'avvocato che utilizzi IA deve
  comprenderne i limiti e verificare sistematicamente le produzioni
* **Dovere di informazione del cliente** — informare il cliente
  dell'utilizzo di strumenti IA
* **Dovere di prudenza** — non affidare all'IA compiti che richiedono
  giudizio umano
* **Verifica sistematica delle produzioni** — l'avvocato deve rileggere
  e verificare ogni produzione IA prima di includerla in prestazione
  al cliente

Cyrenza integra dispositivi tecnici per facilitare la conformità:

* **Sistema di revisore automatico (artifact reviewer)**
* **Marker di provenienza (PROV markers)**
* **Indicatori di affidabilità**

---

## 3. Protezione dei dati personali (RGPD + Codice Privacy)

### 3.1 Quadro generale

Cyrenza tratta dati personali come **responsabile del trattamento ai
sensi dell'art. 4.8 RGPD** (responsabile esterno / data processor) per
conto degli studi clienti, che sono **titolari del trattamento ai sensi
dell'art. 4.7 RGPD**.

**Basi giuridiche del trattamento:**

* Esecuzione del contratto (art. 6.1.b RGPD)
* Interesse legittimo del titolare (art. 6.1.f RGPD) — miglioramento
  del servizio, sicurezza
* Consenso (art. 6.1.a RGPD) — funzionalità opzionali

### 3.2 Categorie di dati trattati

* **Dati di identificazione utente** — nome, cognome, indirizzo email
  professionale, funzione, studio
* **Dati professionali consegnati dal cliente** — documenti giuridici,
  note, analisi, comunicazioni, atti processuali (alcuni possono
  contenere dati personali di terzi)
* **Dati tecnici** — log di accesso, metriche di prestazione

**Dati sensibili** (art. 9 RGPD + arts. 75-99 Codice Privacy) — Cyrenza
può trattare dati sensibili nell'utilizzo da parte degli avvocati. Il
trattamento è regolato da:

* Regime generale RGPD + Codice Privacy
* L. 219/2017 + arts. 75-99 Codice Privacy per dati sanitari
* Codice di deontologia per i giornalisti (Garante)

### 3.3 Localizzazione dei dati + trasferimenti internazionali

**Regioni di archiviazione disponibili per studi italiani:**

* **Italia (Milano)** — `eu-west-3` (in valutazione; previsione H2 2026)
* **Irlanda (Dublino)** — `eu-west-1` (default attuale)
* **Germania (Frankfurt)** — `eu-central-1`
* **Francia (Parigi)** — `eu-west-3`

**Trasferimenti fuori UE:**

Impegno a non trasferire dati dello studio cliente fuori dall'UE senza
consenso esplicito, eccetto:

* Chiamate API ai modelli di fondazione — di default in regioni
  europee; trasferimenti fuori UE solo se il modelo richiesto non è
  disponibile in regione UE e con consenso del tenant
* Supporto tecnico — accesso del personale Cyrenza basato fuori UE
  solo su richiesta esplicita + tracciabilità completa

**Garanzie per trasferimenti fuori UE (art. 46 RGPD):**

* Clausole contrattuali tipo (CCT) della Commissione europea
  (Decisione 2021/914)
* Valutazione d'impatto dei trasferimenti (TIA) conforme alla sentenza
  CGUE Schrems II (C-311/18, 16 luglio 2020)
* Misure supplementari tecniche (crittografia end-to-end,
  pseudonimizzazione)
* Nessun trasferimento agli Stati Uniti di dati coperti dal segreto
  professionale italiano senza accordo esplicito + DPA rinforzato

### 3.4 Diritti degli interessati

Cyrenza fornisce gli strumenti tecnici per rispondere ai diritti:

* **Diritto di accesso** (art. 15 RGPD) — endpoint API + export GDPR
* **Diritto di rettifica** (art. 16 RGPD)
* **Diritto alla cancellazione** (art. 17 RGPD) — endpoint
  `/v1/gdpr/data-purge` con cascata completa + termine 30 giorni
* **Diritto di limitazione** (art. 18 RGPD)
* **Diritto alla portabilità** (art. 20 RGPD)
* **Diritto di opposizione** (art. 21 RGPD)
* **Decisioni automatizzate** (art. 22 RGPD) — Cyrenza non prende
  decisioni puramente automatizzate con effetti giuridici

### 3.5 Sicurezza del trattamento (art. 32 RGPD)

* **Crittografia** — AES-256 a riposo; TLS 1.3 in transito; rotazione
  chiavi 90 giorni
* **Pseudonimizzazione** — ove tecnicamente possibile
* **Disponibilità** — SLA 99,9%; backup giornalieri; PRA testato
  annualmente
* **Test di sicurezza** — pen-test trimestrale da terzo esterno
  qualificato; audit annuale SOC 2 Type II; certificazione ISO 27001
  + ISO 27018
* **Rilevamento intrusioni** — SIEM 24/7 + team SOC dedicato
* **Gestione incidenti** — procedura documentata + notifica Garante in
  72h in caso di violazione (art. 33 RGPD) + notifica agli studi
  clienti in 24h

### 3.6 Notifica delle violazioni (artt. 33-34 RGPD)

* **Garante** — 72 ore
* **Studio cliente** — 24 ore
* **Interessati** (art. 34 RGPD) — sotto responsabilità dello studio
  cliente con assistenza Cyrenza

### 3.7 Responsabile della Protezione dei Dati (DPO)

Cyrenza ha designato un DPO comunicato nel DPA con ogni studio cliente.

### 3.8 Autorità di controllo — Garante per la protezione dei dati personali

Il **Garante per la protezione dei dati personali**, sede in Piazza
Venezia 11, 00187 Roma, è l'autorità competente per Cyrenza in Italia.

Cyrenza coopera pienamente con il Garante. Gli studi clienti conservano
il diritto di reclamo al Garante.

---

## 4. Antiriciclaggio e finanziamento del terrorismo (D.Lgs. 231/2007)

### 4.1 Quadro applicabile agli avvocati italiani

Gli avvocati italiani sono soggetti agli obblighi antiriciclaggio
conforme all'**art. 3 comma 4 D.Lgs. 231/2007** quando partecipano a:

* Operazioni finanziarie o immobiliari per il cliente
* Costituzione, gestione, o amministrazione di società
* Costituzione, gestione, o amministrazione di trust o strutture
  similari
* Creazione, gestione, o amministrazione di fondi di investimento
* Compravendita di aziende, partecipazioni, o azioni

L'autorità di controllo è la **UIF (Unità di Informazione Finanziaria
per l'Italia)**, organismo della Banca d'Italia, che riceve le SOS
(Segnalazioni di Operazioni Sospette).

### 4.2 Apporto di Cyrenza alla conformità antiriciclaggio

* **Verifica dell'identità del cliente (KYC)** — agente
  `legal-client-onboarding` produce schede KYC strutturate
* **Valutazione del rischio** — classificazione del rischio AML
* **Documentazione delle diligenze** — tracciabilità automatica
* **Filtraggio sanzioni** — integrazione opzionale con liste
  consolidate (UE, OFAC, ONU)

**IMPORTANTE:** Cyrenza non si sostituisce al giudizio dell'avvocato
nella qualificazione di una situazione come sospetta ai sensi dell'art.
35 D.Lgs. 231/2007. La SOS resta decisione dell'avvocato.

### 4.3 Conservazione dei dati antiriciclaggio

Conforme all'**art. 31 D.Lgs. 231/2007**, gli avvocati devono conservare
la documentazione **per 10 anni** dal termine della prestazione
professionale.

Cyrenza configura automaticamente un periodo di retention di 10 anni per
schede KYC + documenti di diligenza AML, con blocco contro la
cancellazione anticipata.

---

## 5. AI Act — Regolamento europeo 2024/1689

### 5.1 Applicazione a Cyrenza e agli studi utenti

Il Regolamento (UE) 2024/1689 è entrato in vigore il 1° agosto 2024 con
applicazione progressiva (2025-2027).

**Classificazione di Cyrenza:** Sistema IA per finalità generali (GPAI)
ai sensi dell'art. 3.63 AI Act, basato su modelli di fondazione. Come
integratore (art. 25), Cyrenza assume:

* Documentazione tecnica (art. 53)
* Politica di rispetto del diritto d'autore (art. 53.1.c)
* Trasparenza (art. 53.1.d)
* Marcatura degli output generati da IA (art. 50.2)

**Applicazioni ad alto rischio (Allegato III):**

* Allegato III §8.a — Sistemi IA destinati ad essere utilizzati da
  un'autorità giudiziaria o per suo conto. Studi prestatori di servizi
  ad autorità giudiziarie agiscono come **deployer** (art. 3.4) e
  assumono:
  - Valutazione d'impatto sui diritti fondamentali (FRIA) (art. 27)
  - Sorveglianza umana adeguata (art. 14)
  - Documentazione di incidenti gravi (art. 73)

Cyrenza fornisce il quadro tecnico (log esaustivi, meccanismi di
sorveglianza umana, alert automatici).

### 5.2 Implementazione italiana dell'AI Act

* **ACN (Agenzia per la Cybersicurezza Nazionale)** + **AGID** —
  coordinamento per l'implementazione AI Act
* **Garante** — per aspetti dati personali + biometria
* **Consob + Banca d'Italia + IVASS** — per servizi finanziari +
  assicurativi
* **D.D.L. AI italiano** — in corso di approvazione parlamentare
  (anticipato 2025) per disposizioni nazionali addizionali su IA
  generativa + modelli di fondazione

### 5.3 Obbligo di informazione del cliente (art. 50 AI Act)

Per gli studi utenti:
* Raccomandazione: includere menzione nei mandati o nelle condizioni
  generali precisando l'utilizzo di IA nella produzione di prestazioni

---

## 6. Certificazioni e audit

* **SOC 2 Type II** — audit annuale; report disponibile sotto NDA
* **ISO 27001:2022** — vigente
* **ISO 27018:2019** — vigente
* **ACN qualificazione** (Agenzia per la Cybersicurezza Nazionale) —
  per cloud serving pubbliche amministrazioni; in valutazione (target
  2027)
* **AGID Conformità** — per cloud pubblico; valutazione in corso
* **Pen-test trimestrale** — terzo esterno qualificato
* **Audit annuale ISO 27001 + 27018** — organismo certificatore
  accreditato

---

## 7. Postura di controllo

### 7.1 Governance

* Comitato Direttivo Sicurezza — trimestrale
* Politica di sicurezza dell'informazione formalizzata + revisione
  annuale
* Codice di condotta + formazione obbligatoria annuale

### 7.2 Identità e controllo accessi

* SSO obbligatorio per accesso al control plane Cyrenza
* MFA obbligatorio per amministratori
* Principio del minimo privilegio
* Revisione trimestrale dei diritti di accesso
* Revoca entro un'ora dalla cessazione del rapporto di lavoro

### 7.3 Protezione dei dati

* Crittografia a riposo AES-256 (KMS, rotazione 90 giorni)
* Crittografia in transito TLS 1.3 minimo
* Tokenizzazione di identificativi sensibili nei log
* Anonimizzazione/pseudonimizzazione per sviluppo + test

### 7.4 Riservatezza del cliente

* Multi-tenancy stretto — Row-Level Security PostgreSQL + isolamento
  Weaviate per tenant + crittografia per tenant
* Isolamento per pratica opzionale
* Nessun "machine learning su dati del cliente" senza opt-in esplicito

### 7.5 Muraglie cinesi (Ethical Walls)

* Meccanismo nativo per studi multi-pratica
* Audit log inalterabile degli accessi cross-matter
* Validazione amministratore dello studio per rimozione

### 7.6 Gestione incidenti

* Piano di risposta documentato + testato annualmente
* Team SOC 24/7
* SLA notifica: 24h studi / 72h Garante / immediato (< 4h) per
  incidenti maggiori

### 7.7 Audit + journalizzazione

* Log accessi 12 mesi (estendibile fino a 7 anni)
* Log immutabili (write-once) per operazioni critiche
* Export disponibile via API
* Rilevamento anomalie da SIEM + alert real-time

---

## 8. Rappresentazioni e garanzie contrattuali

Nel Master Service Agreement (MSA):

1. **Conformità normativa** — RGPD, AI Act, normativa italiana ed
   europea applicabile
2. **Hosting** — regione scelta (default Irlanda; Italia H2 2026); no
   trasferimento fuori UE senza consenso
3. **No riutilizzo dati** — nessun addestramento di modelli, nessun
   miglioramento di Cyrenza per altri studi senza opt-in
4. **Sub-fornitori** — lista comunicata + notifica preventiva di
   modifiche
5. **Diritto di audit cliente** — annuale, in presenza o remoto, con
   preavviso
6. **Reversibilità** — restituzione in formato standard; cancellazione
   completa entro 30 giorni
7. **Limitazione di responsabilità** — 12 mesi di canoni standard SaaS
   B2B; senza tetto per violazione segreto professionale + dati
   personali
8. **Assicurazione professionale** — RC professionale + cyber + data
   breach

---

## 9. Lista di verifica per avvocato-consulente esterno (DRAFT review)

| # | Punto da verificare | Stato |
|---|---|---|
| 1 | Esattezza dei riferimenti CDF (numerazione, contenuto) | Da verificare |
| 2 | Coerenza con giurisprudenza recente sul segreto professionale + Cod. Penale art. 622 | Da verificare |
| 3 | Coerenza con posizioni recenti del CNF su IA giuridica | Da verificare |
| 4 | Esattezza soglie + tempi antiriciclaggio (D.Lgs. 231/2007) | Da verificare |
| 5 | Validazione struttura titolare / responsabile per Cyrenza | Da verificare |
| 6 | Conformità procedura notifica Garante (72h + 24h studio) | Da verificare |
| 7 | Esattezza riferimenti AI Act (specialmente Allegato III §8.a) | Da verificare |
| 8 | Adeguatezza menzione su trasferimenti fuori UE post-Schrems II | Da verificare |
| 9 | Validazione raccomandazioni operative | Da verificare |
| 10 | Coerenza retention antiriciclaggio (10 anni — coincide con Spagna) | Da verificare |
| 11 | Conformità procedura UIF + filtraggio SOS | Da verificare |
| 12 | Validazione certificazioni (ACN target 2027) | Da verificare |
| 13 | Validazione clausole contrattuali MSA | Da verificare |
| 14 | Adeguatezza governance per AI Act italiano (D.D.L. in corso) | Da verificare |
| 15 | Verifica procedura reversibilità (30 giorni vs requisiti ordinistici) | Da verificare |
| 16 | Adeguatezza sezione D.Lgs. 231/2001 (responsabilità amministrativa enti) per studi associati | Da verificare |

---

## 10. Allegati

### Allegato A — Glossario

* **CNF** — Consiglio Nazionale Forense
* **CDF** — Codice Deontologico Forense
* **Garante** — Garante per la protezione dei dati personali
* **UIF** — Unità di Informazione Finanziaria per l'Italia
* **ACN** — Agenzia per la Cybersicurezza Nazionale
* **AGID** — Agenzia per l'Italia Digitale
* **DPO** — Data Protection Officer / Responsabile della Protezione
  dei Dati
* **DPA** — Data Processing Agreement
* **SOS** — Segnalazione di Operazione Sospetta (antiriciclaggio)
* **TIA** — Transfer Impact Assessment
* **FRIA** — Fundamental Rights Impact Assessment

### Allegato B — Coordinate

* **DPO Cyrenza** — comunicato nel DPA
* **Team sicurezza Cyrenza** — comunicato nel contratto-quadro
* **Procedura d'urgenza (incidente sicurezza)** — hotline 24/7
  comunicata nel DPA

---

## English Summary

This document is the Italian Legal compliance narrative for Cyrenza,
the AI platform serving Italian law firms registered with the Consiglio
Nazionale Forense (CNF) + territorial bar associations.

**Frameworks addressed:**

1. **Profession of avvocato** — L. 247/2012 (Nuova disciplina
   dell'ordinamento della professione forense); Codice Deontologico
   Forense (CDF) of CNF
2. **Professional secrecy** — Article 622 Codice Penale (criminal
   sanction: up to 1 year prison or fine, prosecuted on complaint);
   CDF Article 13 (secrecy "absolute and unlimited in time")
3. **Data protection** — GDPR + Codice Privacy (D.Lgs. 196/2003 +
   D.Lgs. 101/2018); Garante per la protezione dei dati personali
   supervisory authority; first EU AI authority enforcement (ChatGPT
   case March 2023); 72-hour breach notification (Cyrenza commits to
   24-hour notification to client firms)
4. **AML** — D.Lgs. 231/2007 (antiriciclaggio); 10-year retention of
   KYC documents (matches Spain; longer than France's 5 years); UIF
   (Banca d'Italia) reporting via SOS
5. **EU AI Act 2024/1689** — phased application 2025-2027; ACN +
   AGID coordination + Garante for data-protection aspects; D.D.L.
   AI italiano pending; Annex III §8a covers AI used by/for judicial
   authorities; FRIA + human oversight obligations
6. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO 27018:2019;
   ACN + AGID qualifications target 2027 for public-sector deployments

**Italy-specific notes:**

* Italy was the first EU jurisdiction to enforce against generative AI
  (Garante's March 2023 ChatGPT decision); Cyrenza's design accommodates
  the more interventionist Italian regulator posture
* D.Lgs. 231/2001 on corporate criminal liability of entities is
  particularly relevant for legal firms organized as associations or
  partnerships
* Italian "voto di lista" (slate voting) and other shareholder-rights
  mechanisms unique to Italy require careful handling in M&A workflows

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Matter-level isolation + ethical walls for conflict-of-interest
  management
* Default hosting in `eu-west-1` (Dublin); Italian Milan region
  (`eu-west-3` planned H2 2026); options for Frankfurt and Paris
* Cross-border AI inference disabled by default; opt-in
* Foundation model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to source

**Contractual representations:**

* Hosting commitment in chosen region; no transfer outside EU without
  explicit opt-in
* No reuse of tenant data for training (foundation models OR Cyrenza)
* Annual client right-to-audit
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for professional
  secrecy + personal data breaches

**Status:** DRAFT — outside Italian counsel review pending. Verification
checklist (16 items) provided in section 9.

**Date:** May 2026
