> **QUARANTINED — NOT CUSTOMER-READY OR ASSURANCE EVIDENCE.**

# Cyrenza — Conformità per gli operatori italiani del settore immobiliare commerciale (investitori, gestori, agenti, amministratori)

**Stato:** BOZZA (da rivedere prima della distribuzione ai clienti
da parte di un avvocato italiano specializzato in diritto
immobiliare + diritto tributario + protezione dei dati)
**Data:** Maggio 2026
**Ambito di applicazione:** Conformità della piattaforma Cyrenza
per gli operatori italiani del settore immobiliare commerciale
(commercial real estate / immobiliare terziario) — investitori
istituzionali (SIIQ, fondi immobiliari chiusi, SICAF, SIINQ);
società di gestione del risparmio (SGR sottoposte alla Banca
d'Italia + Consob); agenti immobiliari (iscritti al ruolo ex
L. 39/1989 + RUI + REA); amministratori condominiali e di patrimoni;
sviluppatori; patrimonialisti
**Pubblico di riferimento:** CISO / Responsabile della Protezione
dei Dati (RPD) / Consiglio di Amministrazione / Direttore
Compliance / Responsabile Antiriciclaggio del cliente; giurista
interno che valuta soluzioni di IA; revisore esterno; ispettore
Banca d'Italia / Consob (per veicoli regolamentati)

---

## 1. Sintesi

Il presente documento descrive la posizione di conformità di
Cyrenza rispetto agli obblighi regolamentari, tributari e
professionali applicabili agli operatori italiani del settore
immobiliare commerciale nell'utilizzo di una piattaforma di
intelligenza artificiale per la produzione di memorandum di
investimento, modelli di underwriting, analisi di contratti di
locazione commerciale, relazioni di due diligence e altri prodotti
professionali.

Cyrenza fornisce una piattaforma SaaS di IA generativa con
specializzazione settoriale — il dominio dell'immobiliare
commerciale è coperto da dieci agenti specialistici (CRE
Acquisition, CRE Underwriting, CRE Asset Management, Investment
Memorandum, Lease Abstraction, Tenant Credit Analysis, Property
Valuation, Market Analysis, Capital Markets Advisory, Portfolio
Strategy), sotto la supervisione dell'agente revisore specialistico
`cre-professional-output-review`.

**Quadri normativi e professionali di riferimento:**

1. **Codice civile (c.c.)** — diritti reali (artt. 810 ss.);
   compravendita immobiliare (artt. 1470 ss.); forma scritta ad
   substantiam per atti immobiliari (art. 1350 c.c.); trascrizione
   (artt. 2643 ss.); ipoteca (artt. 2808 ss.); locazioni (artt.
   1571 ss.)
2. **DPR 26 ottobre 1972, n. 633 (TU IVA)** + **DPR 26 aprile 1986,
   n. 131 (TU Imposta di Registro)** — fiscalità degli atti
3. **Legge 27 luglio 1978, n. 392 (Legge equo canone)** — locazioni
   urbane non abitative
4. **DPR 6 giugno 2001, n. 380 (Testo Unico Edilizia — TUE)** —
   urbanistica + edilizia
