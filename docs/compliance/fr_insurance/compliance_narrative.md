# Cyrenza — Conformité pour les entreprises d'assurance françaises

**Statut :** PROJET (à valider par avocat français spécialisé en droit
des assurances / Code des assurances / Solvabilité II + RGPD avant
diffusion aux clients)
**Date :** mai 2026
**Périmètre :** Conformité de la plateforme Cyrenza pour les
entreprises d'assurance françaises sous supervision de l'ACPR —
assureurs IARD (composites + spécialisés), assureurs vie, organismes
complémentaires d'assurance maladie, réassureurs, mutuelles, IPC
(institutions de prévoyance), courtiers et agents généraux d'assurance
**Public cible :** RSSI / DPO / Direction générale / Responsable
conformité du cabinet client ; juriste interne évaluant les solutions
d'IA ; commissaire aux comptes externe ; auditeur ACPR

---

## 1. Résumé exécutif

Le présent document décrit la position de conformité de Cyrenza au
regard des exigences réglementaires et professionnelles applicables
aux entreprises d'assurance françaises lorsqu'elles utilisent une
plateforme d'IA pour la production de leurs livrables d'assurance.

Cyrenza propose une plateforme SaaS d'IA générative avec
spécialisation sectorielle (juridique, finance, assurance, immobilier
commercial, immobilier résidentiel, conseil, marketing, exploitation
opérationnelle) comportant plus de 187 agents spécialisés.

**Cadres réglementaires et professionnels de référence :**

1. **Code des assurances (Livres I à V)** — droit français des
   contrats d'assurance et de la supervision des entreprises
   d'assurance
2. **Code de la mutualité** — régime des mutuelles relevant du
   Livre II
3. **Code de la sécurité sociale** — régime des institutions de
   prévoyance (IPC)
4. **Loi Hamon 2014** — droit de résiliation après un an pour
   l'auto, la multirisque habitation et la complémentaire santé
5. **Loi Lemoine 2022** — droit de résiliation à tout moment de
   l'assurance emprunteur
6. **Règlement délégué (UE) 2015/35 (Solvabilité II)** — directement
   applicable
7. **Directive sur la distribution d'assurances (DDA — Directive
   (UE) 2016/97)** — transposée via le Code des assurances et
   le Code monétaire et financier
8. **Code monétaire et financier** — pour les volets LCB-FT
   applicables aux assureurs
9. **RGPD + Loi Informatique et Libertés modifiée** — voir le pack
   FR Legal Compliance
10. **Règlement (UE) 2024/1689 (Règlement sur l'IA)** — voir FR
    Legal + Annexe III §5(c) HAUT RISQUE pour la tarification et
    l'évaluation des risques en assurance vie et santé
11. **DORA (Règlement (UE) 2022/2554)** — applicable depuis le
    17 janvier 2025
12. **FFA (Fédération Française de l'Assurance)** — fédération
    professionnelle ; clauses-types et bonnes pratiques

---

## 2. Cadre prudentiel et de supervision (ACPR + Code des assurances
+ Solvabilité II)

### 2.1 Supervision ACPR

L'**ACPR (Autorité de contrôle prudentiel et de résolution)** est
l'autorité de tutelle des entreprises d'assurance françaises.
Adossée à la Banque de France et présidée par son Gouverneur, elle
exerce une supervision conjointe pour le secteur bancaire et le
secteur des assurances.

Périmètre de la supervision ACPR pour le secteur assurantiel :

* Entreprises d'assurance vie et IARD (régies par le Code des
  assurances — Livre III)
* Mutuelles santé et IARD (régies par le Code de la mutualité)
* Institutions de prévoyance (régies par le Code de la sécurité
  sociale)
* Réassureurs
* Sociétés de groupe d'assurance et holdings
* Intermédiaires d'assurance (en coordination avec l'ORIAS)

L'ACPR exerce une mission de protection de la clientèle (volet
conduct) en complément de la mission prudentielle.

### 2.2 Implémentation de Solvabilité II en France

La directive Solvabilité II est transposée en droit français via
le Code des assurances Livre III, en vigueur depuis le 1er janvier
2016.

**Architecture à 3 piliers :**

