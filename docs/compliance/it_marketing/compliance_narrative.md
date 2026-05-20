# Cyrenza — Conformità per agenzie di marketing italiane e team di marketing interni

**Status:** BOZZA (da validare da avvocato italiano specializzato in
diritto della pubblicità, concorrenza sleale e protezione dei dati
personali prima della distribuzione ai clienti)
**Data:** maggio 2026
**Ambito:** Conformità della piattaforma Cyrenza per agenzie
pubblicitarie italiane, agenzie di comunicazione, agenzie di
relazioni pubbliche, agenzie di performance marketing, agenzie di
influencer marketing, nonché per team di marketing interni di
imprese italiane — operatori pubblicitari soggetti
all'autodisciplina dello IAP, alla supervisione di AGCOM, alla
polizia commerciale dell'AGCM e alla regolamentazione dei dati
personali del Garante per la protezione dei dati personali
**Destinatari:** CMO / Direttore marketing / Responsabile
Protezione Dati (DPO) / Direzione generale / Responsabile
compliance della società cliente; avvocato interno che valuta
soluzioni IA per il marketing; revisore esterno; membro IAP /
osservatore AGCM

---

## 1. Sintesi esecutiva

Il presente documento descrive la posizione di conformità di
Cyrenza rispetto ai requisiti regolamentari applicabili alle
agenzie di marketing italiane e ai team di marketing interni che
utilizzano una piattaforma di IA generativa per produrre output
di marketing — piani di campagna, brief creativi, piani di
performance, audit SEO, comunicati stampa, brief per influencer,
contenuti generati da IA.

Cyrenza è una piattaforma SaaS di IA generativa specializzata per
settori (Legale, Finanza, Assicurazioni, Real Estate commerciale,
Real Estate residenziale, Consulenza, Marketing, Operations
aziendali) con oltre 187 agenti specializzati. Il vertical
Marketing comprende 10 agenti specializzati (Brand, Performance,
Content, SEO, Lifecycle, Influencer, RP, Comunicazione di crisi,
Analyst-Relations, Awards) più due reviewer specializzati
(`system-reviewer-marketing-brand` +
`system-reviewer-marketing-performance`).

**Quadri regolamentari e professionali:**

1. **Codice del Consumo (D.Lgs. 6 settembre 2005, n. 206)** —
   pratiche commerciali sleali (artt. 18-27 quater); ingannevoli
   (art. 21); aggressive (art. 24); pratiche commerciali sleali
   tra imprese e consumatori
2. **D.Lgs. 2 agosto 2007, n. 145** — pubblicità ingannevole +
   pubblicità comparativa illecita tra imprese; trasposizione
   Direttiva 2006/114/CE
3. **AGCM (Autorità Garante della Concorrenza e del Mercato)** —
   attuazione amministrativa Codice del Consumo + D.Lgs. 145/2007;
   sanzioni fino a 5 milioni di euro per pratiche commerciali
   ingannevoli
4. **IAP (Istituto dell'Autodisciplina Pubblicitaria)** — organo
   di autodisciplina; Codice di Autodisciplina della Comunicazione
   Commerciale (CACC); Giurì per le decisioni vincolanti per gli
   aderenti
5. **GDPR + Codice Privacy (D.Lgs. 30 giugno 2003, n. 196 come
   modificato dal D.Lgs. 101/2018)** — base giuridica del marketing
   diretto (art. 6.1.f interesse legittimo; art. 21 opposizione)
6. **Garante per la protezione dei dati personali** — autorità
   di controllo; Provvedimento 13 maggio 2021 sui cookie;
   Provvedimento 9 marzo 2023 su ChatGPT (estensione alla
   personalizzazione IA)
7. **D.Lgs. 9 aprile 2003, n. 70** — commercio elettronico e
   servizi della società dell'informazione; opt-in per
   comunicazioni commerciali elettroniche
8. **AGCOM (Autorità per le Garanzie nelle Comunicazioni)** —
   regolamentazione audiovisiva; Codice di autoregolamentazione
   sull'informazione politica
9. **Regolamento (UE) 2024/1689 (Regolamento IA / IA Act)** —
   art. 50 obblighi di trasparenza per deepfake; art. 52 marcatura
   per modelli IA general purpose (GPAI)
10. **Codici settoriali** — D.Lgs. 219/2006 farmaci; Legge 165/1962
    tabacco; Legge 296/2006 + decreti gioco; D.Lgs. 21/2014
    pratiche commerciali finanziarie

---

## 2. Quadro di autodisciplina pubblicitaria

### 2.1 IAP — Autodisciplina

L'**IAP (Istituto dell'Autodisciplina Pubblicitaria)** è
l'organismo di autoregolamentazione pubblicitaria italiano,
operativo dal 1966. L'IAP funziona attraverso :