5. **D.Lgs. 3 aprile 2006, n. 152 (Codice dell'Ambiente)** —
   bonifica + responsabilità ambientale
6. **D.Lgs. 22 gennaio 2004, n. 42 (Codice dei Beni Culturali e
   del Paesaggio)** — vincoli storici + paesaggistici
7. **L. 27 dicembre 2006, n. 296 (Legge Finanziaria 2007)** —
   regime SIIQ (REIT italiano)
8. **D.Lgs. 24 febbraio 1998, n. 58 (TU Finanza — TUF)** + Banca
   d'Italia + Consob — regolamentazione SGR + fondi immobiliari
9. **D.Lgs. 21 novembre 2007, n. 231 (TU Antiriciclaggio — TUA)** —
   PSC-FT (prevenzione del riciclaggio)
10. **L. 3 febbraio 1989, n. 39 + DM 26 ottobre 2011** — disciplina
    degli agenti immobiliari
11. **DL 21 marzo 2022, n. 21** + **D.Lgs. 21/2012 (Golden Power)**
    — controllo degli investimenti esteri
12. **Reg. (UE) 2016/679 (GDPR)** + Codice della Privacy — protezione
    dei dati (vedi IT Legal Compliance Pack)
13. **Reg. (UE) 2024/1689 (Regolamento IA)** — vedi IT Legal
    Compliance Pack

---

## 2. Quadro giuridico della proprietà e del trasferimento immobiliare

### 2.1 Forma scritta ad substantiam — art. 1350 c.c.

L'**art. 1350 c.c.** prescrive la forma scritta a pena di nullità per:

* I contratti che trasferiscono la proprietà di beni immobili
  (art. 1350, n. 1 c.c.)
* I contratti che costituiscono, modificano o trasferiscono diritti
  reali su beni immobili (art. 1350, n. 4 c.c.)
* I contratti di locazione di beni immobili di durata superiore a
  nove anni (art. 1350, n. 8 c.c.)
* Gli altri atti elencati nei nn. 2-13 dell'art. 1350

Per la validità di tali atti è richiesta la forma scritta; per la
trascrizione e l'efficacia verso i terzi (art. 2643 c.c.) è
richiesta inoltre la forma di **atto pubblico** (atto notarile)
o **scrittura privata autenticata** ai sensi dell'art. 2657 c.c.

### 2.2 Atto pubblico (atto notarile) e ruolo del notaio

Il **notaio** italiano è pubblico ufficiale e svolge:
* Funzione di accertamento dell'identità e della capacità delle parti
* Funzione di consulenza e di redazione dell'atto
* Funzione di adeguamento (art. 28 L. 89/1913 — divieto di ricevere
  atti contrari a norme imperative)
* Funzione di autentica per la trascrizione

L'atto pubblico è formato dal notaio in presenza delle parti e di
due testimoni (per gli atti per i quali sia richiesto); produce
prova fino a querela di falso (art. 2700 c.c.).

### 2.3 Trascrizione — Conservatoria dei Registri Immobiliari

* La **Conservatoria dei Registri Immobiliari** (oggi **Agenzia
  delle Entrate — Ufficio Provinciale Territorio**) è il pubblico
  registro immobiliare italiano organizzato per provincia
* La **trascrizione** (artt. 2643 ss. c.c.) rende l'atto opponibile
  ai terzi: chi trascrive prima prevale (art. 2644 c.c.)
* Il **principio di continuità delle trascrizioni** (art. 2650 c.c.)
  richiede una catena ininterrotta di titoli risalenti almeno a
  vent'anni
* **Diversamente da Germania e Spagna, l'Italia NON ha un principio
  di pubblica fede** del registro immobiliare — l'acquirente deve
  verificare la catena dei titoli (visure ventennali); la title
  insurance, pur non essendo standard, sta gradualmente diffondendosi
  in operazioni di valore elevato

### 2.4 Catasto

* **Catasto Edilizio Urbano** (immobili) + **Catasto Terreni** —
  inventario amministrativo + tributario; non costituisce titolo
  di proprietà (a differenza del Catasto Tavolare nelle ex
  province austro-ungariche — Trento, Bolzano, Trieste, Gorizia,
  parti di Belluno, Udine — dove l'iscrizione tavolare è
  costitutiva)
* Coordinato con la Conservatoria attraverso ricerca per
  coordinate catastali

### 2.5 Cyrenza — preparazione documentale

Gli agenti Cyrenza producono:
* Bozze di preliminari di compravendita
* Bozze di patti di opzione e di promessa unilaterale
* LOI / term sheet
* Memorandum di struttura di acquisizione

**IMPORTANTE:** Cyrenza è uno strumento di **preparazione
documentale**. La redazione definitiva dell'atto pubblico, la sua
firma e la sua trascrizione restano competenza esclusiva del
notaio incaricato. Il revisore specialistico
`cre-professional-output-review` segnala come **issue bloccante**
qualsiasi memorandum che ometta il requisito dell'atto pubblico.

---

## 3. Fiscalità di trasferimento — Imposta di Registro + IVA + ipotecaria + catastale

### 3.1 Asset deal — alternative IDR vs IVA

Le acquisizioni immobiliari sono soggette ad **alternativa
imposta di registro / IVA**:

**Regime imposta di registro (atti tra privati o tra
non-operatori IVA o tra operatori IVA in cessione di immobili
strumentali esenti):**

| Tipologia immobile | Imposta di Registro | Ipotecaria | Catastale |
|---|---|---|---|
| Prima casa (residenziale) | 2 % | € 50 fissa | € 50 fissa |
| Seconda casa + commerciale | 9 % | € 50 fissa | € 50 fissa |
| Terreno agricolo non IAP | 15 % | € 200 fissa | € 200 fissa |

**Regime IVA (cessioni di nuova costruzione dall'impresa
costruttrice o ristrutturatrice entro 5 anni; cessioni di immobili
strumentali con opzione IVA):**

| Tipologia | IVA | Imposta di Registro | Ipotecaria | Catastale |
|---|---|---|---|---|
| Residenziale (no Tupini) | 10 % | € 200 fissa | 3 % | 1 % |
| Commerciale strumentale | 22 % | € 200 fissa | 3 % | 1 % |
| Lusso (cat. A1, A8, A9) | 22 % | € 200 fissa | 3 % | 1 % |

Per le compravendite tra operatori IVA, gli operatori possono
optare per la **reverse charge** (art. 17 DPR 633/72) — l'IVA è
assolta dall'acquirente.

### 3.2 Share deal — art. 20 DPR 131/1986

L'**art. 20 DPR 131/1986 (Legge dell'Imposta di Registro)** in
passato consentiva all'Amministrazione finanziaria di **riqualificare**
una serie di atti collegati per cogliere la "vera" sostanza
economica (cessione di immobile dietro cessione di società).