* **Pilier 1 — Exigences quantitatives** — Capital de solvabilité
  requis (SCR) + Capital minimum requis (MCR) ; provisions techniques
  Best-Estimate (BEL) + Marge de risque (RM) ; classement en niveaux
  des fonds propres (Tier 1 / 2 / 3)
* **Pilier 2 — Gouvernance + ORSA** — évaluation interne des risques
  et de la solvabilité (Own Risk and Solvency Assessment) ; fonctions
  clés (gestion des risques, conformité, audit interne, fonction
  actuarielle)
* **Pilier 3 — Information** — SFCR (Solvency and Financial Condition
  Report — rapport sur la solvabilité et la situation financière) ;
  RSR (Regular Supervisory Report — rapport régulier au superviseur) ;
  QRTs (états quantitatifs annuels et trimestriels)

**Modèle interne vs. formule standard :**
Les entreprises d'assurance peuvent solliciter l'agrément ACPR pour
un modèle interne de calcul du SCR à la place de la formule standard
(coûteux mais plus sensible au risque de l'entreprise).

**Réforme actuelle — Réforme Solvabilité II 2024-2026 :**
La réforme européenne (applicable 2026/2027) introduit :
* Réduction de la marge de risque
* Ajustements au Volatility Adjustment et Matching Adjustment
* Renforcement du principe de proportionnalité pour les petits et
  moyens assureurs

### 2.3 Impact sur le déploiement de Cyrenza

Cyrenza est conçue comme une plateforme d'IA d'aide à la production
des livrables professionnels par les entreprises d'assurance, sans
se substituer à leur responsabilité réglementaire ou professionnelle.

**Considérations prudentielles essentielles :**

1. **Externalisation au sens des articles L.354-3 et R.354-7
   du Code des assurances** — l'utilisation de Cyrenza peut être
   qualifiée d'externalisation d'une fonction critique ou
   importante. Notice ACPR sur l'externalisation (en application
   des Orientations EIOPA sur l'externalisation aux fournisseurs
   de services de cloud computing) — directement pertinente.
   * Évaluation requise : l'utilisation de Cyrenza constitue-t-elle
     une « externalisation d'une fonction critique ou importante »
     (déclenchant la notification ACPR + droits d'audit) ?
   * Cyrenza fournit un DPA standard et des clauses contractuelles
     conformes aux exigences ACPR + Orientations EIOPA

2. **Registre des externalisations** — conformément aux exigences
   prudentielles, les externalisations critiques doivent être
   documentées dans un registre central. Cyrenza fournit un modèle
   d'inscription au registre.

3. **Notice ACPR sur la gouvernance des systèmes d'information** —
   exigences pertinentes en matière de gouvernance IT pour les
   assureurs :
   * Stratégie SI et gouvernance SI
   * Sécurité de l'information
   * Gestion et qualité des données
   * Développement applicatif
   * Exploitation IT et continuité d'activité
   * Externalisations (en particulier le cloud)

4. **Conformité DORA (depuis janvier 2025)** — DORA s'applique aux
   entreprises d'assurance dépassant 500 M€ de primes ainsi qu'aux
   intermédiaires au-dessus de seuils définis. Les DPA Cyrenza
   intègrent les clauses contractuelles DORA (article 30 DORA pour
   prestataires tiers TIC, notification de sous-traitants, droits
   d'audit, droit de sortie).

5. **Secret professionnel et confidentialité (article L.520-2
   du Code des assurances + obligations déontologiques des
   intermédiaires)** — les entreprises d'assurance et leurs
   intermédiaires sont soumis à des obligations de confidentialité
   à l'égard des assurés et des informations sur les risques.
   Les mécanismes Cyrenza soutiennent le respect de cette obligation.

### 2.4 Attentes ACPR concernant l'IA dans l'assurance

* **ACPR — Document de discussion sur l'intelligence artificielle
  dans le secteur financier (juin 2020, mises à jour)** — principes
  de référence pour les usages d'IA dans l'assurance
* **EIOPA — Lignes directrices sur la gouvernance de l'IA dans
  l'assurance** — en cours d'élaboration ; consultation ouverte
* **Position FFA sur l'IA** — engagement professionnel et bonnes
  pratiques sectorielles

Cyrenza apporte :
* **Gestion du risque modèle** — marqueurs de provenance (PROV),
  agents de relecture (Reviewer), indicateurs de confiance, journaux
  d'audit
* **Explicabilité** — toutes les affirmations sont rattachées à
  leurs sources ; critique pour les usages assurantiels comme la
  souscription et l'évaluation de sinistres
* **Supervision humaine** — aucune décision entièrement automatisée
  sur les prestations d'assurance ou sur les décisions de
  souscription sans validation actuarielle

---

## 3. Code des assurances — Droit du contrat d'assurance

### 3.1 Architecture du Livre I — dispositions générales

Le Livre I du Code des assurances (articles L.111-1 et suivants)
contient le droit commun du contrat d'assurance applicable à tous
les contrats régis par le Code, sous réserve des dispositions
sectorielles propres à certaines branches.

**Articles essentiels :**

* **Art. L.112-1 C. ass. — formation du contrat** — toute personne
  qui demande la souscription d'un contrat d'assurance doit recevoir
  une note d'information précisant les garanties, exclusions,
  obligations
* **Art. L.113-2 C. ass. — déclaration du risque + déclaration des
  sinistres** — obligation de l'assuré ; pour la déclaration du
  risque, l'assureur doit poser des questions précises (jurisprudence
  Cass. 2e civ., 7 février 2014)
* **Art. L.113-8 C. ass. — fausse déclaration intentionnelle** —
  nullité du contrat ; primes acquises à l'assureur à titre de
  dommages-intérêts
* **Art. L.113-9 C. ass. — fausse déclaration non intentionnelle** —
  règle proportionnelle de prime (réduction proportionnelle de
  l'indemnité)
* **Art. L.113-12 C. ass. — durée et résiliation** — droit de
  résiliation à l'échéance annuelle ; règles modifiées par la
  Loi Hamon 2014 et la Loi Lemoine 2022
* **Art. L.113-15 C. ass. — résiliation après sinistre** — droit
  de résiliation par l'assureur après sinistre encadré

### 3.2 Prescription biennale — art. L.114-1 C. ass.

**Particularité française distinctive :**

L'article L.114-1 du Code des assurances prévoit une **prescription
biennale (2 ans)** pour toutes les actions dérivant du contrat
d'assurance. Cette prescription est nettement plus courte que la
prescription civile de droit commun (5 ans en application de
l'article 2224 du Code civil).

* Délai de 2 ans à compter de l'événement qui y donne naissance
* Computation distincte selon la nature de l'action (paiement des
  primes par l'assureur, action en garantie par l'assuré, etc.)
* Interruption de prescription : règles spécifiques (art. L.114-2)
* Causes de suspension : article 2233 du Code civil (causes de
  droit commun)
* Sanction du non-respect : forclusion stricte ; perte du droit
  d'action

**Jurisprudence importante :**
* Cass. 2e civ., 9 mai 2024 — application stricte du délai
* Cass. 2e civ., 18 janvier 2018 (Pacifica, n° 17-10.547) —
  application de la déchéance pour fausse déclaration
* QPC sur la conformité de l'art. L.114-1 à la Constitution —
  conforme

L'agent reviewer Cyrenza vérifie systématiquement la conformité
au délai de prescription biennale dans les livrables relatifs à la
gestion des sinistres.

### 3.3 Impact sur Cyrenza

Pour la production de livrables relatifs à des contrats d'assurance
français, Cyrenza prend en compte :
* L'agent reviewer `system-reviewer-insurance` (avec contrôles
  spécifiques FR) vérifie la mention systématique de la prescription
  biennale
* Les modèles de courriers pour assurés tiennent compte des
  spécificités du droit français
* Les notes d'information sont générées en français pour les
  consommateurs français

---

## 4. Solvabilité II — Surcouche nationale française

### 4.1 Architecture spécifique

La transposition de Solvabilité II via le Code des assurances Livre
III intègre certaines spécificités françaises :

* **Régimes parallèles** — Code des assurances pour les sociétés
  d'assurance, Code de la mutualité pour les mutuelles, Code de
  la sécurité sociale pour les institutions de prévoyance
* **Convergence prudentielle** — L'ACPR applique un standard
  prudentiel commun aux trois familles (sous réserve des
  particularités propres à chacune)
* **Article L.354-3 C. ass.** — externalisation et registre des
  externalisations
* **Art. L.354-2-1 C. ass.** — politiques écrites en matière de
  gouvernance et de risques

### 4.2 Notices et recommandations ACPR

* **Notice ACPR sur la mise en œuvre de Solvabilité II**
* **Recommandation 2017-R-01 sur l'usage des médias sociaux dans
  la commercialisation**
* **Recommandation 2020-R-01 sur la prise en compte des risques
  climatiques** — pertinente pour la gestion du risque par les
  assureurs
* **Notices sur les modèles internes** — exigences techniques
  ACPR pour l'agrément des modèles internes

---

## 5. Droit du contrat d'assurance — Spécificités

### 5.1 Loi Hamon 2014 — Réforme consumériste

La **Loi n° 2014-344 du 17 mars 2014 (Loi Hamon)** a introduit un
droit de résiliation à tout moment après un an pour :
* Contrats d'assurance auto (art. L.113-15-2 C. ass.)
* Contrats multirisques habitation pour les particuliers
  (art. L.113-15-2 C. ass.)
* Contrats d'assurance complémentaire santé en complément d'autres
  produits (loi Châtel + Hamon combinées)

Procédure : l'assuré peut résilier à tout moment après l'échéance
de la première année ; le nouvel assureur prend en charge les
formalités.

### 5.2 Loi Lemoine 2022 — Assurance emprunteur

La **Loi n° 2022-270 du 28 février 2022 (Loi Lemoine)** a généralisé
le droit de résiliation à tout moment de l'assurance emprunteur
souscrite pour garantir un crédit immobilier. Réforme majeure :
* Suppression du questionnaire médical pour les prêts ≤ 200 000 €
  remboursés avant 60 ans
* Renforcement du droit à l'oubli pour les anciens malades
* Résiliation infra-annuelle systématique

Cyrenza prend en compte ces réformes lors de la production de
documents relatifs à l'assurance emprunteur.

### 5.3 Mutuelles et institutions de prévoyance — Régimes spécifiques

Les **mutuelles (Code de la mutualité)** et les **institutions de
prévoyance (Code de la sécurité sociale)** présentent des
particularités :

* Statut non-lucratif (mutuelles) ou paritaire (IPC)
* Gouvernance spécifique (assemblée générale élective pour les
  mutuelles ; conseil paritaire pour les IPC)
* Régime fiscal et social distinct
* Forte présence dans le marché santé et prévoyance français

L'agent reviewer Cyrenza distingue les régimes applicables selon
la nature de l'organisme.

---

## 6. Gestion des sinistres et conduct

### 6.1 Délais et obligations de gestion

Le Code des assurances ne prévoit pas de délais de paiement uniformes
analogues à ceux du droit anglo-saxon. Le cadre français combine :

* **Art. L.211-9 C. ass.** — assurance auto : délai de 3 mois pour
  l'offre d'indemnisation après dommages corporels (loi Badinter)
* **Art. L.211-13 C. ass.** — pénalités de retard pour l'assureur
  auto en cas de non-respect (intérêts au double du taux légal)
* **Art. R.211-30 et suivants C. ass.** — règles applicables à
  l'indemnisation auto
* **Délais contractuels** — fixés par les conditions générales,
  sous contrôle de l'ACPR (conduct supervisor)
* **Art. 1344 et suivants Code civil** — mise en demeure et intérêts
  moratoires de droit commun

### 6.2 Médiateur de l'Assurance

Le **Médiateur de l'Assurance** (créé en 1993, intégré au dispositif
français de médiation de la consommation) est l'instance d'ADR
(Alternative Dispute Resolution) pour les litiges entre assurés
particuliers et entreprises d'assurance.

