# Cyrenza — Conformité pour les prestataires français de conseil (stratégie, management, audit, expertise comptable, conseil RH et IT)

**Statut :** PROJET (à valider par avocat français spécialisé en droit
des professions réglementées + protection des données + droit de la
commande publique avant distribution clients)
**Date du projet :** Mai 2026
**Périmètre :** Conformité de la plateforme Cyrenza pour les
prestataires français de conseil — cabinets de conseil en stratégie
et management (MBB-style et boutiques spécialisées) ; cabinets
d'expertise comptable inscrits à l'OEC ; cabinets de commissariat
aux comptes inscrits à la CNCC ; cabinets d'avocats opérant des
prestations de conseil ; cabinets de conseil RH ; ESN (entreprises
de services du numérique) ; cabinets de conseil au secteur public
**Audience cible :** Direction Générale / Associé / RSSI / DPO /
Responsable Conformité du cabinet ; juriste interne évaluant les
solutions d'IA ; CAC ; auditeur de l'OEC, de la CNCC ou de l'Ordre
des avocats ; acheteur public

---

## 1. Sommaire exécutif

Ce document décrit la posture de conformité de Cyrenza vis-à-vis des
exigences réglementaires, déontologiques et contractuelles
applicables aux prestataires français de conseil utilisant une
plateforme d'IA pour la production de prestations professionnelles
destinées à leurs clients et donneurs d'ordre.

Cyrenza fournit une plateforme SaaS d'intelligence artificielle
générative spécialisée par verticale métier (juridique, finance,
immobilier commercial, immobilier résidentiel, assurance, conseil,
marketing, opérations) avec 187+ agents spécialistes. La
spécialisation conseil couvre notamment les notes de stratégie, les
études de marché, les rapports de due diligence, les plans de
restructuration, les plans d'intégration post-acquisition, les
études du secteur public, ainsi que les feuilles de travail
d'expertise comptable et d'audit légal.

**Cadres réglementaires + professionnels de référence :**

1. **Loi du 31 décembre 1971** (réformée notamment par la loi
   2011-331) — articles 54 et suivants : périmètre du droit
   réservé aux professions juridiques et judiciaires (consultation
   juridique + rédaction d'actes sous seing privé) — *équivalent
   français du UPL*
2. **Ordonnance n° 45-2138 du 19 septembre 1945** — profession
   d'expert-comptable ; périmètre réservé (mission de tenue,
   présentation, surveillance des comptes pour autrui)
3. **Code de commerce, livre VIII** — commissariat aux comptes ;
   transposition de la directive Audit (2014/56/UE + règlement
   537/2014 pour les EIP)
