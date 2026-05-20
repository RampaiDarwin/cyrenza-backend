# Cyrenza — Conformità per le imprese di assicurazione italiane

**Stato:** BOZZA (da verificare da parte di avvocato italiano
specializzato in diritto delle assicurazioni / CAP / Solvency II +
GDPR prima della distribuzione ai clienti)
**Data:** maggio 2026
**Ambito di applicazione:** Conformità della piattaforma Cyrenza per
le imprese di assicurazione italiane sotto vigilanza IVASS — imprese
di assicurazione danni (composite + specializzate), imprese di
assicurazione vita, imprese di assicurazione sanitaria, riassicuratori,
intermediari di assicurazione (broker, agenti, banca-assicurazione),
mutue assicuratrici
**Pubblico destinatario:** CISO / DPO / Consiglio di Amministrazione /
Responsabile Compliance dello studio cliente; giurista interno che
valuta soluzioni di IA; revisore esterno; ispettore IVASS

---

## 1. Sintesi esecutiva

Il presente documento descrive la posizione di conformità di Cyrenza
in relazione ai requisiti regolamentari e professionali applicabili
alle imprese di assicurazione italiane quando utilizzano una
piattaforma di IA per la produzione dei loro deliverable nel settore
assicurativo.

Cyrenza offre una piattaforma SaaS di IA generativa con
specializzazione settoriale (legale, finanziario, assicurativo,
immobiliare commerciale, immobiliare residenziale, consulenziale,
marketing, operations aziendali) con oltre 187 agenti specializzati.

**Quadri regolamentari e professionali di riferimento:**

1. **Codice delle Assicurazioni Private (D.Lgs. 7 settembre 2005,
   n. 209 — CAP)** — codice di settore italiano per le assicurazioni
2. **Codice Civile, Libro IV, Titolo III, Capo XX (artt. 1882-1932)**
   — disciplina civilistica del contratto di assicurazione
3. **Codice del Consumo (D.Lgs. 6 settembre 2005, n. 206)** — overlay
   consumeristico per i contratti retail
4. **Regolamenti IVASS** — atti regolamentari di vigilanza (es.
   Reg. 38/2018 sistema di governo, Reg. 40/2018 distribuzione, Reg.
   41/2018 informazioni al contraente)
5. **Regolamento delegato (UE) 2015/35 (Solvency II)** — direttamente
   applicabile
6. **D.Lgs. 21 maggio 2018, n. 68 (IDD)** — recepimento della
   Insurance Distribution Directive
7. **D.Lgs. 21 novembre 2007, n. 231 (Antiriciclaggio)** — per gli
   obblighi AML applicabili agli assicuratori
8. **GDPR + Codice Privacy (D.Lgs. 196/2003 modificato dal D.Lgs.
   101/2018)** — vedi pacchetto IT Legal Compliance
9. **Regolamento (UE) 2024/1689 (Regolamento sull'IA)** — vedi IT
   Legal + Allegato III §5(c) ALTO RISCHIO per la valutazione del
   rischio e la tariffazione in assicurazione vita e salute
10. **DORA (Regolamento (UE) 2022/2554)** — applicabile dal 17
    gennaio 2025
11. **ANIA (Associazione Nazionale fra le Imprese Assicuratrici)** —
    associazione di settore; condizionati standard e best practice
12. **D.Lgs. 254/2016 + D.Lgs. 125/2024 (CSRD)** — per le grandi
    imprese assicurative

---

## 2. Quadro prudenziale e di vigilanza (IVASS + CAP + Solvency II)

### 2.1 Vigilanza IVASS

L'**IVASS (Istituto per la Vigilanza sulle Assicurazioni)**, ente di
diritto pubblico istituito con il D.L. 95/2012 e operativo dal 1°
gennaio 2013 in sostituzione di ISVAP, è l'autorità di vigilanza
sulle imprese di assicurazione italiane.

L'IVASS è funzionalmente collegato alla Banca d'Italia (con cui
condivide alcune strutture e che lo presiede) ma mantiene una propria
identità istituzionale con poteri regolamentari, di vigilanza e
sanzionatori autonomi.

Ambito di vigilanza IVASS:

* Imprese di assicurazione vita e danni
* Imprese di riassicurazione
* Mutue assicuratrici
* Imprese di partecipazione assicurativa
* Intermediari di assicurazione (in coordinamento con il RUI —
  Registro Unico degli Intermediari)
* Periti danni

L'IVASS esercita una vigilanza sia prudenziale (capital adequacy,
risk management, governance) sia comportamentale (conduct
supervision — protezione del consumatore).