* Saisine gratuite par l'assuré
* Avis non-contraignant pour l'assureur (mais quasi-systématiquement
  suivi par bonne pratique sectorielle)
* Statistiques publiées chaque année dans le rapport annuel
* Médiateur professionnel — nommé pour son indépendance

### 6.3 Sanctions ACPR pour défaillances de gestion

L'ACPR exerce un pouvoir de sanction administrative pour les
manquements aux obligations de conduct :
* Avertissement, blâme, sanctions pécuniaires (jusqu'à 100 M€ ou
  10 % du CA pour les entreprises)
* Publication des décisions sur le site ACPR (dossier disciplinaire)
* Notice ACPR 2018-N-04 sur les obligations conduct des assureurs

### 6.4 Cyrenza et la gestion des sinistres

Cyrenza soutient la conformité des workflows de gestion :
* L'agent reviewer vérifie le respect des délais légaux (art.
  L.211-9 pour l'auto, prescription biennale L.114-1)
* Les modèles de courriers de refus tiennent compte des obligations
  de motivation et des pratiques de loyauté contractuelle
* Les journaux d'audit documentent l'historique de gestion des
  sinistres

---

## 7. LCB-FT pour le secteur de l'assurance

### 7.1 Champ d'application

Les entreprises d'assurance sont **personnes assujetties** aux
obligations LCB-FT en application des **articles L.561-2 et
suivants du Code monétaire et financier** pour :
* Contrats d'assurance vie présentant un élément d'épargne
* Contrats de capitalisation
* PERP, PER et autres contrats de retraite
* Certains contrats d'assurance dommages spécifiques