* **Riforma 2018 (DL 87/2018)** + **Sentenza Corte Cost. 158/2020**
  hanno ristretto l'ambito dell'art. 20: la riqualificazione è
  ora limitata al singolo atto, senza considerare atti collegati
* **Cass. SS.UU. 9879/2023** ha consolidato l'indirizzo restrittivo

Effetto: la cessione di partecipazioni in società immobiliari è
generalmente tassata con **imposta di registro fissa di € 200** (o
1 % se quote di Srl), molto più favorevole dell'asset deal.

**Anti-elusione residuale** — art. 10-bis L. 212/2000 (abuso del
diritto) può comunque essere applicato in casi di operazioni
artificiose prive di sostanza economica.

### 3.3 IMU (Imposta Municipale sugli Immobili)

* **IMU** (introdotta dal DL 201/2011) — imposta municipale annuale
* Base imponibile: **rendita catastale rivalutata + moltiplicatori**
  (160 per residenziale; 80 per uffici A/10; 55 per immobili
  produttivi D, etc.)
* Aliquota standard 0,86 % con possibilità per i Comuni di variare
  da 0,46 % a 1,06 %
* **Esenzione prima casa non di lusso**

### 3.4 Regime SIIQ

**L. 296/2006 (Legge Finanziaria 2007), modificata** — regime
italiano del REIT:

* **Forma SpA** + **quotazione su mercato regolamentato** italiano
  (Borsa Italiana — Euronext Milan)
* **80 % degli attivi** in immobili (3 anni minimo di detenzione)
* **80 % dei ricavi** da locazione
* **70 % dei profitti da locazione + 50 % delle plusvalenze**
  distribuiti
* **Massimo 60 % del capitale** detenuto da singolo azionista
* **Trasparenza fiscale** al livello SIIQ (no IRES); ritenuta 26 %
  sui dividendi (con riduzioni per beneficiari UE/SEE)
* **SIINQ (Società di Investimento Immobiliare Non Quotate)** —
  regime gemello per veicoli non quotati (D.Lgs. 218/2017)
* **Principali SIIQ** — COIMA RES, IGD (Immobiliare Grande
  Distribuzione), Coima Sgr (gestisce alcuni veicoli)

### 3.5 Fondi immobiliari (D.Lgs. 58/1998 — TUF)

* **Fondi comuni d'investimento immobiliare chiusi** — gestiti da
  SGR; vigilati dalla Banca d'Italia + Consob
* **SICAF immobiliari** — alternativa societaria
* **OICR (Organismi di Investimento Collettivo del Risparmio)** —
  inquadramento generale
* Regime fiscale dei fondi: trasparenza fiscale del fondo;
  ritenuta 26 % sui proventi distribuiti

---

## 4. Locazioni commerciali — Legge 392/1978

### 4.1 Quadro generale (locazioni urbane non abitative)

La **L. 27 luglio 1978, n. 392 (Legge equo canone)** disciplina le
locazioni urbane non abitative (artt. 27 ss.) — regime fortemente
protettivo del conduttore commerciale, applicabile a:
* Attività industriali, commerciali, artigianali
* Attività turistico-ricettive
* Attività professionali (con regime parzialmente diverso)

### 4.2 Durata legale (6+6 + altri schemi)

* **Locazioni commerciali ordinarie** (art. 27 L. 392/1978):
  durata minima **6 anni**, rinnovabile automaticamente per
  ulteriori 6 anni (regime 6+6)
* **Hotel, alberghi, attività di interesse turistico**: durata
  minima **9 anni**, rinnovabile per ulteriori 9 (regime 9+9)
* **Locazioni di tipo professionale**: durata minima 6 anni,
  rinnovabili per ulteriori 6

### 4.3 Recesso del conduttore + del locatore

* **Recesso del conduttore (art. 27, ultimo comma L. 392/1978)** —
  per gravi motivi, in qualsiasi momento, con preavviso di 6 mesi
* **Disdetta del locatore alla prima scadenza** — solo per motivi
  tipici elencati dall'art. 29: necessità di uso proprio /
  dei familiari / dell'azienda; ristrutturazione integrale;
  demolizione

### 4.4 Indennità di avviamento commerciale (art. 34 L. 392/1978)

L'**indennità di avviamento** è dovuta dal locatore in caso di
mancato rinnovo non imputabile al conduttore:
* **18 mensilità** dell'ultimo canone per attività commerciali
* **24 mensilità** dell'ultimo canone per attività alberghiere
* Indennità raddoppiata (36 mensilità) in caso di nuova attività
  esercitata nei locali entro 1 anno dalla cessazione