4. **Code de déontologie des experts-comptables** (annexé à
   l'ordonnance de 1945, modifié 2007 et suivants) — secret
   professionnel, indépendance, conflits d'intérêts
5. **Code de déontologie des commissaires aux comptes** (décret
   2005-1412 + livre VIII C. com.) — indépendance renforcée pour
   missions EIP
6. **Règlement Intérieur National (RIN) des avocats + RGI**
   (règlement intérieur général) — pour cabinets d'avocats opérant
   activités de conseil
7. **RGPD + Loi Informatique et Libertés (LIL)** — voir le pack
   fr_legal pour le détail
8. **Loi Sapin II (Loi 2016-1691 du 9 décembre 2016)** —
   anti-corruption ; programme de conformité obligatoire pour
   entreprises ≥500 salariés et CA ≥100 M€ ; AFA (Agence française
   anticorruption)
9. **Loi sur le devoir de vigilance (Loi 2017-399 du 27 mars 2017)**
   — pour entreprises ≥5 000 salariés en France ou ≥10 000 dans
   le monde ; plan de vigilance + reporting
10. **Code monétaire et financier — Titre VI Livre V (LCB-FT)** —
    obligations applicables aux experts-comptables + CAC + avocats
    sur certaines missions
11. **Référentiel SecNumCloud (ANSSI)** — pour hébergement données
    sensibles secteur public
12. **Règlement (UE) 2024/1689 (RIA / AI Act)** — voir le pack
    fr_legal + supplément conseil ci-dessous

---

## 2. Cadre des professions réglementées de conseil

### 2.1 Périmètres réservés et exercice illégal (équivalents UPL)

Trois périmètres réservés majeurs :

**(a) Périmètre du droit (loi 1971 art. 54 et s.)**

La consultation juridique et la rédaction d'actes sous seing privé
pour autrui sont réservées aux personnes inscrites sur une liste
limitative : avocats, notaires, huissiers, commissaires-priseurs
judiciaires, administrateurs et mandataires judiciaires, experts-
comptables (dans le cadre principal de leur activité), professeurs
de droit, juristes d'entreprise (pour leur employeur), organisations
professionnelles agréées (consultations sectorielles), etc.

L'exercice illégal du droit est puni d'un an d'emprisonnement et
de 15 000 EUR d'amende (art. 72 loi 1971).

**(b) Périmètre de l'expertise comptable (ord. 1945 art. 2)**

Sont réservées à l'expert-comptable inscrit au tableau de l'OEC les
missions de tenue, de surveillance, de centralisation et de
présentation des comptes pour le compte d'autrui. L'exercice
illégal de la profession est puni d'un an d'emprisonnement et
de 15 000 EUR d'amende.

**(c) Périmètre du commissariat aux comptes (livre VIII C. com.)**

Sont réservées aux CAC inscrits à la CNCC les missions de
certification des comptes annuels et consolidés des entités
soumises à audit légal. Pour les EIP (entités d'intérêt public),
règlement 537/2014 + indépendance renforcée + rotation +
limitation services autres que d'audit (NAS — Non-Audit Services).

**Implications pour le déploiement Cyrenza :**

Cyrenza n'est NI avocat, NI expert-comptable, NI commissaire aux
comptes. Cyrenza est un outil qui assiste le professionnel dans la
production de ses prestations. La responsabilité déontologique pour
le contenu, la qualité et l'adéquation de la prestation reste
intégralement chez le professionnel mandaté.

* Les modèles d'output portent par défaut la mention :
  "Produit avec l'assistance de Cyrenza — IA ; évaluation
  professionnelle finale et responsabilité incombent au professionnel
  signataire"
* Les agents reviewers signalent les outputs qui touchent à un
  périmètre réservé (par exemple : "Cette affirmation contient
  une qualification juridique concrète — vérification par avocat
  requise")
* Pour les cabinets de conseil sans professionnels réglementés
  internes, des garde-fous explicites empêchent l'IA de produire
  des consultations juridiques au sens de la loi 1971 (Cyrenza
  livre la structure + les options + les questions à poser à
  l'avocat ; pas la qualification juridique)

### 2.2 Secret professionnel (art. 226-13 C. pén. + déontologies)

Les avocats (RIN art. 2), experts-comptables (ordonnance 1945
art. 21) et commissaires aux comptes (livre VIII C. com. + code de
déontologie) sont soumis à un secret professionnel pénalement
sanctionné (art. 226-13 C. pén. : 1 an d'emprisonnement et
15 000 EUR d'amende).

Pour les cabinets de conseil non réglementés (stratégie, management,
RH, IT), le secret professionnel n'est pas pénal mais
contractuel (clauses NDA + obligation de discrétion implicite).
La protection du secret des affaires (art. L. 151-1 et s. C. com.,
transposition de la directive 2016/943) s'applique également.

Mécanismes Cyrenza :

* **Isolation multi-tenant** (PostgreSQL Row-Level Security +
  isolation Weaviate par tenant + chiffrement par tenant at-rest +
  in-transit)
* **Isolation par mission (matter-level)** — au sein du même tenant,
  séparation par client et par engagement
* **Sous-traitants (fournisseurs LLM) liés contractuellement** —
  DPA avec clauses de confidentialité étendues ; interdiction
  expresse de réutilisation des données pour entraînement
* **Logs d'audit immuables** documentant tout accès aux données
  de mission

### 2.3 Indépendance (CAC + EIP + NAS)

Les CAC supervisant des EIP sont soumis à des exigences
d'indépendance renforcées (règlement 537/2014 + livre VIII C. com.
+ code de déontologie CNCC) :

* Liste noire de prestations interdites pour mandant d'audit
* Plafond d'honoraires NAS = 70 % de la moyenne 3 ans des
  honoraires d'audit
* Rotation associé signataire et cabinet
* Comité d'audit interrogé pour pré-approbation NAS

Cyrenza supporte :

* **Classification de l'engagement** (audit légal / NAS / hors
  périmètre) au niveau du dossier
* **Reviewer** signale les outputs qui pourraient déclencher un
  conflit d'indépendance (par exemple : tenue de comptes pour
  mandant d'audit)
* **Information barriers (murailles de Chine)** entre équipes audit
  et équipes conseil du même tenant

---

## 3. Acceptation de mission + conformité du périmètre

### 3.1 Acceptation de mission selon les déontologies

Vérifications obligatoires :

* Compétence + capacité du cabinet
* Indépendance (notamment CAC)
* Vérification absence conflits d'intérêts
* Évaluation du risque LCB-FT (voir section 6)
* Critères AFA pour conseils ≥100 M€ CA

Cyrenza fournit :

* Workflows d'acceptation de mission avec checklist OEC / CNCC /
  RIN-conforme
* Outil de vérification de conflits contre la base clients du
  tenant
* Modèles de lettres de mission avec clauses honoraires conformes
  (barème indicatif OEC + libre négociation pour les autres
  professions)

### 3.2 Lettre de mission

Mentions obligatoires :

* Périmètre de la mission (scope-of-work)
* Honoraires (mode de calcul + taux + débours + TVA)
* Limitation de responsabilité (proportionnée + non-négociable
  pour CAC ; négociable pour conseil pur dans la limite des
  pratiques)
* Clauses de confidentialité et de sécurité informatique

Cyrenza-tool `consulting-engagement-letter-builder` génère des
lettres conformes aux usages OEC + CNCC + recommandations Syntec
Conseil.

### 3.3 Contrôle de la dérive de périmètre (scope creep)

Mécanismes Cyrenza :

* Périmètre stocké de manière structurée dans `engagement_metadata`
* Reviewer signale les outputs qui dépassent le périmètre
  documenté
* Workflow d'avenant pour extensions de périmètre, avec
  consentement du client tracé

---

## 4. Confidentialité + traitement des données client

### 4.1 Trois couches de confidentialité

1. **Secret professionnel pénal** (art. 226-13 C. pén.) — pour
   avocats, experts-comptables, CAC
2. **Secret des affaires** (L. 151-1 et s. C. com.) — pour secrets
   d'affaires des clients : stratégie, données financières, R&D,
   M&A
3. **Protection des données personnelles** (RGPD + LIL) — quand
   données à caractère personnel (conseil RH, customer-analytics,
   dossiers du secteur public)

### 4.2 Loi sur le secret des affaires (2018)

La transposition de la directive 2016/943 exige des **mesures de
protection raisonnables** (art. L. 151-1 C. com.). Les données de
mission dans une plateforme d'IA doivent donc être protégées
techniquement et organisationnellement.

Mesures Cyrenza comme preuve de protection raisonnable :

* Chiffrement at-rest (AES-256) + in-transit (TLS 1.3)
* Isolation tenant au niveau base de données et vector store
* RBAC + ABAC avec moindre privilège
* Logs d'audit de tous les accès (traçabilité forensique)
* Certifications SOC 2 + ISO 27001 comme attestations externes

### 4.3 Cycle de vie des données de mission

* **Collecte** — via Vault (upload, sync connecteurs, conversation) ;
  chaque donnée classifiée (publique / interne / confidentielle /
  hautement-confidentielle)
* **Stockage** — dans le périmètre tenant ; Paris (`eu-west-3`) par
  défaut pour clients français
* **Traitement** — par fournisseurs LLM agréés sous DPA ; pas de
  réutilisation pour entraînement
* **Conservation** — configurable par mission ; standard 10 ans pour
  documentation comptable (art. L. 123-22 C. com. + L. 102 B LPF) ;
  6 ans pour conseil pur ; 5 ans CAC + LCB-FT
* **Suppression** — automatique à expiration ; sur demande client
  plus tôt (art. 17 RGPD)

---

## 5. Lutte contre le blanchiment et le financement du terrorisme (LCB-FT)

### 5.1 Statut d'assujetti

Au titre du Code monétaire et financier livre V (transposition
des directives AML) :

* **Article L. 561-2 6° CMF** — experts-comptables (et leurs
  salariés)
* **Article L. 561-2 13° CMF** — commissaires aux comptes
* **Article L. 561-3 CMF** — avocats (sur certaines missions :
  immobilier, gestion de fonds, comptes, sociétés, fiducie,
  achat-vente d'entreprises)

Autorité : Tracfin (cellule de renseignement financier). Pour les
cabinets de conseil pur (stratégie, IT) : pas d'assujettissement
direct mais obligation indirecte via clients du secteur financier.

### 5.2 Obligations principales

* Identification du client (KYC) et du bénéficiaire effectif —
  L. 561-5 CMF + RBE (registre bénéficiaires effectifs)
* Évaluation du risque LCB-FT — L. 561-4-1 CMF
* Vigilance constante — L. 561-6 CMF
* Mesures renforcées pour PPE et pays à risque — L. 561-10 CMF
* Déclaration de soupçon à Tracfin — L. 561-15 CMF
* Conservation 5 ans — L. 561-12 CMF
* Procédure interne + responsable LCB-FT déclaré — L. 561-32 CMF

### 5.3 Apport Cyrenza

* Agent `consulting-client-onboarding` produit dossier KYC structuré
  avec contrôles standards (PPE, sanctions UE + ONU, bénéficiaires
  effectifs)
* Tagging risque avec piste d'audit
* Reviewer signale les indices d'alerte pour déclaration de
  soupçon — la décision de déclaration à Tracfin reste au
  responsable LCB-FT du cabinet

---

## 6. Anti-corruption et anti-trafic d'influence — Loi Sapin II

### 6.1 Cadre

* **Loi Sapin II (loi 2016-1691)** — programme de conformité
  obligatoire pour entreprises ≥500 salariés et CA ≥100 M€ (article
  17 — 8 piliers obligatoires : code de conduite, dispositif d'alerte,
  cartographie des risques, évaluation tiers, contrôles comptables,
  formation, sanctions disciplinaires, dispositif de contrôle interne)
* **AFA (Agence française anticorruption)** — supervision +
  contrôles ; sanctions jusqu'à 1 M€ (personne morale) +
  injonctions
* **Article 222-37 et s. C. pén.** — corruption active et passive
  d'agent public et privé ; trafic d'influence
* **CJIP (Convention judiciaire d'intérêt public)** — alternative
  procédurale post-loi Sapin II (article 41-1-2 CPP)

### 6.2 Loi sur le devoir de vigilance (2017)

Pour entreprises ≥5 000 salariés en France ou ≥10 000 dans le
monde : plan de vigilance + reporting public couvrant droits
humains + corruption + environnement. Les cabinets de conseil
français peuvent être soit assujettis directement (grandes ESN),
soit sous-traitants soumis aux exigences du donneur d'ordre.

### 6.3 Risques propres au conseil

Les cabinets de conseil sont particulièrement exposés :

* Missions secteur public — risques au stade des appels d'offres
* Missions internationales — violations possibles de législations
  étrangères (FCPA, UK Bribery Act)
* Apporteurs d'affaires + commissions de mise en relation
* Avantages, cadeaux, hospitalités

### 6.4 Soutien Cyrenza

* Modèles de programmes anti-corruption alignés sur les 8 piliers
  Sapin II + recommandations AFA
* Agent `consulting-anti-corruption-due-diligence` pour screening
  tiers (clients, fournisseurs, partenaires)
* Reviewer contrôle les outputs pour formulations suspectes
  (instructions de paiement sans contrepartie, fausses commissions)
* Piste d'audit de toutes les recommandations issues de la mission
  — exploitable forensiquement

---

## 7. Protection des données (RGPD + LIL) pour le conseil

### 7.1 Rôle dans l'architecture RGPD

* Le cabinet de conseil est régulièrement **sous-traitant**
  (article 28 RGPD) pour les données personnelles de ses clients —
  par exemple : données RH lors d'une restructuration RH, dossiers
  clients en customer-analytics, données patients en conseil santé
* En cas de finalité propre (bases de leads, conseil marketing avec
  ciblage propre), le cabinet est **responsable du traitement**
  (article 4-7 RGPD)
* Cyrenza est **sous-traitant ultérieur** ou sous-traitant selon
  la configuration

### 7.2 Risques propres au conseil

* Données RH — vigilance sur catégories de l'article 9 RGPD
  (santé, syndicat, origine ethnique)
* Données clients et profilage — article 22 RGPD pour décisions
  automatisées
* Données du secteur public — articles 31 et s. LIL pour autorités
  publiques + fichiers de souveraineté
* Missions internationales — transferts hors UE (articles 44 et s.
  RGPD ; Schrems II)

### 7.3 Mesures Cyrenza

* DPA conforme article 28 RGPD comme standard
* TIA + clauses contractuelles types UE + mesures techniques
  supplémentaires pour fournisseurs LLM US
* Modèles d'AIPD (PIA / DPIA) pour traitements à haut risque
* Pseudonymisation + minimisation par défaut

---

## 8. Gouvernance IA pour le conseil

### 8.1 Aspects déontologiques

Aucune déontologie française (avocats, OEC, CNCC, Syntec Conseil)
n'interdit l'usage de l'IA. Les principes restent inchangés :

* Évaluation professionnelle indépendante de l'output IA
* Pas de reprise de résultats IA sans contrôle
* Secret professionnel + protection des données dans l'usage IA
* Facturation — gains d'efficacité IA transparents pour le client

Communications professionnelles 2024-2026 (CNB pour avocats, OEC,
CNCC, Syntec Conseil) sur l'IA :

* IA comme outil, pas comme exercice professionnel
* Responsabilité conservée par le professionnel
* Information du client sur l'usage IA recommandée, parfois
  attendue par les déontologies

### 8.2 RIA / AI Act (UE 2024/1689) pour le conseil

Les cabinets de conseil sont en règle générale **déployeurs**
(article 26 RIA). Classification haut risque possible pour :

* Conseil RH avec screening de candidats (annexe III §4)
* Conseil scoring crédit pour banques (annexe III §5(b))
* Conseil secteur public sur évaluation d'aides sociales (annexe III
  §5(a))
* Conseil éducation avec décisions d'admission (annexe III §3)

Obligations déployeur :

* Analyse d'impact des droits fondamentaux (FRIA, article 27)
* Surveillance humaine (article 14 + 26)
* Documentation des incidents graves (article 73)
* Marquage envers les personnes (article 50 pour contenus
  synthétiques)

Cyrenza supporte :

* Classification du risque par mission
* Reviewers + marqueurs de provenance comme couche d'explicabilité
* Modèles FRIA adaptés au droit français
* Documentation d'incident dans `incident_log`

### 8.3 CNIL — recommandations IA

La CNIL a publié des recommandations spécifiques IA (2023-2025) :

* Base légale et finalité
* Information des personnes
* Exercice des droits (accès, rectification, opposition)
* Sécurité (pseudonymisation, minimisation)

Cyrenza intègre ces principes par défaut.

---

## 9. Résidence des données + hébergement

### 9.1 Régions disponibles

* **Paris** — `eu-west-3` (par défaut clients français ;
  particulièrement pertinent pour le secteur public)
* **Francfort** — `eu-central-1` (option)
* **Dublin** — `eu-west-1` (option)
* **Paris + région backup** — option haute disponibilité

### 9.2 Limitations transfrontières

Par défaut, aucun transfert hors UE. Options :

* **Délégation à fournisseur certifié US-FedRAMP** pour cas d'usage
  spécifiques (avec opt-in tenant)
* **Opt-in tenant via `cross_border_inference_consent`** pour
  inférence IA chez fournisseurs internationaux
* Conformité Schrems II complète (TIA réalisé ; CCT + mesures
  techniques supplémentaires)

### 9.3 SecNumCloud (ANSSI) — secteur public sensible

Pour les missions secteur public sensibles (administrations
centrales, OIV, OSE) :

* Hébergement SecNumCloud-qualifié comme exigence d'appel d'offres
* Cyrenza évalue l'éligibilité SecNumCloud (cible 2027) et
  dispose en attendant de partenariats avec hébergeurs SecNumCloud-
  qualifiés
* Documentation de conformité aux référentiels ANSSI (PSSIE,
  RGS, II 901)

---

## 10. Certifications + audits

* **SOC 2 Type II** — audit annuel ; rapport disponible sous NDA
* **ISO 27001:2022** — en vigueur
* **ISO 27018:2019** — en vigueur (protection des données
  personnelles dans le cloud)
* **HDS (Hébergeur de données de santé)** — pour missions conseil
  santé ; conformité HDS via partenaire hébergeur certifié
* **SecNumCloud** — engagement de qualification ; cible 2027 (critique
  pour conseil secteur public sensible)
* **ISO 42001:2023** (système de management de l'IA) — cible 2027
* **Mapping SOC 2 vers référentiels ANSSI** disponible

---

## 11. Stipulations contractuelles

Dans le Master Service Agreement (MSA) pour cabinets français de
conseil :

1. **DPA (Data Processing Agreement) conforme article 28 RGPD**
   avec clauses de confidentialité étendues couvrant le secret
   professionnel pénal (art. 226-13 C. pén.) — fournisseurs LLM
   liés contractuellement
2. **Confidentialité** avec mesures conformes au secret des
   affaires (L. 151-1 C. com.)
3. **Droits d'audit** — annuels par le client + ad hoc pour motif
   légitime + droits d'audit additionnels pour autorités de tutelle
   (OEC, CNCC, Ordre des avocats) sur demande
4. **Localisation des données** — Paris par défaut ;
   contractuellement opposable
5. **Notification de sous-traitants** — information préalable de
   tout nouveau fournisseur LLM ; droit d'opposition
6. **Droits de résiliation** + **portabilité des données** +
   **restitution** dans formats standards (DOCX, XLSX, PDF, JSON,
   CSV)
7. **Limitation de responsabilité** — proportionnée et négociable
   selon la déontologie applicable ; CAC sur missions légales :
   pas de limitation pour faute disciplinaire ; conseil pur :
   plafond contractuel à 12 mois d'honoraires sauf manquement
   grave et fuite de données
8. **Assurance** — RC professionnelle + Cyber + fuites de données
   à plafonds conformes au marché
9. **Réversibilité** — 30 jours de conservation post-restitution
   puis suppression certifiée

---

## 12. Liste de vérification pour avocat externe

| # | Point | Statut |
|---|---|---|
| 1 | Exactitude des renvois loi 1971 / ord. 1945 / livre VIII C. com. | À vérifier |
| 2 | Cohérence avec les RIN avocats / déontologie OEC / déontologie CNCC à jour | À vérifier |
| 3 | Traitement du secret professionnel pénal art. 226-13 C. pén. pour sous-traitants LLM | À vérifier |
| 4 | Mécanismes d'indépendance pour CAC, notamment EIP + NAS | À vérifier |
| 5 | Périmètre du droit (loi 1971) — garde-fous Cyrenza pour cabinets non-juristes | À vérifier |
| 6 | Exactitude des seuils LCB-FT + délais de conservation | À vérifier |
| 7 | Conformité Sapin II 8 piliers + recommandations AFA dans les workflows anti-corruption | À vérifier |
| 8 | Conformité loi vigilance 2017 (≥5 000 salariés FR / ≥10 000 monde) | À vérifier |
| 9 | Clarté des rôles RGPD (sous-traitant vs responsable selon mission) | À vérifier |
| 10 | Classification haut risque RIA (RH / scoring / secteur public / éducation) | À vérifier |
| 11 | Conformité L. 151-1 et s. C. com. (secret des affaires) des mesures de protection | À vérifier |
| 12 | Exigences commande publique pour missions secteur public sensible | À vérifier |
| 13 | Conformité des certifications (cible SecNumCloud + HDS + ISO 42001) | À vérifier |
| 14 | Validation des stipulations MSA (limitation de responsabilité, assurance) | À vérifier |
| 15 | Protection transferts transfrontières (notamment FR-US pour fournisseurs LLM US) | À vérifier |

---

## 13. Annexes

### Annexe A — Glossaire

* **OEC** — Ordre des experts-comptables
* **CNCC** — Compagnie nationale des commissaires aux comptes
* **CNB** — Conseil national des barreaux
* **CAC** — Commissaire aux comptes
* **EIP** — Entité d'intérêt public
* **NAS** — Non-Audit Services
* **AFA** — Agence française anticorruption
* **CJIP** — Convention judiciaire d'intérêt public
* **AMF** — Autorité des marchés financiers
* **ACPR** — Autorité de contrôle prudentiel et de résolution
* **CNIL** — Commission nationale de l'informatique et des
  libertés
* **ANSSI** — Agence nationale de la sécurité des systèmes
  d'information
* **HDS** — Hébergeur de données de santé
* **OIV** — Opérateur d'importance vitale
* **OSE** — Opérateur de services essentiels
* **PSSIE** — Politique de sécurité des systèmes d'information de
  l'État
* **RGS** — Référentiel général de sécurité
* **PPE** — Personne politiquement exposée
* **RBE** — Registre des bénéficiaires effectifs
* **DPA** — Data Processing Agreement
* **TIA** — Transfer Impact Assessment
* **AIPD** — Analyse d'impact relative à la protection des données
  (DPIA / PIA)
* **FRIA** — Fundamental Rights Impact Assessment

### Annexe B — Coordonnées

* **DPO Cyrenza** — communiqué dans le DPA
* **Équipe sécurité Cyrenza** — communiqué dans le contrat-cadre
* **Procédure d'urgence (incident de sécurité)** — hotline 24/7
  communiquée dans le DPA

---

## English Summary

This document is the French Consulting compliance narrative for
Cyrenza, the AI platform serving French consulting service
providers — strategy and management consultancies (MBB-style and
specialised boutiques); chartered accountancy firms registered with
the OEC; statutory audit firms registered with the CNCC; law firms
with consulting practice; HR consultancies; IT services companies
(ESN); and public-sector consultancies.

**Frameworks addressed:**

1. **Reserved-practice perimeters (UPL equivalents)** — Law of
   31 December 1971 (legal-services reserved practice for licensed
   professions: lawyers, notaries, chartered accountants in
   ancillary scope, etc.); Ordinance 1945 (chartered-accountant
   reserved practice for bookkeeping / supervision / presentation /
   centralisation of accounts); Book VIII C. com. (statutory audit
   reserved practice for CAC); criminal sanctions for unlicensed
   practice (1 year + EUR 15 000)
2. **Confidentiality** — art. 226-13 C. pén. criminal-law
   confidentiality for lawyers, chartered accountants and statutory
   auditors (LLM providers contractually bound); trade-secret
   regime (L. 151-1 et s. C. com., transposing 2016/943)
3. **AML / CFT** — Code monétaire et financier book V; chartered
   accountants and auditors directly subject; lawyers subject for
   specific mandates (real estate, fund management, accounts,
   companies, fiducie, business sales); Tracfin reporting; 5-year
   retention
4. **Anti-corruption** — Sapin II Law 2016-1691 (mandatory
   compliance programme for companies ≥500 employees AND ≥EUR 100m
   turnover; AFA supervision); duty-of-vigilance Law 2017-399
   (≥5 000 employees in France / ≥10 000 worldwide); CJIP procedural
   alternative; particularly acute for consultancies with
   public-sector mandates and international engagements
5. **Data protection** — RGPD + LIL; consultancies typically act
   as processor for client personal data; controller status when
   running their own targeting / lead databases; CNIL AI guidance
6. **AI Act compliance** — high-risk classification possible for
   HR-screening consulting (Annex III §4), credit-scoring on behalf
   of banks (Annex III §5(b)), welfare-assessment consulting for
   public sector (Annex III §5(a)), education-admission consulting
   (Annex III §3); FRIA + human oversight + serious-incident
   documentation required for deployers
7. **Public-sector procurement** — SecNumCloud / HDS / ANSSI
   reference frameworks (PSSIE, RGS, II 901) for sensitive
   public-sector mandates
8. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO 27018:2019;
   HDS via certified partner (health-sector consulting); SecNumCloud
   target 2027 (sensitive public-sector consulting); ISO 42001:2023
   AI management system target 2027

**France-specific notes:**

* Three reserved-practice frameworks bite at once: legal services
  (Law 1971), chartered accountancy (Ord. 1945) and statutory
  audit (Book VIII C. com.). Consultancies without in-house
  lawyers / chartered accountants / auditors must structure work
  to stay outside these reserves; Cyrenza guardrails flag outputs
  approaching these boundaries
* Art. 226-13 C. pén. criminal confidentiality drives a stricter
  contractual posture than RGPD alone — LLM providers bound by
  enhanced confidentiality clauses
* Sapin II compliance programme (8 pillars) is the French
  anti-corruption instrument; consulting on third-party screening
  and compliance programmes must be auditable + AFA-aligned
* Duty-of-vigilance plan obligation impacts large French
  consultancies (≥5 000 employees) directly and serves as
  contractual demand from large client groups for smaller
  consultancies in the supply chain
* Paris (`eu-west-3`) is default region; sensitive public-sector
  consulting requires SecNumCloud pathway; health-sector consulting
  requires HDS pathway

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Matter-level isolation + Information Barriers (Chinese walls)
  for conflict management — critical for audit / advisory split
  inside accountancy + audit firms
* Default hosting in `eu-west-3` (Paris); EU-only by default
* Foundation model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to
  source

**Contractual representations:**

* DPA under Art. 28 RGPD + criminal-confidentiality clause
  (art. 226-13 C. pén.) for LLM providers
* Hosting commitment in chosen region; no transfer outside EU
  without explicit opt-in
* No reuse of tenant data for training (foundation models OR
  Cyrenza)
* Annual client right-to-audit + ad-hoc audit rights + audit access
  for OEC / CNCC / Ordre des avocats supervisory bodies on request
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees for pure consulting; no
  cap for disciplinary fault for CAC on statutory mandates;
  uncapped for breach of professional confidentiality + personal
  data breaches

**Status:** DRAFT — outside French regulated-professions counsel
review pending. Verification checklist (15 items) provided in
section 12.

**Date:** May 2026