* **Codice di Autodisciplina della Comunicazione Commerciale
  (CACC, 70a edizione, 2024)** — corpus deontologico pubblicitario
  in continua evoluzione
* **Comitato di Controllo** — pre-screening + pareri preventivi
* **Giurì** — istanza giurisdizionale interna; decisioni
  vincolanti per gli aderenti; 30 giorni di trattamento standard
* **Codici settoriali** — Codice integrale + Codice di
  autoregolamentazione del settore dell'alimentare per la
  comunicazione commerciale televisiva rivolta ai bambini
* **Pareri preventivi** — servizio confidenziale per gli inserzionisti
  (~10 000 pareri annuali)

### 2.2 AGCM — Antitrust + consumatori

L'**AGCM (Autorità Garante della Concorrenza e del Mercato)**
attua il diritto del consumo e della concorrenza :

* Pratiche commerciali sleali (artt. 18-27 quater Codice del
  Consumo); sanzioni fino a 5 milioni di euro per infrazione
* Pubblicità ingannevole tra imprese (D.Lgs. 145/2007)
* Concorrenza sleale; aiuti di Stato; conflitti di interesse
* Sanzioni recenti elevate verso Big Tech per dark patterns,
  greenwashing, pratiche commerciali aggressive

### 2.3 AGCOM — Comunicazioni audiovisive

L'**AGCOM (Autorità per le Garanzie nelle Comunicazioni)**
regolamenta :
* Settori audiovisivi e radiofonici
* Telecomunicazioni
* Servizi postali
* Editoria

Per il marketing : controllo della pubblicità trasmessa,
identificazione dei prodotti audiovisivi (incluso prodotti delle
piattaforme di video sharing post-recepimento Direttiva SMA);
applicazione delle regole di tutela dei minori.

### 2.4 Implicazioni per l'utilizzo di Cyrenza

I reviewer Cyrenza (`system-reviewer-marketing-brand` +
`system-reviewer-marketing-performance`) applicano il supplemento
IT a ogni output di marketing :

* **M-T1.** Conformità Codice del Consumo — pratiche sleali +
  ingannevoli + aggressive
* **M-T2.** Conformità AGCM — provvedimenti recenti
* **M-T3.** Conformità IAP — CACC e codici settoriali
* **M-T4.** Conformità D.Lgs. 145/2007 — pubblicità ingannevole +
  comparativa
* **M-T5.** Conformità Garante — marketing + cookie

* **P-T1.** Conformità Provvedimento Garante 13 maggio 2021 su
  cookie
* **P-T2.** Conformità Provvedimento Garante 9 marzo 2023 su
  ChatGPT — personalizzazione IA
* **P-T3.** Conformità D.Lgs. 70/2003 — opt-in elettronico
* **P-T4.** Conformità AGCM — dark patterns + ingannevole
* **P-T5.** Conformità Registro Pubbliche Opposizioni (RPO) —
  opt-out telefonico

---

## 3. Codice del Consumo — pratiche commerciali sleali

### 3.1 Art. 21 — Pratiche commerciali ingannevoli

Una pratica commerciale è ingannevole se :

a) Contiene informazioni non rispondenti al vero o, seppure di
   fatto corrette, in qualsiasi modo, anche nella sua presentazione
   complessiva, induce o è idonea ad indurre in errore il
   consumatore medio
b) Riguarda elementi essenziali quali : esistenza o natura del
   prodotto; caratteristiche principali (disponibilità, vantaggi,
   rischi, esecuzione, composizione, accessori, assistenza
   post-vendita, modalità di gestione dei reclami, metodo e data
   di fabbricazione o prestazione); origine geografica o
   commerciale; risultati attesi o test su prodotto; prezzo
   o modo di calcolarlo; necessità di servizio, parti, ricambio
   o sostituzione; identità, qualità e diritti del professionista;
   diritti del consumatore (incluso garanzia legale)