L'indennità di avviamento è **uno dei principali parametri di
valutazione** di un asset commerciale locato in Italia.

### 4.5 Diritto di prelazione (art. 38-40 L. 392/1978)

* **Diritto di prelazione** del conduttore in caso di vendita
  dell'immobile
* **Diritto di riscatto** se la prelazione non è offerta
  correttamente — il conduttore può riscattare l'immobile dal
  terzo acquirente
* Termini procedurali stringenti

### 4.6 Indicizzazione — art. 32 L. 392/1978

* **Indicizzazione ISTAT** standard — tipicamente **75 % della
  variazione FOI** (Famiglie di Operai e Impiegati)
* Aggiornamento annuale
* Variazioni contrattuali consentite ma soggette a controllo di
  congruità

### 4.7 Riforma 2021 — liberalizzazione B2B di alto valore

L'**art. 1, comma 5, L. 234/2021 (Legge di Bilancio 2022)** ha
introdotto una liberalizzazione per i **contratti di locazione
B2B di alto valore**:
* Canone annuo > **€ 250.000**
* Superficie > **600 mq**
* Tra operatori economici

Questi contratti possono **derogare alla durata legale, al rinnovo
automatico e al diritto di prelazione** — regime contrattuale puro.

### 4.8 Cyrenza — esigenze del revisore

Ogni memorandum di lease abstraction o underwriting su immobile
commerciale italiano deve esplicitare:
* La qualifica del contratto: locazione 6+6, 9+9 alberghiero,
  professionale, B2B liberalizzato (L. 234/2021)
* Il rischio di indennità di avviamento (art. 34)
* Il diritto di prelazione + di riscatto (artt. 38-40)
* L'indicizzazione applicata (75 % FOI standard vs. negoziale)

Il silenzio su tali punti costituisce un'**issue bloccante**
(modifica fondamentalmente la valutazione dell'asset).

---

## 5. Quadro fiscale ricorrente

### 5.1 IMU + TASI + TARI

* **IMU** (vedi § 3.3)
* **TASI** (Tributo per i Servizi Indivisibili) — abolito dal 2020
  e fuso con l'IMU
* **TARI** (Tassa Rifiuti) — comunale; gravante sull'occupante

### 5.2 IRES e IRAP

* **IRES (Imposta sul Reddito delle Società)** — 24 % standard
* **IRAP (Imposta Regionale sulle Attività Produttive)** — 3,9 %
  base + variazioni regionali
* **Regime SIIQ** — esenzione IRES e IRAP sui ricavi locativi e
  plusvalenze derivanti dall'attività immobiliare gestionale

### 5.3 IVA ricorrente

* **Locazione di immobili strumentali commerciali** — esenzione
  IVA con possibilità di **opzione per IVA** (art. 10, n. 8 DPR
  633/72) tra operatori IVA, applicando IVA 22 %
* **Locazione abitativa** — esente IVA
* **Reverse charge** per cessioni di immobili strumentali tra
  operatori IVA (art. 17 DPR 633/72)

---

## 6. Urbanistica e ambiente

### 6.1 Quadro normativo edilizio

* **DPR 6 giugno 2001, n. 380 (Testo Unico Edilizia — TUE)** —
  cornice nazionale
* **Regioni e Comuni** — competenza urbanistica concorrente +
  regolamenti edilizi
* **PRG (Piano Regolatore Generale)** — strumento generale comunale
* **PUC / PGT (Piano di Governo del Territorio)** — varianti
  regionali (Lombardia: PGT)
* **Piano Strutturale + Piano Operativo** — recente evoluzione in
  alcune Regioni (Toscana, etc.)

### 6.2 Permessi e categorie di intervento

* **Manutenzione ordinaria** — libera
* **Manutenzione straordinaria** — CILA (Comunicazione Inizio
  Lavori Asseverata)
* **Restauro e risanamento conservativo** — CILA / SCIA
* **Ristrutturazione edilizia** — SCIA (Segnalazione Certificata
  di Inizio Attività) o permesso di costruire (per ristrutturazione
  pesante)
* **Nuova costruzione** — Permesso di costruire
* **Conferenza dei Servizi** — per opere complesse

### 6.3 Vincoli paesaggistici e storici (D.Lgs. 42/2004)

* **Codice dei Beni Culturali e del Paesaggio (D.Lgs. 22 gennaio
  2004, n. 42)** — disciplina i beni culturali, archeologici,
  paesaggistici
* **Vincolo paesaggistico** — limitazioni edificatorie in zone
  tutelate; autorizzazione paesaggistica obbligatoria
* **Vincolo storico-artistico** — su singoli edifici di interesse
  culturale (notifica + autorizzazione)
* **Significativo per i centri storici italiani** — molti immobili
  prime in Roma, Firenze, Venezia, Napoli sono vincolati

### 6.4 Sanatorie storiche (condono edilizio)

Tre principali condoni edilizi:
* **L. 47/1985** — primo condono
* **L. 724/1994** — secondo condono
* **L. 326/2003** — terzo condono

La verifica della **conformità urbanistica** dell'immobile (assenza
di abusi non sanati) è centrale nella due diligence; abusi residui
possono compromettere validità di compravendita ex art. 46 DPR
380/2001 (pena nullità).

