# Cyrenza — Conformité pour les prestataires français de services financiers

**Statut :** PROJET (à valider par avocat français spécialisé en droit
bancaire et financier + protection des données avant distribution clients)
**Date du projet :** Mai 2026
**Périmètre :** Conformité de la plateforme Cyrenza pour les prestataires
français de services financiers supervisés par l'AMF + ACPR — banques
d'investissement (entreprises d'investissement au sens du CMF), sociétés
de gestion de portefeuille, fonds de Private Equity / Venture Capital,
boutiques de M&A, conseils en haut de bilan
**Audience cible :** RSSI / DPO / Direction Générale / Responsable
Conformité (RCSI / RCCI) ; juriste interne évaluant les solutions
d'IA ; commissaire aux comptes ; auditeur ACPR / AMF

---

## 1. Sommaire exécutif

Ce document décrit la posture de conformité de Cyrenza vis-à-vis des
exigences réglementaires et professionnelles applicables aux prestataires
français de services financiers utilisant une plateforme d'IA pour la
production de prestations financières destinées à leurs clients.

Cyrenza fournit une plateforme SaaS d'intelligence artificielle générative
spécialisée par verticale métier (juridique, finance, immobilier
commercial, immobilier résidentiel, assurance, conseil, marketing,
opérations) avec 187+ agents spécialistes.

**Cadres réglementaires + professionnels de référence :**