c) Induce o è idonea ad indurre il consumatore medio ad assumere
   una decisione di natura commerciale che non avrebbe altrimenti
   preso

### 3.2 Art. 22 — Omissioni ingannevoli

Una pratica commerciale è considerata ingannevole se, nel contesto
fattuale concreto, omette o nasconde informazioni rilevanti di
cui il consumatore medio ha bisogno per assumere una decisione
consapevole.

### 3.3 Art. 24 — Pratiche commerciali aggressive

Sono aggressive le pratiche che, considerato il contesto, mediante
molestie, coercizione, anche fisica, indebito condizionamento,
limitano o sono idonee a limitare considerevolmente la libertà di
scelta del consumatore.

### 3.4 Sanzioni

* **Civili** — cessazione della pratica; rimedi inibitori; danni
* **Amministrative** — AGCM : multa da 5 000 a 5 milioni di euro
  (Codice del Consumo art. 27); aggravanti per gravità (per
  professionista, popolazione di consumatori coinvolta, durata,
  utili realizzati, recidiva)
* **Penali** — D.Lgs. 145/2007 sanzioni amministrative da 5 000
  a 500 000 euro (B2B)

### 3.5 Greenwashing — quadro emergente

La trasposizione italiana della Direttiva (UE) 2024/825 (Empowering
Consumers for the Green Transition) è in preparazione (chiusura
2026). Anticipa :
* Divieto di affermazioni generiche senza prove (sostenibile,
  ecologico, climaticamente neutro)
* Divieto di affermazioni di prestazione ambientale futura senza
  impegno chiaro e verificabile + verifica indipendente
* Obbligo di rivelare meccanismi di compensazione di CO2

AGCM ha già sanzionato pratiche di greenwashing recenti (Eni
Diesel+ 5M€ nel 2020; San Benedetto 50k€ nel 2023; Alcantara/Faber
nel 2024).

Reviewer Cyrenza marca affermazioni di greenwashing non documentate
come `blocking`.

---

## 4. Conformità privacy + cookie per il marketing

### 4.1 Codice Privacy + GDPR — base normativa

Il **Codice Privacy (D.Lgs. 196/2003 come modificato dal D.Lgs.
101/2018)** integra il GDPR nell'ordinamento italiano. Per il
marketing :
* **Art. 130** — comunicazioni indesiderate (opt-in obbligatorio
  per email/SMS marketing)
* **Art. 132** — conservazione dati di traffico telefonico/
  elettronico
* **Considerando 47 GDPR** — interesse legittimo per direct
  marketing potenzialmente applicabile, ma prevalentemente con
  consenso preferito dal Garante

### 4.2 Provvedimento Garante 13 maggio 2021 sui cookie

Il Garante ha pubblicato linee guida specifiche sui cookie con
criteri stringenti :
* **Rifiuto altrettanto facile dell'accettazione** — pulsante
  "rifiuta tutti" allo stesso livello di "accetta tutti";
  equivalente in visibilità; nessun percorso nascosto per rifiutare
* **Granularità** — consenso separato per finalità
* **No pre-flag** — consenso attivo richiesto
* **Memorizzazione del consenso** — massimo 6 mesi
  (raccomandazione)
* **Informativa preventiva** — finalità identificate chiaramente
* **Diritto a revocare** — almeno tanto accessibile quanto il
  consenso

### 4.3 Provvedimento Garante 9 marzo 2023 su ChatGPT

Il Garante è intervenuto su OpenAI/ChatGPT con :
* Limitazione provvisoria del trattamento (poi revocata dopo
  conformità)
* Estensione dei principi alla personalizzazione IA in marketing
* Trasparenza algoritmi + controllo età + base giuridica per
  addestramento

Implicazioni per Cyrenza : trasparenza dei modelli IA usati;
informativa su training dei dati; possibilità di opt-out.

### 4.4 Pratica sanzionatoria del Garante