### 6.5 Bonifica ambientale — D.Lgs. 152/2006 (Codice dell'Ambiente)

* **Titolo V Codice Ambiente** — disciplina della bonifica dei siti
  contaminati
* **Soggetto obbligato** — chi ha causato l'inquinamento; in
  subordine, proprietario incolpevole
* **Procedura** — comunicazione → caratterizzazione → analisi di
  rischio → progetto operativo → certificazione di avvenuta bonifica
* **Sites Contaminati di Interesse Nazionale (SIN)** — siti più
  rilevanti gestiti dal MASE

### 6.6 Efficienza energetica

* **APE (Attestato di Prestazione Energetica)** — obbligatorio in
  vendita + locazione (DM 26 giugno 2015)
* **Direttiva (UE) 2018/844 EPBD recast** + Direttiva (UE) 2024/1275
  EPBD IV — obiettivi di decarbonizzazione del parco immobiliare
* **Decreto Energia + PNRR** — incentivi alla riqualificazione
  energetica

---

## 7. Golden Power — Controllo degli investimenti esteri

### 7.1 Quadro normativo

* **D.Lgs. 21/2012** — quadro originario per difesa + sicurezza
* **DL 21/2022 (convertito con modifiche dalla L. 51/2022)** —
  ampliamento sostanziale per estendere il regime agli investimenti
  in settori strategici (energia, telecomunicazioni, salute,
  finanza, alimentare, infrastrutture critiche, cyber, IA, robotica,
  semiconduttori, biotecnologie, spaziale)

### 7.2 Soglie e procedimento

* **Notifica obbligatoria** alla Presidenza del Consiglio dei
  Ministri (Segretariato Generale) entro 10 giorni dall'atto
* **Termine procedimentale** — 45 giorni per esercizio dei poteri
  speciali (veto, prescrizioni, opposizione)
* **Sanzioni** — fino al 200 % del valore della transazione per
  violazioni

### 7.3 Touchpoints CRE-specifici

L'investimento immobiliare puro non è in linea di principio
soggetto al Golden Power. Tuttavia:
* Acquisizione di SGR italiana o gestore di SIIQ
* Acquisizione di immobili che ospitano infrastrutture critiche
  (data center, telecomunicazioni, energia, sanità, alimentare)
* Siti in zone militari o di interesse strategico

**Cyrenza** — flag Golden Power in ogni investment memo con
acquirente extra-UE; raccomandazione di pre-notifica in caso di
dubbio.

---

## 8. Antiriciclaggio (PSC-FT) — D.Lgs. 231/2007

### 8.1 Soggetti obbligati

Nel settore immobiliare sono soggetti obbligati:

* **Notai** (regime professionale proprio)
* **Agenti immobiliari** iscritti al ruolo di cui alla L. 39/1989 —
  art. 3, co. 4, lett. a) D.Lgs. 231/2007
* **Mediatori creditizi**
* **Società di gestione del risparmio (SGR)** + **SICAF immobiliari**
* **Operatori non finanziari che svolgono attività di custodia +
  trasporto valori** in talune circostanze

### 8.2 Obblighi — D.Lgs. 231/2007

* **Identificazione del cliente + del titolare effettivo**
  (artt. 18-22)
* **Approccio basato sul rischio** (art. 16)
* **Adeguata verifica rafforzata** (artt. 24-25) — PEP, paesi terzi
  ad alto rischio, operazioni inusuali
* **Adeguata verifica semplificata** (art. 23) — basso rischio
* **Segnalazione di operazione sospetta (SOS) all'UIF** (Unità di
  Informazione Finanziaria; art. 35)
* **Obbligo di astensione** (art. 42) in caso di impossibilità di
  effettuare l'adeguata verifica
* **Conservazione della documentazione per 10 anni** dopo la
  cessazione del rapporto (art. 31)

### 8.3 UIF + altre autorità