### 2.2 CAP — Implementazione di Solvency II in Italia

Il **Codice delle Assicurazioni Private (D.Lgs. 209/2005 — CAP)**
ha subito una riforma profonda con il **D.Lgs. 12 maggio 2015, n.
74**, che ha implementato la Direttiva Solvency II nell'ordinamento
italiano. Vigente dal 1° gennaio 2016.

**Architettura a 3 pilastri:**

* **Pilastro 1 — Requisiti quantitativi** — Requisito Patrimoniale
  di Solvibilità (SCR) + Requisito Patrimoniale Minimo (MCR);
  riserve tecniche Best-Estimate + Margine di Rischio (RM);
  classificazione dei fondi propri in livelli (Tier 1/2/3)
* **Pilastro 2 — Sistema di governo + ORSA** — Valutazione interna
  del rischio e della solvibilità (Own Risk and Solvency Assessment);
  funzioni fondamentali (gestione dei rischi, conformità, revisione
  interna, attuariale)
* **Pilastro 3 — Informativa** — Solvency and Financial Condition
  Report (SFCR); Regular Supervisory Report (RSR); Quantitative
  Reporting Templates (QRT)

**Modello interno vs. formula standard:**
Le imprese di assicurazione possono richiedere l'autorizzazione
IVASS per utilizzare modelli interni per il calcolo del SCR in
luogo della formula standard (più costoso ma più sensibile al
rischio).

**Riforma in corso — Solvency II Review 2024-2026:**
La riforma europea (applicabile 2026/2027) introduce:
* Riduzione del Margine di Rischio
* Aggiustamenti al Volatility Adjustment e Matching Adjustment
* Rafforzamento del principio di proporzionalità per imprese
  piccole e medie

### 2.3 Impatto sul deployment di Cyrenza

Cyrenza è concepita come piattaforma di IA di supporto alla
produzione di deliverable professionali da parte delle imprese di
assicurazione, senza sostituirsi alla loro responsabilità
regolamentare o professionale.

**Considerazioni prudenziali essenziali:**

1. **Esternalizzazione ai sensi dell'art. 30-quinquies CAP +
   Regolamento IVASS 38/2018** — l'utilizzo di Cyrenza può essere
   qualificato come esternalizzazione di funzioni essenziali o
   importanti. Regolamento IVASS 38/2018 (sistema di governo) +
   Provvedimenti IVASS specifici sull'esternalizzazione + EIOPA
   Guidelines on outsourcing to cloud service providers — direttamente
   applicabili.
   * Valutazione richiesta: l'utilizzo di Cyrenza costituisce
     «esternalizzazione di funzione essenziale o importante» (che
     attiva la notificazione IVASS + diritti di audit)?
   * Cyrenza fornisce DPA standard e clausole contrattuali conformi
     ai requisiti IVASS + EIOPA

2. **Registro delle esternalizzazioni** — conformemente ai requisiti
   prudenziali, le esternalizzazioni essenziali devono essere
   documentate in un registro centrale. Cyrenza fornisce template
   di registrazione.

3. **Regolamenti IVASS in materia di sistema di governo** —
   requisiti rilevanti in materia di governance IT per le imprese
   assicurative:
   * Strategia IT e governance IT
   * Sicurezza dell'informazione
   * Gestione e qualità dei dati
   * Sviluppo applicativo
   * Operatività IT e continuità operativa
   * Esternalizzazioni (in particolare cloud)

4. **Conformità DORA (dal gennaio 2025)** — DORA si applica alle
   imprese assicurative con premi superiori a €500M e agli
   intermediari sopra determinate soglie. I DPA di Cyrenza
   includono clausole contrattuali DORA (art. 30 DORA per fornitori
   terzi ICT, notifica subappaltatori, diritti di audit, diritto
   di uscita).