Les assureurs IARD (uniquement dommages aux biens et responsabilité)
ne sont en règle générale pas assujettis.

### 7.2 Obligations de vigilance

* Identification des cocontractants (KYC)
* Approche par les risques (cartographie)
* Vigilance renforcée pour les opérations à risque
* Obligation de déclaration de soupçon à TRACFIN
* Conservation des données et documents pendant 5 ans

### 7.3 Contribution Cyrenza

Cyrenza soutient la conformité LCB-FT des assureurs via des workflows
KYC structurés, l'évaluation des risques et le filtrage des sanctions.
La déclaration de soupçon reste de la responsabilité du correspondant
TRACFIN désigné de l'assureur.

### 7.4 Conservation

Conformément à l'article L.561-12 CMF : 5 ans de conservation des
documents KYC après la fin de la relation d'affaires.

---

## 8. Règlement sur l'IA — Spécificités du secteur de l'assurance

### 8.1 Application aux entreprises d'assurance

Le Règlement (UE) 2024/1689 sur l'IA — selon le périmètre concerné :

* **Application à haut risque (Annexe III §5(c))** — systèmes d'IA
  utilisés pour l'évaluation des risques et la tarification en
  assurance vie et santé : **HAUT RISQUE**
* Les usages en assurance dommages (tarification IARD) ne sont en
  règle générale pas classés à haut risque (sauf s'ils s'étendent
  à la tarification santé)