* **UIF (Unità di Informazione Finanziaria per l'Italia)** — istituita
  presso la Banca d'Italia; riceve le SOS
* **Banca d'Italia** — vigilanza su SGR + intermediari finanziari
* **Consob** — vigilanza su mercati + offerte
* **MEF** — Ministero Economia e Finanze, autorità antiriciclaggio
  di vertice

### 8.4 Cyrenza — Conformità PSC-FT

* Agenti `cre-acquisition` e `cre-tenant-credit` producono dossier
  KYC strutturati
* Filtro PEP + liste di sanzioni consolidate (UE + OFAC + ONU)
* Valutazione del rischio PSC-FT della controparte
* Audit-trail di ogni adeguata verifica effettuata
* **Conservazione 10 anni** dei dossier KYC + verifiche + SOS
  configurata di default

**IMPORTANTE:** Cyrenza non si sostituisce al responsabile
antiriciclaggio interno — la qualificazione di un'operazione come
sospetta resta una decisione umana.

---

## 9. Regolamento IA (UE 2024/1689) — Specificità CRE

### 9.1 Applicazione agli operatori CRE

* **PropTech IA con fissazione automatica dei canoni** —
  potenzialmente classificata come tariffazione algoritmica con
  considerazioni GDPR
* **Strumenti di valutazione automatizzata (AVM)** — strumenti di
  stima IA; non per sé alto rischio, ma aspettative GDPR + Banca
  d'Italia (modelli di rischio) rilevanti per veicoli regolamentati
* **IA di tenant screening** — se orientata alla solvibilità del
  conduttore, potenzialmente **alto rischio ai sensi dell'Allegato
  III §5(b)** (valutazione della solvibilità)

### 9.2 Posizione Cyrenza

* **Cyrenza è integratore GPAI (art. 25)** — nessuna classificazione
  alto rischio propria
* **Il deployer** (utente della piattaforma Cyrenza) per tenant
  screening / fissazione canoni può ricadere in alto rischio,
  allora:
  * Valutazione d'impatto sui diritti fondamentali (FRIA, art. 27)
  * Sorveglianza umana (art. 14)
  * Documentazione di incidenti gravi (art. 73)

---

## 10. Residenza dei dati + Hosting

### 10.1 Regioni disponibili

* **Milano** — `eu-south-1` (raccomandato per clienti italiani)
* **Frankfurt** — `eu-central-1` (alternativa)
* **Paris** — `eu-west-3` (alternativa)
* **Milano + regione di backup** — opzione alta disponibilità

### 10.2 Trasferimento al di fuori dell'UE

Per impostazione predefinita, nessun trasferimento al di fuori
dell'UE. Opzioni (con opt-in del tenant via
`cross_border_inference_consent`):
* Provider certificato US-FedRAMP per inferenza IA
* Conformità Schrems-II (TIA + CCS + misure tecniche aggiuntive)

### 10.3 Considerazioni Banca d'Italia + Consob

Le SGR autorizzate dalla Banca d'Italia + Consob sono soggette
agli orientamenti EBA + ESMA + Banca d'Italia in materia di
esternalizzazione informatica:
* Valutazione dei rischi
* Notifica alla Banca d'Italia in caso di esternalizzazione
  materiale
* Diritti di audit del gestore + autorità
* Strategia di uscita

Il DPA Cyrenza include clausole standard di conformità.

---

## 11. Certificazioni e audit

* **SOC 2 Type II** — audit annuale; relazione disponibile sotto NDA
* **ISO 27001:2022** — valido
* **ISO 27018:2019** — valido
* **AgID Cloud Marketplace** — qualifiche italiane sotto valutazione
  per clienti del settore pubblico
* **DORA** (Reg. (UE) 2022/2554) — clausole contrattuali per veicoli
  regolamentati; in vigore da gennaio 2025

---

## 12. Stipulazioni contrattuali

Nel Master Service Agreement (MSA) per operatori CRE italiani:

1. **Accordo di nomina del Responsabile del trattamento (DPA)**
   conforme all'art. 28 GDPR + Codice Privacy
2. **Cooperazione PSC-FT** — per i dossier KYC prodotti da Cyrenza:
   disponibilità + diritto di audit del cliente + conservazione
   10 anni
3. **Clausole di esternalizzazione conformi a Banca d'Italia +
   ESMA + EBA** — per veicoli regolamentati
4. **Localizzazione dei dati** — Milano per impostazione predefinita;
   impegno contrattuale
5. **Stipulazioni DORA** — per veicoli regolamentati
6. **Diritto di audit** — annuale del cliente + ad hoc in caso di
   motivo giustificato
7. **Diritti di risoluzione** + **portabilità dei dati** +
   **reversibilità**
8. **Assicurazione** — RC professionale + Cyber + Data breach

---

## 13. Lista di verifica per avvocato esterno