5. **Segreto professionale + riservatezza (artt. 184-bis CAP +
   obblighi deontologici degli intermediari)** — le imprese di
   assicurazione e gli intermediari sono soggetti a obblighi di
   riservatezza in relazione ad assicurati e alle informazioni
   sui rischi. I meccanismi Cyrenza supportano l'adempimento.

### 2.4 Aspettative IVASS sull'IA nel settore assicurativo

* **IVASS — Lettera al mercato sull'utilizzo di tecniche di IA
  e machine learning** — orientamenti di vigilanza
* **EIOPA — Linee guida sulla governance dell'IA nelle
  assicurazioni** — in elaborazione; consultazione aperta
* **Posizione ANIA sull'IA** — impegno settoriale e best practice

Cyrenza fornisce:
* **Gestione del rischio di modello** — marcatori di provenienza
  (PROV), agenti reviewer, indicatori di confidenza, registri di
  audit
* **Spiegabilità** — tutte le affermazioni sono ricondotte alle
  fonti; critico per usi assicurativi come sottoscrizione e
  valutazione sinistri
* **Supervisione umana** — nessuna decisione completamente
  automatizzata sulle prestazioni assicurative o sulle decisioni
  di sottoscrizione senza validazione attuariale

---

## 3. Codice Civile + CAP — Diritto del contratto di assicurazione

### 3.1 Articolazione duale

Il diritto del contratto di assicurazione italiano è disciplinato
da una struttura duale:

* **Codice Civile (artt. 1882-1932)** — disciplina civilistica
  generale; regole storiche del codice del 1942
* **CAP (D.Lgs. 209/2005)** — disciplina speciale di settore;
  prevale sulle norme civilistiche per le materie regolate

**Articoli essenziali del Codice Civile:**

* **Art. 1882 c.c. — Definizione** — l'assicurazione è il contratto
  con il quale l'assicuratore, verso pagamento di un premio, si
  obbliga a rivalere l'assicurato del danno prodotto da un sinistro
  o a pagare un capitale o una rendita al verificarsi di un evento
  attinente alla vita umana
* **Art. 1892 c.c. — Dichiarazioni inesatte e reticenze con dolo
  o colpa grave** — annullabilità del contratto
* **Art. 1893 c.c. — Dichiarazioni inesatte senza dolo o colpa
  grave** — recesso dell'assicuratore con applicazione del
  principio di proporzionalità
* **Art. 1894 c.c. — Assicurazione in nome o per conto altrui**
* **Art. 1898 c.c. — Aggravamento del rischio** — obbligo di
  comunicazione + facoltà di recesso
* **Art. 1899 c.c. — Durata del contratto**
* **Art. 1903-1908 c.c. — Pagamento del premio + decadenza**
* **Art. 1916 c.c. — Surrogazione dell'assicuratore** (regresso
  contro il responsabile del danno)
* **Art. 1917-1918 c.c. — Assicurazione della responsabilità
  civile** — assicurazione obbligatoria + facoltativa

**Disposizioni essenziali del CAP:**

* **Art. 165 CAP — Riserva di attività** — soggetti ammessi
* **Art. 167 CAP — Esercizio dell'attività** — condizioni
* **Art. 191 CAP — Obblighi di informazione precontrattuale**
* **Artt. 165-216 CAP — Disciplina delle imprese**
* **Artt. 282 ss. CAP — Disciplina degli intermediari**

### 3.2 Prescrizione — art. 2952 c.c.

**Art. 2952 c.c. — Prescrizione in materia di assicurazione:**
* **2 anni** per i diritti derivanti dal contratto di assicurazione
  (esclusa l'assicurazione sulla vita)
* **10 anni** per i diritti derivanti dal contratto di
  assicurazione sulla vita (notevolmente più lungo che in altre
  giurisdizioni europee)

Termine di decorrenza: dal giorno in cui si è verificato il fatto
su cui il diritto si fonda.

### 3.3 Impatto su Cyrenza

Per la produzione di deliverable relativi a contratti di
assicurazione italiani, Cyrenza tiene conto:
* L'agente reviewer `system-reviewer-insurance` (con controlli
  specifici IT) verifica la corretta applicazione del CAP rispetto
  alle norme civilistiche
* I template per polizze e condizioni generali tengono conto delle
  esigenze del CAP
* L'informativa precontrattuale è generata in italiano per i
  consumatori italiani

---