Il Garante ha incrementato le sanzioni :
* TIM : 27,8 milioni di euro (gennaio 2020) — telemarketing
* Vodafone : 12,3 milioni di euro (novembre 2020) — telemarketing
* Eni Gas e Luce : 11,5 milioni di euro (gennaio 2020)
* Foodinho/Glovo : 2,6 milioni di euro (luglio 2021) — algoritmico
* OpenAI : 15 milioni di euro (dicembre 2024) — ChatGPT
* Trenitalia : 5 milioni di euro (2023)

Reviewer Cyrenza marca implementazioni cookie non conformi come
`blocking`.

---

## 5. Regole di marketing diretto

### 5.1 Email marketing — D.Lgs. 70/2003 + Codice Privacy

Quadro opt-in per marketing via email :
* **D.Lgs. 70/2003 art. 9** — comunicazioni commerciali tramite
  posta elettronica devono essere identificate come tali e devono
  essere chiaramente identificati il soggetto inviante
* **Codice Privacy art. 130 + GDPR** — consenso preventivo
  obbligatorio (opt-in)
* **Soft opt-in clienti esistenti** — ammesso per prodotti/servizi
  similari acquistati, con possibilità di opposizione chiara fin
  dalla raccolta e in ogni comunicazione
* **B2B (email aziendali)** — interpretazione Garante : se
  l'email identifica la persona fisica (anche professionalmente),
  consenso necessario salvo carve-out
* **Informazione obbligatoria** — identità, finalità, diritto di
  opposizione (GDPR art. 21)

### 5.2 SMS marketing — Codice Privacy

SMS = comunicazione elettronica equivalente all'email → opt-in
B2C; soft opt-in B2C cliente; senza soft opt-in B2B.

### 5.3 Telemarketing — Registro Pubbliche Opposizioni (RPO)

Il **Registro Pubbliche Opposizioni (RPO)** è il registro nazionale
italiano di opposizione al telemarketing :
* **Legge 5/2018 + DPR 178/2010** — istituzione del RPO
* **DPR 26 ottobre 2020** — estensione del RPO ai numeri di
  cellulare e indirizzi postali (operativa da luglio 2022)
* **Consultazione obbligatoria** — almeno 1 volta al mese; ogni
  campagna deve verificare il database RPO recente
* **Sanzioni** — Garante : multe fino a 20 milioni di euro o 4 %
  del fatturato globale annuo

Reviewer Cyrenza integra la consultazione RPO in qualunque piano
di telemarketing.

### 5.4 Marketing postale — GDPR + RPO postale

Il marketing diretto postale si basa su GDPR art. 6.1.f
(interesse legittimo + Considerando 47) :
* Informazione del destinatario (art. 14 GDPR)
* Rispetto del RPO postale (esteso 2022)
* Diritto di opposizione in qualsiasi momento (art. 21)

---

## 6. Influencer e divulgazione delle partnership

### 6.1 Quadro giuridico

Diversi testi disciplinano l'influencer marketing :

* **Comunicazione AGCM 22 novembre 2017 + 10 luglio 2019** — quadro
  dell'autorità sulla comunicazione di marketing su influencer
* **Codice del Consumo art. 22 + 23** — omissioni ingannevoli;
  obbligo di identificazione del committente
* **CACC IAP — Capitolo XVII Influencer Marketing** — regole
  deontologiche dettagliate (CACC 2024)
* **AGCOM Linee guida 2024** — adottate per influencer con elevata
  diffusione (tipologia rilevante > 1M follower o > 500k visualizzazioni
  mensili) — assoggettati a regole tipo prestatori SMA

### 6.2 Standard di identificazione

Secondo CACC IAP Capitolo XVII + Linee guida AGCOM :

* **Menzione esplicita** — "pubblicità", "PUBB", "advertisement",
  "ad", "sponsorizzato", o equivalenti chiari
* **Posizione visibile** — all'inizio del contenuto, non nascosta
  in volume di hashtag
* **Tutti formati** — Instagram (label "Collaborazione a pagamento"),
  TikTok (label "Promo"), YouTube (in descrizione E visivo),
  Twitch (overlay permanente), podcast (annuncio verbale chiaro)
* **Menzione specifica** — per prodotti sensibili (chirurgia
  estetica, gioco, farmaci, prodotti finanziari leveragged etc.)