| # | Punto di verifica | Stato |
|---|---|---|
| 1 | Esattezza dei riferimenti al codice civile su forma scritta + atto pubblico (art. 1350 + artt. 2643 ss.) | Da verificare |
| 2 | Attualità delle aliquote IDR (9 % standard, 2 % prima casa) e IVA (22 % commerciale) | Da verificare |
| 3 | Coerenza con la giurisprudenza Cass. SS.UU. 9879/2023 sull'art. 20 DPR 131/1986 | Da verificare |
| 4 | Esattezza della disciplina IMU + moltiplicatori catastali | Da verificare |
| 5 | Coerenza con il regime 6+6 / 9+9 / B2B liberalizzato della L. 392/1978 | Da verificare |
| 6 | Esattezza dell'indennità di avviamento (art. 34 L. 392/1978) — 18/24/36 mensilità | Da verificare |
| 7 | Verifica del diritto di prelazione + riscatto (artt. 38-40 L. 392/1978) | Da verificare |
| 8 | Esattezza dell'indicizzazione ISTAT FOI 75 % (art. 32 L. 392/1978) | Da verificare |
| 9 | Coerenza con la riforma L. 234/2021 (B2B > €250k canone, > 600 mq) | Da verificare |
| 10 | Verifica della disciplina dei vincoli paesaggistici / storici (D.Lgs. 42/2004) | Da verificare |
| 11 | Conformità del regime SIIQ (L. 296/2006 + modifiche) — distribuzioni, soglie | Da verificare |
| 12 | Esattezza del regime Golden Power (D.Lgs. 21/2012 + DL 21/2022) | Da verificare |
| 13 | Conformità PSC-FT (D.Lgs. 231/2007) — agenti immobiliari + SGR + soglie | Da verificare |
| 14 | Conservazione 10 anni (art. 31 D.Lgs. 231/2007) correttamente configurata | Da verificare |
| 15 | Stipulazioni DORA per veicoli regolamentati (da gennaio 2025) | Da verificare |

---

## 14. Allegati

### Allegato A — Glossario

* **AgID** — Agenzia per l'Italia Digitale
* **APE** — Attestato di Prestazione Energetica
* **AVM** — Automated Valuation Model
* **c.c.** — Codice civile
* **CCS** — Clausole Contrattuali Standard
* **CILA** — Comunicazione Inizio Lavori Asseverata
* **Consob** — Commissione Nazionale per le Società e la Borsa
* **DPA** — Data Processing Agreement
* **DORA** — Digital Operational Resilience Act
* **DPR** — Decreto del Presidente della Repubblica
* **EPBD** — Energy Performance of Buildings Directive
* **FOI** — Famiglie di Operai e Impiegati (indice ISTAT)
* **FRIA** — Fundamental Rights Impact Assessment
* **GPAI** — General-Purpose AI
* **IDR** — Imposta di Registro
* **IMU** — Imposta Municipale sugli Immobili
* **IRAP** — Imposta Regionale sulle Attività Produttive
* **IRES** — Imposta sul Reddito delle Società
* **ISTAT** — Istituto Nazionale di Statistica
* **IVA** — Imposta sul Valore Aggiunto
* **L.** — Legge
* **MASE** — Ministero dell'Ambiente e della Sicurezza Energetica
* **MEF** — Ministero dell'Economia e delle Finanze
* **MSA** — Master Service Agreement
* **OICR** — Organismi di Investimento Collettivo del Risparmio
* **PEP** — Persona Politicamente Esposta
* **PGT** — Piano di Governo del Territorio
* **PRG** — Piano Regolatore Generale
* **PROV** — marker di provenienza Cyrenza
* **PSC-FT** — Prevenzione del riciclaggio e del finanziamento del
  terrorismo
* **RETT** — Real Estate Transfer Tax (IDR)
* **REA** — Repertorio Economico Amministrativo
* **RPD** — Responsabile della Protezione dei Dati
* **RUI** — Registro Unico degli Intermediari
* **SCIA** — Segnalazione Certificata di Inizio Attività
* **SGR** — Società di Gestione del Risparmio
* **SICAF** — Società di Investimento a Capitale Fisso
* **SIIQ** — Società di Investimento Immobiliare Quotate
* **SIINQ** — Società di Investimento Immobiliare Non Quotate
* **SIN** — Sito Contaminato di Interesse Nazionale
* **SOS** — Segnalazione di Operazione Sospetta
* **TARI** — Tassa Rifiuti
* **TIA** — Transfer Impact Assessment
* **TUA** — Testo Unico Antiriciclaggio (D.Lgs. 231/2007)
* **TUE** — Testo Unico Edilizia (DPR 380/2001)
* **TUF** — Testo Unico della Finanza (D.Lgs. 58/1998)
* **UIF** — Unità di Informazione Finanziaria

### Allegato B — Contatti

* **RPD Cyrenza** — comunicato nel DPA
* **Team sicurezza Cyrenza** — comunicato nel contratto quadro
* **Procedura di emergenza (incidente di sicurezza)** — hotline
  24/7 comunicata nel DPA

---

## English Summary

This document is the Italian Commercial Real Estate compliance
narrative for Cyrenza, the AI platform serving Italian CRE actors —
institutional investors (SIIQ, closed-end real-estate funds, SICAF,
SIINQ); SGR management companies (Bank of Italy + Consob regulated);
licensed real-estate brokers (registered under L. 39/1989 + RUI +
REA); building/condo administrators; developers; long-term holders.