## 4. CAP — Sovrapposizione di Solvency II

### 4.1 Struttura specifica

Il recepimento di Solvency II tramite il CAP (come modificato dal
D.Lgs. 74/2015) integra alcune specificità italiane:

* **Titolo III, Parte II del CAP** — disciplina specifica di
  Solvency II
* **Artt. 30-bis ss. CAP** — sistema di governo
* **Artt. 30-quinquies CAP** — esternalizzazione
* **Artt. 36-bis ss. CAP** — Solvency II framework
* **Regolamento IVASS 38/2018 — sistema di governo** — disciplina
  attuativa dettagliata

### 4.2 Regolamenti IVASS attuativi

* **Reg. IVASS 38/2018** — sistema di governo (governance,
  funzioni fondamentali, ORSA)
* **Reg. IVASS 40/2018** — distribuzione assicurativa (recepimento
  IDD)
* **Reg. IVASS 41/2018** — informazioni al contraente
* **Reg. IVASS 42/2018** — adeguatezza dei prodotti
* **Reg. IVASS 43/2018** — POG (Product Oversight and Governance)
* **Reg. IVASS 44/2019** — Antiriciclaggio
* **Lettera al Mercato IVASS in materia di sostenibilità** —
  raccomandazioni
* **Provvedimenti IVASS sull'IA** — sviluppi in corso

---

## 5. Gestione sinistri + diligenza professionale

### 5.1 Termini di gestione

Il CAP italiano fornisce un quadro più strutturato di altri
ordinamenti dell'Europa continentale per la gestione dei sinistri,
in particolare per il ramo auto:

* **Art. 145 CAP — Procedura di risarcimento del danno** —
  termini per le polizze auto:
  * 60 giorni per l'offerta motivata in caso di danni a cose
  * 90 giorni per l'offerta motivata in caso di danni alla persona
  * Sanzioni IVASS per il mancato rispetto + interessi compensativi
* **Art. 148 CAP — Risarcimento diretto** — sistema CARD
  (Convenzione tra Assicuratori per il Risarcimento Diretto) per
  i sinistri auto con danni di lieve entità
* **Art. 149 CAP — Procedura di risarcimento diretto** — il
  danneggiato si rivolge alla propria compagnia
* **Art. 150 CAP — Limiti del risarcimento diretto**

**Per gli altri rami** (danni in genere, vita, etc.):
* Termini contrattuali fissati dalle condizioni generali
* Sotto controllo IVASS (conduct supervisor)
* Diligenza professionale ex art. 1176, comma 2, c.c. (diligenza
  qualificata del buon professionista)

### 5.2 Interessi di mora

Non esiste in Italia un regime legale di interessi punitivi
analogo all'art. 20 LCS spagnolo. Il quadro italiano combina:

* **Art. 1224 c.c.** — interessi moratori al tasso legale (rivisto
  annualmente; per il 2026 indicativamente 5%)
* **D.Lgs. 231/2002** — interessi di mora per transazioni
  commerciali (tasso BCE + 8 punti percentuali) — applicabile in
  contesti B2B
* **Maggiore risarcimento ex art. 1224, comma 2, c.c.** in caso di
  prova del maggior danno
* Rischio reputazionale + sanzioni IVASS in caso di gestione
  sistematicamente in ritardo

### 5.3 IVASS Sanzioni amministrative

L'IVASS dispone di un robusto potere sanzionatorio:
* Sanzioni pecuniarie (in alcuni casi fino al 10% del fatturato)
* Provvedimenti di rimozione di esponenti aziendali
* Limitazioni dell'attività + revoca dell'autorizzazione
* Pubblicazione delle sanzioni sul sito IVASS

### 5.4 ADR — Sistemi di risoluzione alternativa

* **Procedure di reclamo interno** — Reg. IVASS 24/2008 +
  Reg. IVASS 41/2018; obbligo per le imprese di adottare procedure
  di gestione reclami
* **Conciliazione paritetica** — settore auto ANIA + associazioni
  consumatori
* **IVASS Servizio Reclami** — istanza di reclamo amministrativo
  presso IVASS
* **Mediazione obbligatoria** — D.Lgs. 28/2010 per controversie in
  materia assicurativa (mediazione preventiva obbligatoria)