* **AGCOM influencer rilevanti** — registrazione presso AGCOM,
  trasparenza relazione contrattuale

Cyrenza-Template di brief per influencer integrano per default :
* Menzione "pubblicità" o "collaborazione a pagamento"
* Posizione all'inizio del contenuto
* Strumenti piattaforma (Collaborazione a pagamento, Promo)
* Validazione di conformità da responsabile marketing

---

## 7. Restrizioni settoriali

### 7.1 Farmaci — D.Lgs. 219/2006

* **Farmaci con prescrizione medica** — pubblicità verso il
  pubblico generale vietata (art. 115)
* **Farmaci da banco (OTC)** — pubblicità soggetta ad autorizzazione
  AIFA (Agenzia Italiana del Farmaco); informazioni obbligatorie
  + avvertenze
* **Dispositivi medici** — pubblicità inquadrata da Regolamento
  (UE) 2017/745 + recepimento italiano
* **Sanzioni** — amministrative pecuniarie + ritiro
  autorizzazione

### 7.2 Alcol — settoriale

* **Codici IAP settoriali** — Bevande Alcoliche; CACC capitolo
  XVI alcolici
* **Decreto legislativo 31 marzo 1998, n. 114** + decreti
  applicativi — orari di vendita ; pubblicità in determinati luoghi
* **TUSMAR (Testo Unico Servizi Media Audiovisivi e Radiofonici,
  D.Lgs. 208/2021)** — restrizioni alla pubblicità di alcolici TV/
  radio
* **Health-claim** — Regolamento (UE) 1924/2006 — "consumo
  responsabile"

### 7.3 Tabacco — Legge 165/1962 + D.Lgs. 6/2016

* **Divieto di pubblicità diretta o indiretta del tabacco** dal
  1962 (Legge 165/1962); ribadito da D.Lgs. 6/2016 (recepimento
  Direttiva 2014/40/UE)
* **Esclusioni residuali** — pubblicazioni professionali; sigari
  e sigaretti tradizionali
* **Sanzioni** — amministrative pecuniarie + sanzioni penali per
  recidiva grave

Cyrenza non supporta la creazione di contenuti pubblicitari per
tabacco.

### 7.4 Gioco — Legge 296/2006 + Decreto Dignità

* **Decreto Dignità (D.L. 87/2018, conv. L. 96/2018)** — divieto
  totale di pubblicità del gioco con vincite in denaro a partire
  dal 14 luglio 2019
* **Eccezioni** — Lotterie nazionali; informazione di settore;
  Codice di autoregolamentazione gioco
* **ADM (Agenzia Dogane e Monopoli)** — autorità supervisore
* **Sanzioni** — amministrative pecuniarie fino al 20 % del valore
  della pubblicità

### 7.5 Servizi finanziari

* **TUF (D.Lgs. 24 febbraio 1998, n. 58)** — comunicazioni
  pubblicitarie di prodotti finanziari + servizi di investimento
* **Regolamento Consob Intermediari + Comunicazioni** —
  assoggettamento ai requisiti di chiarezza, equilibrio e
  appropriatezza
* **Regolamento PRIIPs** — distribuzione KID
* **D.Lgs. 21/2014** — pratiche commerciali finanziarie sleali

Vedere IT-Finance-Compliance-Pack per dettagli.

---

## 8. Governance IA per il marketing

### 8.1 Regolamento IA (UE 2024/1689)

Applicazione al marketing :

1. **Art. 50 — obblighi di trasparenza** — chatbot IA in
   marketing al cliente devono indicare chiaramente la propria
   natura
2. **Art. 50.4 — contenuti sintetici** — immagini/audio/video
   generati o manipolati da IA (deepfake) devono essere
   identificabili (filigrana tecnica + menzione visibile);
   eccezione artistica/satirica
3. **Art. 52 — marcatura GPAI** — fornitori di modelli IA general
   purpose hanno obbligo di filigrana tecnica
4. **AgID + ACN (Agenzia per la Cybersicurezza Nazionale)** —
   coordinamento dell'attuazione italiana ; futura autorità di
   supervisione AI Act italiana in via di designazione

### 8.2 IA programmatica + creativa

* **Creazione IA immagini + video** — Cyrenza tagga il contenuto
  generato da IA tramite metadati + menzione visibile