Pour le déploiement de Cyrenza dans le secteur de l'assurance :
* **Cyrenza est intégrateur GPAI (art. 25)** — pas de qualification
  haut risque propre
* **Le déployeur (entreprise d'assurance utilisatrice) de Cyrenza**
  pour la tarification vie/santé peut être qualifié de déployeur
  d'un système à haut risque — obligations supplémentaires :
  * Analyse d'impact sur les droits fondamentaux (FRIA, art. 27)
  * Supervision humaine (art. 14)
  * Documentation des incidents graves (art. 73)
  * Validation actuarielle des modèles

### 8.2 ACPR comme autorité nationale du Règlement IA pour
l'assurance

* L'ACPR coordonne avec les autres autorités françaises
  compétentes (DGCCRF, CNIL, etc.)
* Les attentes spécifiques ACPR sont développées via des notices
  et consultations (en cohérence avec les exigences existantes
  Solvabilité II)

---

## 9. Résidence des données et hébergement

### 9.1 Régions disponibles pour les assureurs français

* **Paris** — `eu-west-3` (option par défaut pour les clients
  français)
* **Francfort** — `eu-central-1` (option)
* **Dublin** — `eu-west-1` (option)

### 9.2 Transfert de données hors UE

Par défaut, aucun transfert de données hors UE. Opt-in tenant
possible pour l'inférence IA chez des fournisseurs de modèles
internationaux. Conformité Schrems II complète.

### 9.3 Catégories de données spécifiques à l'assurance

Les entreprises d'assurance traitent des catégories particulières
de données à caractère personnel (article 9 RGPD) :
* Données de santé (vie, santé, prévoyance, complémentaire)
* Données génétiques / biométriques (rare en France)
* Condamnations pénales (évaluation des risques)

Les clients Cyrenza doivent s'assurer des bases légales appropriées
(article 9 RGPD, secret professionnel des assurances, autorisation
CNIL le cas échéant).

---

## 10. Certifications et audits

* **SOC 2 Type II** — audit annuel ; rapport disponible sous NDA
* **ISO 27001:2022** — en vigueur
* **ISO 27018:2019** — en vigueur
* **HDS (Hébergeur de Données de Santé)** — en cours d'évaluation ;
  cible Q4 2026 (critique pour les assureurs santé / prévoyance
  + mutuelles)
* **SecNumCloud (ANSSI)** — en évaluation pour qualification (à
  considérer si données sensibles d'assureurs critiques)
* **Conformité DORA** (Règlement (UE) 2022/2554, depuis janvier
  2025)
* **Conformité aux Orientations EIOPA sur l'externalisation au
  cloud** — documentée

---

## 11. Dispositions contractuelles

Dans le Master Service Agreement (MSA) pour les assureurs français :

1. **Contrat d'externalisation au sens des art. L.354-3 et R.354-7
   C. ass.** — si l'usage de Cyrenza constitue une externalisation
   d'une fonction critique ou importante :
   * Soutien à la notification ACPR
   * Droits d'audit ACPR
   * Notification des sous-traitants
   * Procédures d'escalade et de continuité
2. **Droits d'audit** — annuel par le client + ad-hoc en cas
   d'événement justificatif
3. **Localisation des données** — Paris par défaut ; engagement
   contractuel
4. **Clauses contractuelles conformes DORA** (pour les assureurs
   soumis à DORA)
5. **Droits de résiliation** + **Portabilité des données** +
   **Restitution**
6. **Assurance** — RC professionnelle + cyber + violations de
   données avec plafonds adaptés au marché

---

## 12. Liste de vérification pour avocat externe spécialisé en
assurance

| # | Point de vérification | Statut |
|---|---|---|
| 1 | Exactitude des références au Code des assurances | À vérifier |
| 2 | Conformité au délai de prescription biennale (art. L.114-1 C. ass.) | À vérifier |
| 3 | Cohérence avec les notices ACPR sur l'externalisation et Orientations EIOPA | À vérifier |
| 4 | Pertinence des dispositions du contrat d'externalisation (art. L.354-3 C. ass.) | À vérifier |
| 5 | Conformité contractuelle DORA (depuis janvier 2025 ; selon taille de l'assureur) | À vérifier |
| 6 | Exactitude des seuils LCB-FT pour les assureurs (art. L.561-2 CMF) | À vérifier |
| 7 | Pertinence de la conformité au Règlement IA (qualification haut risque Annexe III §5(c)) | À vérifier |
| 8 | Cohérence avec les positions ACPR sur l'IA et les futures Lignes directrices EIOPA | À vérifier |
| 9 | Pertinence des dispositions de confidentialité (secret professionnel L.520-2 C. ass.) | À vérifier |
| 10 | Prise en compte des Lois Hamon 2014 + Lemoine 2022 dans les modèles applicables | À vérifier |
| 11 | Conformité des certifications (HDS + SecNumCloud cibles) | À vérifier |
| 12 | Validation des dispositions contractuelles MSA | À vérifier |
| 13 | Pertinence des procédures de réversibilité (30 jours suppression) | À vérifier |
| 14 | Protection des transferts transfrontaliers vers fournisseurs de modèles US | À vérifier |
| 15 | Adéquation du traitement des données de santé (art. 9 RGPD + secret + HDS) | À vérifier |

---

## 13. Annexes

### Annexe A — Glossaire

* **ACPR** — Autorité de contrôle prudentiel et de résolution
* **Code des assurances** — Code des assurances français (Livres I-V)
* **Code de la mutualité** — droit des mutuelles
* **CMF** — Code monétaire et financier
* **EIOPA** — European Insurance and Occupational Pensions Authority
* **DORA** — Digital Operational Resilience Act (Règlement (UE)
  2022/2554)
* **FFA** — Fédération Française de l'Assurance
* **DDA** — Directive sur la Distribution d'Assurances ; transposée
  en droit français
* **TRACFIN** — Traitement du renseignement et action contre les
  circuits financiers clandestins
* **ORIAS** — Organisme pour le registre unique des intermédiaires
  en assurance, banque et finance
* **IPC** — Institutions de Prévoyance
* **DPO** — Délégué à la Protection des Données
* **DPA** — Data Processing Agreement / Contrat de sous-traitance
  des données
* **TIA** — Transfer Impact Assessment
* **HDS** — Hébergeur de Données de Santé (certification ANS)
* **SecNumCloud** — qualification ANSSI pour le cloud sécurisé
* **PERP / PER** — Plan d'Épargne Retraite Populaire / Plan
  Épargne Retraite

### Annexe B — Contacts

* **DPO Cyrenza** — communiqué dans le DPA
* **Équipe sécurité Cyrenza** — communiquée dans le contrat-cadre
* **Procédures d'urgence (incident de sécurité)** — hotline 24/7
  communiquée dans le DPA

---

## English Summary

This document is the French Insurance compliance narrative for
Cyrenza, the AI platform serving French insurance firms supervised
by ACPR — life + non-life (IARD) insurers, complementary health
insurers, reinsurers, mutuelles (mutuals), institutions de prévoyance
(IPCs), insurance brokers and general agents.

**Frameworks addressed:**

1. **Insurance contract law** — Code des assurances (Livres I-V);
   Code de la mutualité (mutuals); Code de la sécurité sociale
   (IPCs); Civil Code residual provisions
2. **Insurance supervision** — ACPR (Autorité de contrôle
   prudentiel et de résolution); Solvency II implementation via
   Code des assurances Livre III; 3-pillar Solvency II framework;
   2026/2027 Solvency II Reform anticipated
3. **Outsourcing** — art. L.354-3 + R.354-7 C. ass.; ACPR Notice
   on outsourcing; EIOPA Guidelines on outsourcing to cloud
   service providers
4. **DORA** — applicable from January 2025 to insurance firms
   over €500M premiums + intermediaries above thresholds
5. **AML/CFT** — Code monétaire et financier art. L.561-2 ss. for
   life insurers, capitalisation contracts, retirement products
   (NOT for IARD-only); 5-year retention; TRACFIN reporting
6. **AI Act compliance** — life-/health-insurance pricing
   (Annex III §5(c)) classified HIGH RISK; FRIA + human oversight
   + actuarial validation required for deployers
7. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO
   27018:2019; HDS (Health Data Hosting) target Q4 2026; SecNumCloud
   under evaluation

**France-specific notes:**

* **Article L.114-1 C. ass. — 2-YEAR PRESCRIPTION** — distinctively
  short statute of limitations on insurance claims (vs general
  5-year civil prescription); Cyrenza reviewer enforces strict
  awareness in claims-handling artifacts
* **Loi Hamon 2014** — right to terminate auto, multi-risk home,
  and complementary health contracts after 1 year, anytime
* **Loi Lemoine 2022** — right to terminate borrower insurance
  anytime; abolition of medical questionnaire for loans ≤ €200K
  refunded before age 60
* **Tripartite regulatory architecture** — separate codes for
  insurance companies (Code des assurances), mutuals (Code de la
  mutualité), and prévoyance institutions (Code de la sécurité
  sociale); Cyrenza distinguishes regimes
* **Médiateur de l'Assurance** — sectoral ADR for retail consumer
  disputes; non-binding but quasi-universally followed by good
  practice
* **No US-style bad-faith damages framework**; loi Badinter
  (auto bodily injury) provides specific 3-month settlement-offer
  obligation with double legal interest penalty for delay
* **ACPR classifies Cyrenza usage as outsourcing**; contractual
  provisions support ACPR notification + audit rights + subprocessor
  notification + exit strategy
* **DORA contractual provisions (Art. 30) embedded in DPA from
  January 2025** (for DORA-applicable insurers)
* **Special category data (health, biometric)** handled per
  Art. 9 GDPR + sectoral secret + HDS certification path

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Matter-level isolation + ethical walls for sensitive case
  management
* Default hosting in `eu-west-3` (Paris); EU-only by default
* Foundation model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to
  source

**Contractual representations:**

* Outsourcing agreement compliant with art. L.354-3 + R.354-7
  C. ass. + ACPR Notice + EIOPA Guidelines
* Hosting commitment in chosen region; no transfer outside EU
  without explicit opt-in
* No reuse of tenant data for training (foundation models OR
  Cyrenza)
* DORA-compliant contract clauses for ICT-third-party-provider
  obligations (DORA-applicable insurers)
* Annual client right-to-audit + ad-hoc audit rights for ACPR
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for breach of
  insurance secrecy + personal data breaches

**Status:** DRAFT — outside French insurance-law counsel review
pending. Verification checklist (15 items) provided in section 12.

**Date:** May 2026