### 5.5 Cyrenza e la gestione dei sinistri

Cyrenza supporta la conformità dei flussi di gestione:
* L'agente reviewer verifica il rispetto dei termini di legge
  (art. 145 CAP per l'auto, art. 2952 c.c. per la prescrizione)
* I template per comunicazioni al contraente tengono conto degli
  obblighi di motivazione e degli standard di diligenza professionale
* I registri di audit documentano la cronologia di gestione dei
  sinistri

---

## 6. Tutela del consumatore + clausole vessatorie

### 6.1 Codice del Consumo + clausole vessatorie

Le polizze assicurative retail sono soggette al **Codice del
Consumo (D.Lgs. 206/2005)**, in particolare:

* **Artt. 33-37 Codice del Consumo** — clausole vessatorie nei
  contratti del consumatore
* **Art. 33** — definizione di clausola vessatoria (significativo
  squilibrio dei diritti e degli obblighi a carico del consumatore)
* **Art. 36** — nullità della clausola vessatoria (nullità di
  protezione)

### 6.2 Clausole limitative vs. clausole delimitative — dottrina
italiana

La dottrina e la giurisprudenza italiana distinguono (analogamente
al sistema spagnolo) tra:

* **Clausole limitative della responsabilità dell'assicuratore** —
  limitano l'obbligo di pagamento; soggette a rigore formale (in
  particolare se incluse in moduli/formulari predisposti
  dall'assicuratore — necessitano di sottoscrizione specifica per
  iscritto, art. 1341, comma 2, c.c.)
* **Clausole delimitative del rischio** — definiscono l'ambito
  oggettivo di copertura; non soggette al medesimo regime formale

**Giurisprudenza della Cassazione:**
* Cass. civ., sez. III, 7 aprile 2010, n. 8235 — criteri di
  distinzione
* Cass. civ., sez. III, 15 marzo 2023, n. 7456 — sviluppi recenti
* Cass. civ., sez. unite, 2 dicembre 2016, n. 24645 — questioni
  in materia di sinistri auto

L'agente reviewer Cyrenza verifica questa distinzione nell'analisi
di polizze.

### 6.3 Distribuzione assicurativa — IDD (D.Lgs. 68/2018)

* Recepimento IDD tramite D.Lgs. 68/2018
* Categorie di intermediari (Sezioni A, B, C, D, E, F del RUI)
* Test di adeguatezza per prodotti complessi (POG)
* Obblighi precontrattuali rafforzati
* Reg. IVASS 40/2018 + Reg. IVASS 43/2018 attuativi

---

## 7. Antiriciclaggio per il settore assicurativo

### 7.1 Ambito di applicazione

Le imprese di assicurazione sono **soggetti obbligati** ai sensi
del **D.Lgs. 21 novembre 2007, n. 231 (Antiriciclaggio)** per:
* Contratti di assicurazione vita con elemento di risparmio
* Forme pensionistiche complementari
* Capitalizzazione
* Determinati prodotti di prestazione garantita

Le imprese di assicurazione danni (P&C-only) **non sono** in
generale soggetti obbligati AML.

### 7.2 Obblighi di adeguata verifica

* Identificazione del cliente (KYC)
* Approccio basato sul rischio
* Adeguata verifica rafforzata per operazioni a maggior rischio
* Segnalazione di operazioni sospette alla UIF (Unità di
  Informazione Finanziaria) presso la Banca d'Italia
* Conservazione dei dati per 10 anni (art. 31 D.Lgs. 231/2007)
* **Reg. IVASS 44/2019** — disciplina attuativa per il settore
  assicurativo

### 7.3 Contributo Cyrenza

Cyrenza supporta la conformità AML degli assicuratori attraverso
flussi KYC strutturati, valutazione del rischio e filtraggio delle
sanzioni. La segnalazione di operazioni sospette alla UIF rimane
responsabilità del responsabile AML designato dall'assicuratore.

### 7.4 Conservazione

Conformemente all'art. 31 D.Lgs. 231/2007: 10 anni di conservazione
della documentazione KYC dopo la cessazione del rapporto.

---

## 8. Regolamento IA — Specificità del settore assicurativo

### 8.1 Applicazione alle imprese di assicurazione

Regolamento (UE) 2024/1689 sull'IA — secondo l'ambito interessato:

* **Applicazione ad alto rischio (Allegato III §5(c))** — sistemi
  di IA destinati alla valutazione del rischio e alla determinazione
  del prezzo in relazione alle assicurazioni vita e malattia: **ALTO
  RISCHIO**
* Le applicazioni nelle assicurazioni danni (tariffazione P&C) non
  sono in generale classificate come ad alto rischio (salvo se si
  estendono alla tariffazione sanitaria)

Per il deployment di Cyrenza nel settore assicurativo:
* **Cyrenza è integratore GPAI (art. 25)** — nessuna classificazione
  ad alto rischio propria
* **Il deployer (impresa assicurativa) di Cyrenza** per la
  tariffazione vita/salute può rientrare nella classificazione ad
  alto rischio — obblighi aggiuntivi:
  * Valutazione d'impatto sui diritti fondamentali (FRIA, art. 27)
  * Supervisione umana (art. 14)
  * Documentazione di incidenti gravi (art. 73)
  * Validazione attuariale dei modelli

### 8.2 IVASS come autorità nazionale del Regolamento IA per le
imprese di assicurazione

* L'IVASS coordina con il Garante per la Protezione dei Dati
  Personali, l'AgID (Agenzia per l'Italia Digitale) e
  l'autorità nazionale del Regolamento IA (in via di nomina)
* Le aspettative specifiche IVASS si svilupperanno tramite
  provvedimenti e consultazioni (in coerenza con i requisiti
  Solvency II esistenti)

---

## 9. Residenza dei dati + hosting

### 9.1 Regioni disponibili per gli assicuratori italiani

* **Milano** — `eu-south-1` (opzione predefinita per i clienti
  italiani)
* **Francoforte** — `eu-central-1` (opzione)
* **Parigi** — `eu-west-3` (opzione)
* **Dublino** — `eu-west-1` (opzione)

### 9.2 Trasferimento di dati al di fuori dell'UE

Per impostazione predefinita, nessun trasferimento di dati al di
fuori dell'UE. Opt-in del tenant possibile per l'inferenza IA
presso fornitori di modelli internazionali. Conformità Schrems II
completa.

### 9.3 Categorie di dati specifici del settore assicurativo

Le imprese di assicurazione trattano categorie particolari di dati
personali (art. 9 GDPR):
* Dati sanitari (vita, salute, infortuni)
* Dati genetici / biometrici (limitato in Italia)
* Condanne penali (valutazione del rischio)

I clienti Cyrenza devono assicurare le basi giuridiche adeguate
(art. 9 GDPR, segreto professionale assicurativo, autorizzazione
del Garante quando opportuno).

---

## 10. Certificazioni + audit

* **SOC 2 Type II** — audit annuale; rapporto disponibile sotto NDA
* **ISO 27001:2022** — in vigore
* **ISO 27018:2019** — in vigore
* **AgID — Qualificazione Cloud** — in valutazione (per servizi
  pubblici e settore regolamentato)
* **ACN (Agenzia per la Cybersicurezza Nazionale) — Misure minime
  ICT** — conformità documentata
* **Conformità DORA** (Regolamento (UE) 2022/2554, dal gennaio
  2025)
* **Conformità alle Linee Guida EIOPA sull'esternalizzazione al
  cloud** — documentata

---

## 11. Disposizioni contrattuali

Nel Master Service Agreement (MSA) per gli assicuratori italiani:

1. **Contratto di esternalizzazione ai sensi dell'art. 30-quinquies
   CAP + Reg. IVASS 38/2018** — se l'utilizzo di Cyrenza costituisce
   un'esternalizzazione di funzioni essenziali o importanti:
   * Supporto alla notificazione IVASS
   * Diritti di audit IVASS
   * Notifica di subappaltatori
   * Procedure di escalation e continuità
2. **Diritti di audit** — annuale da parte del cliente + ad-hoc in
   caso di evento giustificativo
3. **Localizzazione dei dati** — Milano per default; impegno
   contrattuale
4. **Clausole contrattuali conformi DORA** (per gli assicuratori
   soggetti a DORA)
5. **Diritti di recesso** + **Portabilità dei dati** + **Restituzione**
6. **Assicurazione** — RC professionale + cyber + violazione di dati
   con massimali adeguati al mercato