**Frameworks addressed:**

1. **Property law** — Civil Code art. 1350 (mandatory written
   form for real-estate transfers); arts. 2643 ss. (transcription);
   atto pubblico (notarial deed) required for opposability via
   art. 2657 c.c.; **NO public-faith doctrine** (unlike Germany /
   Spain) — buyer must verify 20-year title chain
2. **Catasto vs Conservatoria** — administrative cadastre
   (now Agenzia delle Entrate Ufficio Provinciale Territorio)
   distinct from public real-estate register; tavolare cadastre
   (constitutive registration) in former Austro-Hungarian provinces
3. **Real Estate Transfer Tax** — alternative IDR / IVA regime;
   IDR 9 % standard (2 % first home, 15 % agricultural);
   IVA 10 % residential / 22 % commercial new builds; ipotecaria
   + catastale fixed €50 (IDR regime) or 3 % + 1 % (IVA regime)
4. **Share-deal anti-avoidance** — art. 20 DPR 131/1986 narrowed
   by Corte Cost. 158/2020 + Cass. SS.UU. 9879/2023; share deals
   generally taxed at €200 fixed registration; residual abuse-of-
   law doctrine under art. 10-bis L. 212/2000
5. **Commercial leases (Legge 392/1978)** — protective regime;
   minimum 6+6 (commercial), 9+9 (hospitality); art. 34
   indennità di avviamento (18 / 24 / 36 months key valuation
   driver); art. 38-40 prelazione + riscatto; art. 32 ISTAT FOI
   75 % indexation; L. 234/2021 B2B liberalisation for high-value
   contracts (canone > €250k + > 600 sqm)
6. **Recurring tax** — IMU on cadastral income with multipliers;
   IRES 24 %; IRAP 3.9 %; SIIQ regime tax-transparent
7. **SIIQ regime** — L. 296/2006 (Finanziaria 2007); SpA listed
   on Borsa Italiana; 80 % asset/income test; 70 % rental + 50 %
   gains distribution; max 60 % single-shareholder; SIINQ unlisted
   sister regime
8. **Planning + environmental** — DPR 380/2001 (Testo Unico
   Edilizia); regional + municipal competence (PRG / PGT / PUC);
   D.Lgs. 42/2004 (Codice Beni Culturali) — heritage / landscape
   constraints (significant for Italian historic centres);
   D.Lgs. 152/2006 Title V bonifica framework; SIN national
   priority sites
9. **Building amnesties (condono)** — L. 47/1985, L. 724/1994,
   L. 326/2003; verification of urbanistic compliance critical
   (art. 46 DPR 380/2001 — sale void if undeclared abuses)
10. **Foreign investment screening (Golden Power)** — D.Lgs.
    21/2012 + DL 21/2022; broad strategic-sector regime;
    notification within 10 days; 45-day veto period; CRE-specific
    touchpoints (data centres, critical infrastructure)
11. **AML / CFT (PSC-FT)** — D.Lgs. 231/2007; brokers + SGR + SICAF
    obligated; UIF (within Bank of Italy) reporting; **10-year
    retention** under art. 31
12. **AI Act compliance** — credit-scoring (Annex III §5(b))
    potentially triggered by tenant-screening AI; FRIA + human
    oversight + serious-incident documentation required for
    deployers
13. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO
    27018:2019; AgID Cloud Marketplace qualifications under
    evaluation; DORA contract clauses for regulated vehicles

**Italy-specific notes:**

* Milan (`eu-south-1`) is default region for Italian tenants;
  cross-border to US blocked by default
* Italy lacks the public-faith doctrine of Germany / Spain;
  20-year title-chain verification standard; title insurance
  emerging in high-value deals
* Indennità di avviamento + prelazione/riscatto materially
  affect commercial-asset valuation
* Heritage and landscape vincoli are pervasive in historic
  centres; due diligence essential
* CRE professional-output review service `cre-professional-output-review`
  enforces IT-specific blocking / major issues at synthesis time

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Milan hosting default; EU-only by default
* **10-year retention** for AML / KYC artefacts (art. 31 D.Lgs.
  231/2007)
* Foundation model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to
  source

**Contractual representations:**

* DPA aligned with Art. 28 GDPR + Codice Privacy
* Bank of Italy / Consob / ESMA / EBA-aligned outsourcing clauses
  for regulated tenants
* DORA-compliant clauses for regulated tenants from January 2025
* Hosting commitment in Milan; no transfer outside EU without
  explicit opt-in
* No reuse of tenant data for training (foundation models OR Cyrenza)
* Annual client right-to-audit + ad-hoc audit rights
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for AML breach
  + personal data breaches

**Status:** DRAFT — outside Italian real-estate / tax / data-
protection counsel review pending. Verification checklist (15 items)
provided in section 13.

**Date:** May 2026