* **Programmatic + IA targeting** — sottoposto a GDPR art. 22
  (decisioni automatizzate) + DPIA se trattamento ad alto rischio
* **Influencer sintetici (CGI/deepfake)** — obbligo di
  divulgazione rafforzato secondo art. 50

### 8.3 DPIA (Valutazione d'Impatto sulla Protezione dei Dati / art.
35 GDPR)

Per usi di marketing ad alto rischio :
* Profiling con impatto significativo
* Trattamento su larga scala di dati biometrici
* Trattamento di dati sensibili a fini pubblicitari

Cyrenza fornisce template DPIA e workflow di risk assessment.

---

## 9. Localizzazione dei dati + hosting

### 9.1 Regioni disponibili per attori marketing italiani

* **Milano** — `eu-south-1` (default per clienti italiani,
  conformità GDPR)
* **Frankfurt** — `eu-central-1` (opzione)
* **Dublin** — `eu-west-1` (opzione)
* **Milano + regione di backup** — opzione alta disponibilità

### 9.2 Trasferimenti fuori UE

Per default nessun trasferimento fuori UE. Opzioni :
* **Bascula a fornitore US-FedRAMP** per casi specifici (con
  opt-in tenant)
* **Opt-in tenant via `cross_border_inference_consent`** per
  inferenza IA presso fornitori internazionali (in particolare
  LLM US)
* Conformità Schrems-II totale (TIA effettuata; CCT + misure
  tecniche supplementari)

### 9.3 Dati di tracking marketing — particolarmente sensibili

I dati di tracking marketing comprendono tipicamente :
* Indirizzi IP (GDPR art. 4 — dati personali)
* Identificatori di dispositivo / cookie ID
* Storici di navigazione + percorsi click
* Dati di conversione collegati a user ID
* Dati CRM

Cyrenza-architettura marketing prevede :
* Hosting GDPR-conforme (Milano per default)
* Pseudonimizzazione ove possibile
* Documentazione delle basi giuridiche di raccolta
* Periodi di conservazione automatizzati (90 giorni per default
  per tracking; configurabile per tenant)

---

## 10. Certificazioni + audit

* **SOC 2 Type II** — audit annuale; relazione disponibile sotto
  NDA
* **ISO 27001:2022** — valida
* **ISO 27018:2019** — valida (protezione dati nel cloud)
* **AgID Cloud qualification** — Pacchetto Cloud per la PA;
  valutazione in corso ; obiettivo Q4 2026 per il segmento
  pubblico
* **Schema ACN** — valutazione classificazione livelli di
  sicurezza
* **Codice di condotta GDPR settoriale** — adesione possibile
  (es. EDAA Best Practice for Online Behavioral Advertising)

---

## 11. Disposizioni contrattuali

Nel Master Service Agreement (MSA) per clienti marketing italiani:

1. **DPA GDPR art. 28** —
   * Cyrenza incaricato del trattamento
   * Subincaricati (LLM) elencati + autorizzati
   * Clausole contrattuali tipo (CCT Modulo 2 + 3) per
     trasferimenti verso paesi terzi
   * Diritto di audit del titolare (cliente) almeno 1x/anno
2. **RPO** — integrazione standard per ogni telemarketing
3. **Indennizzo Codice del Consumo / D.Lgs. 145** — cliente
   responsabile della sostanza dell'output; Cyrenza responsabile
   dei difetti di piattaforma
4. **Distribuzione obblighi IA Act** — Cyrenza integratore GPAI;
   cliente deployer; obblighi art. 25/27/50 ripartiti
5. **Limitazione di responsabilità** — limitata agli onorari di
   12 mesi; illimitata per violazioni GDPR + violazione di
   confidenzialità
6. **Diritti di risoluzione** + **portabilità dei dati** +
   **reversibilità** secondo GDPR + esigenze professionali
7. **Assicurazioni** — RC professionale + cyber + violazione dati
   con massimali di mercato

---

## 12. Lista di verifica per avvocato consulente esterno