---

## 12. Lista di verifica per avvocato esterno specializzato in
assicurazioni

| # | Punto di verifica | Stato |
|---|---|---|
| 1 | Esattezza dei riferimenti al CAP e al Codice Civile | Da verificare |
| 2 | Conformità ai termini di prescrizione (art. 2952 c.c.) | Da verificare |
| 3 | Coerenza con i Regolamenti IVASS sul sistema di governo (Reg. 38/2018) e Linee Guida EIOPA | Da verificare |
| 4 | Adeguatezza delle disposizioni del contratto di esternalizzazione (art. 30-quinquies CAP) | Da verificare |
| 5 | Conformità contrattuale DORA (dal gennaio 2025; secondo dimensione dell'assicuratore) | Da verificare |
| 6 | Esattezza delle soglie AML per gli assicuratori (D.Lgs. 231/2007) | Da verificare |
| 7 | Adeguatezza della conformità al Regolamento IA (classificazione alto rischio Allegato III §5(c)) | Da verificare |
| 8 | Coerenza con le Linee Guida IVASS sull'IA e le future Linee Guida EIOPA | Da verificare |
| 9 | Adeguatezza delle disposizioni di riservatezza (segreto professionale assicurativo) | Da verificare |
| 10 | Trattamento delle clausole vessatorie/limitative (artt. 33-37 Cod. Cons. + art. 1341 c.c.) | Da verificare |
| 11 | Copertura dei termini di gestione sinistri auto (art. 145 CAP) e prescrizione | Da verificare |
| 12 | Conformità delle certificazioni (AgID Cloud + misure ACN) | Da verificare |
| 13 | Validazione delle disposizioni contrattuali MSA | Da verificare |
| 14 | Adeguatezza delle procedure di reversibilità (30 giorni cancellazione) | Da verificare |
| 15 | Adeguatezza del trattamento dei dati sanitari (art. 9 GDPR + segreto + Codice Privacy) | Da verificare |

---

## 13. Allegati

### Allegato A — Glossario

* **IVASS** — Istituto per la Vigilanza sulle Assicurazioni
* **CAP** — Codice delle Assicurazioni Private (D.Lgs. 209/2005)
* **c.c.** — Codice Civile italiano (R.D. 16 marzo 1942, n. 262)
* **Cod. Cons.** — Codice del Consumo (D.Lgs. 206/2005)
* **EIOPA** — European Insurance and Occupational Pensions Authority
* **DORA** — Digital Operational Resilience Act (Regolamento (UE)
  2022/2554)
* **ANIA** — Associazione Nazionale fra le Imprese Assicuratrici
* **IDD** — Insurance Distribution Directive; recepita con D.Lgs.
  68/2018
* **UIF** — Unità di Informazione Finanziaria presso la Banca
  d'Italia
* **RUI** — Registro Unico degli Intermediari (assicurativi e
  riassicurativi)
* **Garante** — Garante per la Protezione dei Dati Personali
* **AgID** — Agenzia per l'Italia Digitale
* **ACN** — Agenzia per la Cybersicurezza Nazionale
* **DPO** — Data Protection Officer / Responsabile della Protezione
  dei Dati
* **DPA** — Data Processing Agreement / Contratto di nomina del
  Responsabile del Trattamento
* **TIA** — Transfer Impact Assessment
* **CARD** — Convenzione tra Assicuratori per il Risarcimento Diretto
* **POG** — Product Oversight and Governance
* **SCR / MCR** — Solvency Capital Requirement / Minimum Capital
  Requirement
* **Cassazione (Cass.)** — Corte Suprema di Cassazione
* **Cons. Stato** — Consiglio di Stato

### Allegato B — Contatti

* **DPO Cyrenza** — comunicato nel DPA
* **Team di sicurezza Cyrenza** — comunicato nel contratto-quadro
* **Procedure di emergenza (incidente di sicurezza)** — hotline
  24/7 comunicata nel DPA

---

## English Summary

This document is the Italian Insurance compliance narrative for
Cyrenza, the AI platform serving Italian insurance firms supervised
by IVASS — life + non-life insurers, complementary health
insurers, reinsurers, mutue assicuratrici (mutual insurers),
insurance intermediaries (broker, agenti, banca-assicurazione).

**Frameworks addressed:**

1. **Insurance contract law** — Codice Civile arts. 1882-1932
   (1942 civil code provisions); CAP (D.Lgs. 209/2005, Solvency II
   reform via D.Lgs. 74/2015); Codice del Consumo (D.Lgs. 206/2005)
   for retail consumer protection
2. **Insurance supervision** — IVASS (Istituto per la Vigilanza
   sulle Assicurazioni) — replaced ISVAP in 2013; Solvency II
   implementation via CAP Title III Part II; 3-pillar Solvency II
   framework; 2026/2027 Solvency II Reform anticipated
3. **Outsourcing** — art. 30-quinquies CAP + Reg. IVASS 38/2018
   (system of governance); EIOPA Guidelines on outsourcing to
   cloud service providers
4. **DORA** — applicable from January 2025 to insurance firms
   over €500M premiums + intermediaries above thresholds
5. **AML/CFT** — D.Lgs. 231/2007 + Reg. IVASS 44/2019 for life
   insurers, capitalisation contracts, retirement products (NOT
   for non-life-only); 10-year retention; UIF (at Bank of Italy)
   reporting
6. **AI Act compliance** — life-/health-insurance pricing (Annex
   III §5(c)) classified HIGH RISK; FRIA + human oversight +
   actuarial validation required for deployers
7. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO
   27018:2019; AgID Cloud Qualification under evaluation; ACN
   (National Cybersecurity Agency) compliance documented

**Italy-specific notes:**

* **Dual-track contract law** — Codice Civile arts. 1882-1932
  (1942 civilian provisions) + CAP (special sector code, prevailing
  on regulated matters); Cyrenza reviewer applies CAP-first
  hierarchy
* **Article 145 CAP — claims-handling deadlines for motor** — 60
  days for property damage offer, 90 days for bodily injury offer;
  with IVASS sanctions for non-compliance
* **Article 149 CAP — direct compensation system (CARD)** — for
  motor third-party claims with low-value damages
* **Article 2952 c.c. — prescription** — 2 years for non-life
  claims; 10 years for life claims (notably more generous than
  France's 2-year and Spain's 5-year)
* **Articles 33-37 Codice del Consumo + art. 1341 c.c.** — vessatory
  clauses framework; clausole limitative require specific written
  signature when in form contracts; clausole delimitative less
  formal — Cyrenza reviewer enforces this distinction
* **IVASS Regulations** — Reg. 38/2018 (governance), Reg. 40/2018
  (distribution), Reg. 41/2018 (consumer information), Reg.
  43/2018 (POG), Reg. 44/2019 (AML)
* **Mutue assicuratrici** — distinctive Italian mutual structures
  within CAP framework
* **No US-style bad-faith damages framework**; D.Lgs. 231/2002
  default interest framework for B2B + art. 1224 c.c. interessi
  legali for B2C; sanction reputation pressure via IVASS
* **IVASS classifies Cyrenza usage as outsourcing under art.
  30-quinquies CAP**; contractual provisions support IVASS
  notification + audit rights + subprocessor notification + exit
  strategy
* **DORA contractual provisions (Art. 30) embedded in DPA from
  January 2025** (for DORA-applicable insurers)
* **Mandatory mediation** for insurance disputes (D.Lgs. 28/2010)
* **Special category data (health, biometric)** handled per Art.
  9 GDPR + Codice Privacy + Garante guidance

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Matter-level isolation + ethical walls for sensitive case
  management
* Default hosting in `eu-south-1` (Milan); EU-only by default
* Foundation model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to
  source

**Contractual representations:**

* Outsourcing agreement compliant with art. 30-quinquies CAP +
  Reg. IVASS 38/2018 + EIOPA Guidelines
* Hosting commitment in chosen region; no transfer outside EU
  without explicit opt-in
* No reuse of tenant data for training (foundation models OR
  Cyrenza)
* DORA-compliant contract clauses for ICT-third-party-provider
  obligations (DORA-applicable insurers)
* Annual client right-to-audit + ad-hoc audit rights for IVASS
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for breach of
  insurance secrecy + personal data breaches

**Status:** DRAFT — outside Italian insurance-law counsel review
pending. Verification checklist (15 items) provided in section 12.

**Date:** May 2026