1. **Code monétaire et financier (CMF)** — Livre IV (réglementation
   AMF + agréments) + Livre V (services d'investissement) +
   Livre VI (intermédiaires)
2. **Règlement général de l'AMF (RG AMF)** — Livre II (offres publiques)
   + Livre III (prestataires de services) + Livre IV (opérations) +
   Livre V (infrastructures de marché) + Livre VI (abus de marché)
3. **Code de commerce** — Livre II sociétés commerciales (notamment
   art. L.225-100 ss. rapport de gestion + L.225-37 ss. gouvernement
   d'entreprise + L.233-7 déclarations de franchissement de seuils)
4. **Règlement (UE) 596/2014 (MAR — Market Abuse Regulation)** —
   directement applicable
5. **Règlement (UE) 2017/1129 (Prospectus Regulation)** — directement
   applicable
6. **MiFID II (Directive 2014/65/UE) + MiFIR (Règlement (UE) 600/2014)**
   — transposition en droit français via CMF + RG AMF
7. **Directive (UE) 2022/2554 (DORA — Digital Operational Resilience
   Act)** — applicable depuis le 17 janvier 2025
8. **Code monétaire et financier — Titre VI Livre V (LCB-FT)** —
   lutte contre le blanchiment et le financement du terrorisme
9. **Loi Sapin II (Loi 2016-1691 du 9 décembre 2016)** — anti-corruption
   (très pertinente pour les services financiers)
10. **RGPD + Loi Informatique et Libertés (LIL)** — voir le pack
    fr_legal pour le détail
11. **Règlement (UE) 2024/1689 (RIA / AI Act)** — voir le pack fr_legal
    + supplément finance ci-dessous (Annexe III §5(b) crédit + §5(c)
    assurance)

---

## 2. Cadre prudentiel + AMF + ACPR

### 2.1 Architecture de supervision

* **AMF (Autorité des marchés financiers)** — supervise marchés
  financiers, gestion d'actifs, intermédiaires, conduite des services
  d'investissement
* **ACPR (Autorité de contrôle prudentiel et de résolution)** — adossée
  à la Banque de France ; supervise banques + assurances ; aspects
  prudentiels
* Coopération AMF-ACPR formalisée via pôle commun (Pôle commun AMF-ACPR
  pour la commercialisation des produits financiers)
* **Banque de France** — politique monétaire + collecte d'informations
  prudentielles
* **HCSF (Haut Conseil de stabilité financière)** — politique
  macroprudentielle

### 2.2 Implications du déploiement Cyrenza

Cyrenza est conçue comme une plateforme d'IA assistant les prestataires
financiers dans la production de leurs prestations professionnelles, sans
remplacer leur responsabilité réglementaire ou professionnelle. Les
prestations produites avec Cyrenza demeurent celles du prestataire
financier qui en assume l'entière responsabilité.

**Principales considérations réglementaires :**

1. **Externalisation au sens de l'art. L.531-2 CMF (PSI) + art. 312-1
   RG AMF** — l'utilisation de Cyrenza peut qualifier d'externalisation
   d'activités essentielles ou importantes selon le périmètre. Position
   AMF DOC-2014-06 + Notice ACPR 2017-R-01 (externalisation) sont les
   références.
   * Évaluation requise : l'usage de Cyrenza est-il une "externalisation
     essentielle ou importante" ?
   * Si oui, l'ACPR / AMF dispose de droits d'audit + de notification
     préalable + d'examen des contrats
   * Cyrenza fournit un DPA standardisé avec les droits/obligations
     conformes aux exigences ACPR/AMF + EBA Guidelines on Outsourcing
     Arrangements (EBA/GL/2019/02)

2. **Registre des externalisations** — selon les Guidelines EBA + ESMA
   + Notice ACPR, toutes les externalisations matérielles doivent être
   inscrites dans un registre central. Cyrenza fournit un modèle
   d'inscription + métadonnées requises.

3. **Cadre DORA (depuis janvier 2025)** — DORA établit des exigences
   uniformes pour la résilience opérationnelle numérique des entités
   financières. Les contrats Cyrenza (DPA) intègrent les clauses
   contractuelles obligatoires de l'art. 30 DORA :
   * Description précise des fonctions et services ICT fournis
   * Lieu d'exécution des fonctions/services
   * Conditions de modification ou résiliation
   * Sécurité de l'information (intégrité, confidentialité)
   * Disponibilité, performance, capacité
   * Coopération avec les autorités compétentes
   * Droits d'accès, d'inspection, d'audit
   * Notification des incidents ICT majeurs
   * Droit de résiliation + mesures de sortie

4. **Confidentialité + secret professionnel (art. L.511-33 CMF — secret
   bancaire ; art. L.621-4 CMF — secret AMF)** — les prestataires
   financiers sont soumis à un secret professionnel renforcé. Les
   mécanismes Cyrenza (multi-tenant isolation, chiffrement, non-
   réutilisation des données pour entraînement de modèles) soutiennent
   le respect de cette obligation.

### 2.3 Attentes AMF + ACPR sur l'IA dans le secteur financier

L'AMF et l'ACPR ont formulé des attentes sur l'usage de l'IA dans le
secteur financier :

* **AMF Position-Recommandation 2017-04** — risques liés au big data +
  intelligence artificielle ; gouvernance des modèles
* **AMF Cahier scientifique** — IA + finance ; études régulières
* **ACPR Document de réflexion** — gouvernance des algorithmes ;
  interprétabilité ; validation des modèles
* **AMF + ACPR Pôle commun** — communications conjointes sur l'IA
  + machine learning
* **EIOPA + ESMA + EBA Joint Guidelines** — en cours d'élaboration

Cyrenza soutient :
* **Gestion des risques modèles** — marqueurs de provenance (PROV),
  agents relecteurs, indicateurs de confiance, journaux d'audit
* **Interprétabilité** — toutes les affirmations sont rattachées à
  leur source
* **Surveillance humaine** — pas de décisions purement automatisées
  ayant des effets juridiques / réglementaires ; toutes les sorties
  exigent une vérification humaine

---

## 3. Conformité MAR + abus de marché

### 3.1 MAR (Règlement (UE) 596/2014) directement applicable

MAR est directement applicable en France ; le CMF + RG AMF apportent
les compléments nationaux.

**Domaines couverts :**
* Opérations d'initié (art. 14 + 8 MAR)
* Information privilégiée + publication (art. 17 MAR + art. 223-1 RG AMF)
* Manipulation de marché (art. 12 + 15 MAR)
* Eigengeschäfte / opérations des dirigeants (art. 19 MAR + art.
  223-22A RG AMF)

### 3.2 Implications pour le déploiement Cyrenza

1. **Protection des informations privilégiées** — lors de l'utilisation
   de Cyrenza pour des dossiers de fusion-acquisition, IPO, restructuration
   etc., les règles MAR sur l'initié s'appliquent. Les mécanismes Cyrenza
   (multi-tenant isolation, accès matter-level, barrières d'information)
   soutiennent la conformité.

2. **Liste d'initiés (art. 18 MAR + art. 223-22 RG AMF)** — les
   prestataires financiers doivent tenir des listes d'initiés. Les
   journaux d'audit Cyrenza soutiennent la documentation de l'accès aux
   informations privilégiées.

3. **Périodes d'embargo (closed periods) — art. L.451-1-2 CMF +
   RG AMF** — 30 jours avant la publication des comptes annuels et
   semestriels. L'usage de Cyrenza pour la préparation de communications
   doit prendre en compte ces périodes.

### 3.3 Barrières d'information (Chinese walls)

Cyrenza fournit des mécanismes natifs pour la mise en place de
barrières d'information :
* **Multi-tenant isolation** au niveau plateforme (PostgreSQL Row-Level
  Security + Weaviate-tenant isolation + chiffrement par tenant)
* **Accès matter-level** au sein du même tenant — critique pour la
  séparation des équipes (par exemple Buy-Side vs Sell-Side d'un M&A ;
  Underwriter vs Researcher d'une IPO)
* **Journal d'audit immuable** — tous les accès cross-matter sont
  documentés dans un journal d'audit immuable
* **Validation par RCCI / RCSI** pour la levée de barrière

---

## 4. Lutte contre le blanchiment (LCB-FT)

### 4.1 Périmètre pour les prestataires financiers

Les prestataires financiers français sont des "personnes assujetties"
au sens de l'**art. L.561-2 CMF** avec des obligations LCB-FT
exhaustives :

* Vigilance constante + mesures de connaissance du client (KYC) —
  art. L.561-5 ss. CMF
* Approche par les risques — art. L.561-4-1 CMF
* Mesures de vigilance renforcée — art. L.561-10-1 CMF
* Mesures de vigilance simplifiée — art. L.561-9 CMF
* Déclaration de soupçon à TRACFIN — art. L.561-15 CMF
* Conservation des données + archivage — art. L.561-12 CMF (5 ans
  minimum après fin relation d'affaires)

Autorité de contrôle : ACPR (banques + assurances) + AMF (services
d'investissement + gestion d'actifs) + Conseil National des Barreaux
(avocats).

### 4.2 Apport de Cyrenza à la conformité LCB-FT

* **KYC structuré** — agents `legal-client-onboarding` et
  `finance-client-onboarding` produisent des fiches KYC structurées
  (PEP, sanctions, listes consolidées EU + ONU)
* **Évaluation des risques** — outils d'analyse pour la classification
  du risque de blanchiment du client (faible / standard / élevé)
* **Documentation des diligences** — pistes d'audit automatiques pour
  chaque diligence effectuée
* **Filtrage sanctions** — intégration optionnelle avec bases consolidées
  (UE sanctions, OFAC, ONU)

**IMPORTANT :** Cyrenza ne se substitue pas au jugement du Responsable
de la Conformité quant à la qualification d'une situation comme
suspecte. La déclaration à TRACFIN reste une décision interne du
prestataire.

### 4.3 Conservation des données LCB-FT

Conformément à l'**art. L.561-12 CMF**, les prestataires assujettis
doivent conserver les documents d'identification et de transaction
**5 ans** à compter de la fin de la relation d'affaires.

Cyrenza configure automatiquement une période de rétention de 5 ans
pour les fiches KYC + documents de diligence LCB-FT, avec verrouillage
contre la suppression prématurée.

---

## 5. Régime des offres publiques (RG AMF Livre II Titre III)

Pour l'usage de Cyrenza dans le cadre de transactions M&A impliquant
des cibles cotées :

* **Art. 234-2 RG AMF — offre publique obligatoire** au franchissement
  du seuil de 30% du capital ou des droits de vote
* **Art. 231-13 RG AMF — déclaration d'admissibilité** AMF
* **Art. 231-37 RG AMF — interdiction des mesures défensives** pendant
  l'offre, sauf autorisation préalable des actionnaires
* **Art. 237-14 RG AMF — retrait obligatoire** au seuil de 90% du
  capital + droits de vote
* **Loi Florange 2014** — droits de vote double automatiques après
  2 ans de détention au nominatif

Cyrenza soutient les workflows d'offres publiques par :
* Reviewer spécialisé (`system-reviewer-finance-ma` avec contenu
  spécifique FR)
* Templates pour notes d'information AMF, lettres d'engagement,
  fairness opinions
* Gestion des informations privilégiées via barrières d'information

---

## 6. RIA (AI Act) — Spécificités secteur financier

### 6.1 Application aux prestataires financiers

Règlement (UE) 2024/1689 — selon le périmètre d'application :

* **Application haut-risque (Annexe III §5(b))** — systèmes d'IA pour
  l'évaluation de la solvabilité ou l'octroi de crédit (sauf systèmes
  de détection de fraude) : **HAUT RISQUE**
* **Application haut-risque (Annexe III §5(c))** — systèmes d'IA pour
  l'évaluation des risques + tarification en assurance vie + santé :
  **HAUT RISQUE**

Pour le déploiement de Cyrenza dans le secteur financier :
* **Cyrenza est intégrateur GPAI (art. 25)** — pas de classification
  haut-risque propre
* **Le déployeur de la plateforme Cyrenza** pour de l'évaluation de
  crédit ou du conseil en placement peut entrer dans la classification
  haut-risque — alors s'imposent des obligations supplémentaires :
  * Évaluation d'impact sur les droits fondamentaux (FRIA, art. 27)
  * Surveillance humaine (art. 14)
  * Documentation des incidents graves (art. 73)

### 6.2 ACPR + AMF comme autorités nationales pour le RIA dans le
secteur financier

* L'ACPR et l'AMF coordonnent avec la CNIL (protection des données),
  l'AESIA équivalent (autorité IA française en cours de désignation),
  ANSSI (sécurité)
* Communications conjointes ACPR-AMF + Position-Recommandations
  spécifiques

---

## 7. Résidence des données + hébergement

### 7.1 Régions disponibles pour les prestataires français

* **Paris** — `eu-west-3` (par défaut pour les tenants français,
  conforme aux attentes ACPR sur la résidence des données)
* **Francfort** — `eu-central-1` (option)
* **Dublin** — `eu-west-1` (option)
* **Région HDS** — sur demande pour les prestataires gérant des données
  santé

### 7.2 Transferts hors UE

Par défaut, aucun transfert hors UE. Options :
* **Inférence transfrontalière** via opt-in tenant
  (`cross_border_inference_consent`) pour les modèles non disponibles
  en région UE
* Pleine conformité Schrems-II (TIA effectuée ; CCT + mesures techniques
  supplémentaires)

### 7.3 Risque de concentration des fournisseurs cloud

Exigences ACPR + EBA pour éviter le risque de concentration :
* Stratégie Cyrenza multi-cloud (Google Cloud + AWS + options Azure)
* Stratégie de sortie documentée dans le DPA
* Portabilité des données garantie en formats standards (JSON, CSV,
  DOCX, XLSX)

---

## 8. Certifications + audits

* **SOC 2 Type II** — audit annuel ; rapport disponible sous NDA
* **ISO 27001:2022** — en vigueur
* **ISO 27018:2019** — en vigueur
* **HDS (Hébergeur de Données de Santé)** — sur option pour les
  prestataires d'assurance + santé
* **SecNumCloud (qualification ANSSI)** — en cours d'évaluation ; cible
  Q1 2027 pour les prestataires servant les OIV / OSE
* **Conformité DORA** (Règlement (UE) 2022/2554 ; en vigueur janvier
  2025)
* **Conformité aux Guidelines EBA GL/2019/02** sur l'externalisation
* **Pen-test trimestriel** — par tiers externe qualifié PASSI
* **Audit annuel ISO 27001 + 27018** — par organisme certificateur
  agréé

---

## 9. Représentations + garanties contractuelles

Dans le Master Service Agreement (MSA) pour les prestataires français :

1. **Convention d'externalisation au sens des Notices ACPR + AMF** —
   lorsque l'usage de Cyrenza constitue une externalisation matérielle :
   * Soutien aux notifications ACPR / AMF
   * Droits d'audit ACPR + AMF + Banque de France
   * Notification de sous-traitance ultérieure
   * Procédures d'escalade + d'urgence
2. **Droits d'audit** — annuels par le client + ad-hoc pour motif
   légitime
3. **Localisation des données** — Paris par défaut ; engagement
   contractuel
4. **Clauses contractuelles conformes DORA** (pour les entités
   financières)
5. **Droits de résiliation** + **portabilité des données** + **transition**
   conformément aux exigences ACPR / EBA
6. **Assurance** — RC professionnelle + cyber + brèche données avec
   plafonds adaptés au marché

---

## 10. Liste de vérification pour avocat-conseil externe

| # | Point à vérifier | Statut |
|---|---|---|
| 1 | Exactitude des références CMF / RG AMF | À vérifier |
| 2 | Cohérence avec la pratique d'implémentation MAR récente | À vérifier |
| 3 | Cohérence avec les Notices ACPR + Position AMF DOC-2014-06 sur l'externalisation | À vérifier |
| 4 | Adéquation des clauses contractuelles d'externalisation (PSI + société de gestion) | À vérifier |
| 5 | Conformité contractuelle DORA (depuis janvier 2025) | À vérifier |
| 6 | Conformité aux Guidelines EBA + ESMA sur l'externalisation | À vérifier |
| 7 | Exactitude des seuils + délais LCB-FT (CMF) | À vérifier |
| 8 | Adéquation de la conformité RIA (classification haut-risque) | À vérifier |
| 9 | Cohérence avec les attentes AMF + ACPR sur l'IA | À vérifier |
| 10 | Adéquation des clauses de confidentialité (art. L.511-33 + L.621-4 CMF) | À vérifier |
| 11 | Mécanismes de barrières d'information pour les conflits multi-mandats | À vérifier |
| 12 | Conformité des certifications (HDS + SecNumCloud cibles) | À vérifier |
| 13 | Validation des clauses contractuelles MSA (limitation de responsabilité, assurance) | À vérifier |
| 14 | Adéquation des procédures de réversibilité (30 jours suppression vs exigences ACPR) | À vérifier |
| 15 | Protection des transferts cross-border (notamment FR-US pour les fournisseurs de modèles US) | À vérifier |

---

## 11. Annexes

### Annexe A — Glossaire

* **AMF** — Autorité des marchés financiers
* **ACPR** — Autorité de contrôle prudentiel et de résolution
* **CMF** — Code monétaire et financier
* **RG AMF** — Règlement général de l'AMF
* **MAR** — Règlement (UE) 596/2014 (Market Abuse Regulation)
* **MiFID II** — Markets in Financial Instruments Directive II
* **DORA** — Digital Operational Resilience Act (Règlement (UE)
  2022/2554)
* **EBA / ESMA / EIOPA** — European Banking / Securities and Markets /
  Insurance and Occupational Pensions Authority
* **TRACFIN** — Traitement du Renseignement et Action contre les
  Circuits Financiers Clandestins
* **HCSF** — Haut Conseil de stabilité financière
* **RCSI / RCCI** — Responsable de la Conformité pour les Services
  d'Investissement / Responsable de la Conformité et du Contrôle Interne
* **DSB** — Délégué à la Protection des Données
* **DPA** — Data Processing Agreement
* **TIA** — Transfer Impact Assessment
* **HDS** — Hébergeur de Données de Santé
* **SecNumCloud** — Qualification ANSSI cloud souverain
* **OIV / OSE** — Opérateur d'Importance Vitale / Opérateur de Services
  Essentiels
* **PSI** — Prestataire de Services d'Investissement

### Annexe B — Coordonnées

* **DSB Cyrenza** — communiqué dans le DPA
* **Équipe sécurité Cyrenza** — communiquée dans le contrat-cadre
* **Procédure d'urgence (incident sécurité)** — hotline 24/7
  communiquée dans le DPA

---

## English Summary

This document is the French Finance compliance narrative for Cyrenza,
the AI platform serving French financial-services firms supervised by
AMF (Autorité des marchés financiers) and ACPR (Autorité de contrôle
prudentiel et de résolution) — investment banks, asset managers, PE/VC
firms, M&A advisers, corporate-finance boutiques.

**Frameworks addressed:**

1. **Securities + investment-services law** — CMF (Monetary and Financial
   Code) Livre IV-V; RG AMF (AMF General Regulation) Livre II-VI; MiFID
   II + MiFIR; market regulator AMF + prudential regulator ACPR
2. **Market conduct** — MAR (EU 596/2014) + RG AMF national overlay;
   insider information; ad-hoc disclosure; chinese walls; closed periods
3. **Outsourcing** — Position AMF DOC-2014-06; Notice ACPR 2017-R-01;
   EBA Outsourcing Guidelines 2019/02; DORA (in force 17 January 2025)
   for digital operational resilience
4. **AML** — CMF Articles L.561-1 to L.561-50; TRACFIN reporting;
   5-year retention
5. **Takeovers** — RG AMF Livre II Titre III; 30% mandatory bid (art.
   234-2 RG AMF); 90% squeeze-out (art. 237-14 RG AMF); Loi Florange
   2014 double voting rights
6. **AI Act compliance** — credit-scoring (Annex III §5(b)) + life-/
   health-insurance pricing (Annex III §5(c)) classified HIGH RISK;
   FRIA + human oversight + serious-incident documentation required for
   deployers
7. **Loi Sapin II** — anti-corruption framework particularly relevant
   for finance firms with French operations
8. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO 27018:2019;
   HDS optional for financial-health-data firms; SecNumCloud (ANSSI)
   target Q1 2027 for OIV/OSE-serving deployments

**France-specific notes:**

* AMF + ACPR classify Cyrenza usage as outsourcing per Position
  DOC-2014-06 / Notice 2017-R-01; contractual provisions support
  ACPR/AMF audit rights + Banque de France notification + subprocessor
  notification + exit strategy
* DORA contractual provisions (Art. 30 — ICT third-party providers,
  subcontractor notification, audit rights, exit right) embedded in DPA
  from January 2025
* Paris (`eu-west-3`) is default region for French tenants; cross-
  border to US blocked by default; opt-in via tenant parameter
* Loi Sapin II compliance (Agence Française Anticorruption oversight)
  embedded in finance-firm engagement workflows

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate per-tenant
  isolation + per-tenant encryption
* Matter-level isolation + Information Barriers (Chinese walls) for
  conflict-of-interest management — critical for sell-side / buy-side /
  underwriter / researcher separation
* Default hosting in `eu-west-3` (Paris); EU-only by default
* Foundation model providers contractually prohibited from using tenant
  data for training
* PROV markers tie every factual statement in artifacts back to source

**Contractual representations:**

* Outsourcing agreement compliant with AMF Position DOC-2014-06 / ACPR
  Notice 2017-R-01
* Hosting commitment in chosen region; no transfer outside EU without
  explicit opt-in
* No reuse of tenant data for training (foundation models OR Cyrenza)
* DORA-compliant contract clauses for ICT-third-party-provider obligations
* Annual client right-to-audit + ad-hoc audit rights for ACPR + AMF +
  Banque de France
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for breach of banking
  secrecy + personal data breaches

**Status:** DRAFT — outside French banking-law counsel review pending.
Verification checklist (15 items) provided in section 10.

**Date:** May 2026