| # | Punto di verifica | Stato |
|---|---|---|
| 1 | Esattezza dei riferimenti Codice del Consumo + giurisprudenza recente | Da verificare |
| 2 | Coerenza con D.Lgs. 145/2007 — pubblicità ingannevole + comparativa | Da verificare |
| 3 | Coerenza con CACC IAP + codici settoriali | Da verificare |
| 4 | Conformità Provvedimento Garante 13 maggio 2021 (cookie) — rifiuto altrettanto facile | Da verificare |
| 5 | Conformità Provvedimento Garante 9 marzo 2023 — personalizzazione IA | Da verificare |
| 6 | Conformità D.Lgs. 70/2003 + Codice Privacy art. 130 — opt-in elettronico | Da verificare |
| 7 | Conformità Registro Pubbliche Opposizioni (RPO) — cellulari + postale | Da verificare |
| 8 | Conformità AGCOM Linee guida 2024 — influencer rilevanti | Da verificare |
| 9 | Conformità CACC IAP Capitolo XVII Influencer Marketing | Da verificare |
| 10 | Conformità D.Lgs. 219/2006 farmaci + AIFA | Da verificare |
| 11 | Conformità Decreto Dignità — divieto pubblicità gioco | Da verificare |
| 12 | Conformità Legge 165/1962 + D.Lgs. 6/2016 — divieto tabacco | Da verificare |
| 13 | Conformità IA Act art. 50 + 52 — deepfake + GPAI; coordinamento AgID/ACN | Da verificare |
| 14 | Validazione delle disposizioni MSA (limitazione responsabilità, assicurazioni) | Da verificare |
| 15 | Procedure di reversibilità (cancellazione 90 giorni tracking) + protezione trasferimenti UE | Da verificare |

---

## 13. Allegati

### Allegato A — Glossario

* **AGCM** — Autorità Garante della Concorrenza e del Mercato
* **AGCOM** — Autorità per le Garanzie nelle Comunicazioni
* **AGID** — Agenzia per l'Italia Digitale
* **ACN** — Agenzia per la Cybersicurezza Nazionale
* **AIFA** — Agenzia Italiana del Farmaco
* **ADM** — Agenzia Dogane e Monopoli
* **CONSOB** — Commissione Nazionale per le Società e la Borsa
* **IAP** — Istituto dell'Autodisciplina Pubblicitaria
* **CACC** — Codice di Autodisciplina della Comunicazione
  Commerciale
* **Garante** — Garante per la protezione dei dati personali
* **DPO** — Data Protection Officer / Responsabile Protezione Dati
* **DPIA** — Valutazione d'Impatto sulla Protezione dei Dati
* **GDPR** — General Data Protection Regulation / Regolamento (UE)
  2016/679
* **TUF** — Testo Unico della Finanza (D.Lgs. 58/1998)
* **TUSMAR** — Testo Unico Servizi Media Audiovisivi e Radiofonici
  (D.Lgs. 208/2021)
* **RPO** — Registro Pubbliche Opposizioni
* **DPA** — Data Processing Agreement / Contratto di trattamento
* **CCT** — Clausole Contrattuali Tipo
* **TIA** — Transfer Impact Assessment

### Allegato B — Contatti

* **DPO Cyrenza** — comunicato nel DPA
* **Team sicurezza Cyrenza** — comunicato nel contratto quadro
* **Procedura di emergenza (incidente di sicurezza)** — hotline
  24/7 comunicata nel DPA

---

## English Summary

This document is the Italian Marketing compliance narrative for
Cyrenza, the AI platform serving Italian marketing agencies (brand,
performance, PR, content, influencer, SEO, lifecycle) and in-house
marketing teams.

**Frameworks addressed:**

1. **Advertising self-regulation framework** — IAP (Istituto
   dell'Autodisciplina Pubblicitaria) Codice di Autodisciplina
   della Comunicazione Commerciale (CACC, 70th edition 2024);
   Comitato di Controllo + Giurì for binding decisions; pre-
   advisory opinions (~10k per year)
2. **Consumer protection law** — Codice del Consumo (D.Lgs.
   206/2005) artt. 18-27 quater unfair practices; art. 21
   misleading; art. 22 omissions; art. 24 aggressive; AGCM
   enforcement (sanctions €5k-€5M); D.Lgs. 145/2007 misleading +
   comparative B2B advertising
3. **Privacy + cookie compliance** — Codice Privacy + GDPR;
   Garante Provvedimento 13 maggio 2021 cookie (reject-as-easy
   mandatory); Garante Provvedimento 9 marzo 2023 ChatGPT
   (extension to AI personalization in marketing); active enforcement
   (TIM €27.8M, Vodafone €12.3M, OpenAI €15M, etc.)
4. **Direct marketing** — D.Lgs. 70/2003 + Codice Privacy art. 130
   opt-in for B2C/B2B email/SMS; soft opt-in client carve-out;
   Registro Pubbliche Opposizioni (RPO) for telephone + mobile +
   postal — mandatory monthly consultation under DPR 178/2010 +
   DPR 26/10/2020
5. **Influencer + endorsement disclosure** — IAP CACC Chapter
   XVII; AGCM Communications 2017 + 2019; AGCOM Linee guida
   2024 (relevant influencers >1M followers or >500k monthly
   views treated as audiovisual service providers); "pubblicità",
   "PUBB", "ad", "sponsorizzato" mandatory at start
6. **Sectoral restrictions** — D.Lgs. 219/2006 prescription
   medicines (advertising ban) + AIFA for OTC; Legge 165/1962 +
   D.Lgs. 6/2016 tobacco (full advertising ban); Decreto Dignità
   2018 total gambling-advertising ban (since July 2019); TUSMAR
   for alcohol on broadcast
7. **AI governance** — EU AI Act Art. 50 transparency for
   deepfakes/synthetic media; Art. 52 GPAI watermarking; AgID +
   ACN coordination; Italian AI Act supervisory authority being
   designated; Art. 22 GDPR for automated decisions in
   profiling/programmatic
8. **Greenwashing** — transposition of EU 2024/825 expected by
   end-2026; AGCM has already sanctioned greenwashing (Eni Diesel+
   €5M 2020; San Benedetto €50k 2023; recent cases)
9. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO
   27018:2019; AgID Cloud Qualification target Q4 2026 (critical
   for public-sector contracts)

**Italy-specific notes:**

* IAP Giurì decisions are de facto binding for major advertisers
  due to widespread membership; Comitato di Controllo offers
  ~10k pre-advisory opinions per year shaping the market standard
* Garante is among the most active EU DPAs on marketing topics
  (telemarketing fines totaling €100M+ over 2018-2024)
* Decreto Dignità imposes one of the world's strictest gambling-
  advertising bans (total ban since 2019, very limited carve-outs)
* Legge 165/1962 imposes one of the oldest tobacco-advertising
  bans in the EU (in force since 1962, broadened by D.Lgs. 6/2016)
* RPO is uniquely Italian: combined telephone-mobile-postal opt-out
  registry; mandatory monthly consultation by all telemarketers
* Garante Provvedimento 9 marzo 2023 on ChatGPT extends to
  AI-personalized marketing — Italy is among first EU MS to assert
  privacy-regulator jurisdiction over generative AI personalization
* Milan (`eu-south-1`) is default region for Italian marketing
  tenants; cross-border to US blocked by default

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* GDPR Art. 28 DPA standard; Schrems-II SCCs Module 2/3 for
  any cross-border
* Default hosting in `eu-south-1` (Milan); EU-only by default
* Foundation model providers contractually prohibited from using
  tenant data for training
* Marketing-specific reviewers (`system-reviewer-marketing-brand`
  + `system-reviewer-marketing-performance`) apply the IT
  supplements (M-T1..M-T5 + P-T1..P-T5) on every artifact

**Contractual representations:**

* GDPR Art. 28 DPA standard with sub-processor list + audit rights
* Hosting commitment in chosen region; no transfer outside EU
  without explicit opt-in
* No reuse of tenant data for training (foundation models OR Cyrenza)
* Codice del Consumo / D.Lgs. 145 indemnification — client retains
  responsibility for ad output substance; Cyrenza liable for
  platform faults
* AI Act provider/deployer split — Cyrenza is GPAI integrator;
  client is deployer for high-risk profiling cases
* Annual right-to-audit; ad-hoc on incident
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for GDPR
  violations + breach of confidentiality

**Status:** DRAFT — outside Italian advertising-law and data-
protection counsel review pending. Verification checklist (15
items) provided in section 12.

**Date:** May 2026
