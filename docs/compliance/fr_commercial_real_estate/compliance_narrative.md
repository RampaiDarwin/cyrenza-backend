> **QUARANTINED — NOT CUSTOMER-READY OR ASSURANCE EVIDENCE.**

# Cyrenza — Conformité pour les acteurs français de l'immobilier d'entreprise (investisseurs, gestionnaires d'actifs, agents immobiliers, gestionnaires de biens)

**Statut :** PROJET (à examiner avant diffusion aux clients par un
avocat français spécialisé en droit immobilier + droit fiscal +
protection des données)
**Date :** Mai 2026
**Champ d'application :** Conformité de la plateforme Cyrenza
pour les acteurs français de l'immobilier d'entreprise (immobilier
commercial / "commercial real estate") — investisseurs
institutionnels (OPCI, SCPI, FPCI, SIIC) ; gestionnaires d'actifs ;
agents immobiliers professionnels (loi Hoguet n° 70-9 du
2 janvier 1970) ; administrateurs de biens ; promoteurs ; foncières
**Public cible :** RSSI / Délégué à la Protection des Données (DPO) /
Direction Générale / Directeur Conformité / Responsable LCB-FT du
client ; juriste interne évaluant les solutions IA ; commissaire
aux comptes ; auditeur AMF (pour les véhicules régulés)

---

## 1. Synthèse

Le présent document décrit la position de conformité de Cyrenza
au regard des obligations réglementaires, fiscales et professionnelles
applicables aux acteurs français de l'immobilier d'entreprise lors
de l'utilisation d'une plateforme d'IA pour la production de
mémorandums d'investissement, modèles d'underwriting, analyses de
baux commerciaux, rapports de due diligence et autres livrables
professionnels.

Cyrenza fournit une plateforme SaaS d'IA générative avec
spécialisation sectorielle — le domaine de l'immobilier d'entreprise
est couvert par dix agents spécialisés (CRE Acquisition, CRE
Underwriting, CRE Asset Management, Investment Memorandum, Lease
Abstraction, Tenant Credit Analysis, Property Valuation, Market
Analysis, Capital Markets Advisory, Portfolio Strategy), sous la
supervision de l'agent réviseur spécialisé
`cre-professional-output-review`.

**Cadres réglementaires et professionnels visés :**

1. **Code civil** — droits réels immobiliers (art. 516 ss.) ;
   contrats de vente (art. 1582 ss.) ; publicité foncière
   (art. 710-1) ; baux (art. 1709 ss.)
2. **Décrets 4 janvier 1955 + 14 octobre 1955** — publicité foncière
3. **Code de commerce, art. L.145-1 ss.** — statut des baux
   commerciaux (cadre 3-6-9)
4. **Loi Hoguet (loi n° 70-9 du 2 janvier 1970)** — réglementation
   des agents immobiliers + administrateurs de biens
5. **Code général des impôts (CGI)** — droits d'enregistrement
   (art. 683 ss.) ; TVA immobilière (art. 257 + 271) ; IFI ;
   plus-values immobilières
6. **Code de l'urbanisme** — PLU, SCoT, permis de construire ;
   loi Climat et Résilience 2021 (ZAN)
7. **Code de l'environnement** — ICPE (L.511-1 ss.) ; ERP +
   diagnostics (L.514-20)
8. **Code monétaire et financier** — régime SIIC + OPCI ; régulation
   AMF + ACPR
9. **Code monétaire et financier, art. L.561-1 ss.** —
   anti-blanchiment (LCB-FT) ; transposition de la 5ème directive
10. **Code monétaire et financier, art. L.151-3** — contrôle des
    investissements étrangers en France (IEF)
11. **RGPD + Loi Informatique et Libertés** — protection des données
    (voir FR Legal Compliance Pack)
12. **Règlement (UE) 2024/1689 (Règlement IA)** — voir FR Legal
    Compliance Pack

---

## 2. Cadre juridique de la propriété et du transfert immobiliers

### 2.1 Acte authentique obligatoire (art. 4 Loi 25 ventôse an XI)

Le transfert de propriété d'immeubles en France relève du droit
notarial — l'**acte authentique** (acte notarié) est obligatoire
pour :

* Les ventes immobilières (art. 1582 + 1583 + 1589 C. civ.)
* Les donations d'immeubles (art. 931 C. civ.)
* Les contrats de mariage affectant des immeubles
* La constitution de SCI avec apport immobilier
* Les hypothèques et privilèges immobiliers (art. 2393-2479 C. civ.)

Un compromis de vente sous seing privé est **valable inter partes**
mais ne peut déclencher l'inscription au Service de la publicité
foncière sans acte authentique.

**Rôle du notaire :** rédaction + vérification + perception des
droits + dépôt au Service de la publicité foncière + paiement
des fonds via le compte CARPA.

### 2.2 Service de la publicité foncière

* **Service de la publicité foncière** (anciennement Conservation
  des hypothèques) — registre foncier public organisé par commune
* **Décrets 4 janvier 1955 + 14 octobre 1955** — cadre procédural
* **Art. 710-1 C. civ.** — publicité requise pour opposabilité
  aux tiers (transfert effectif inter partes dès l'acte authentique)
* **État hypothécaire** — interrogation pour due diligence

### 2.3 Cyrenza — préparation documentaire

Les agents Cyrenza produisent :
* Avant-projets de promesse synallagmatique (compromis)
* Avant-projets de promesse unilatérale
* Modèles de LOI / term sheets
* Mémorandums de structure d'acquisition

**IMPORTANT :** Cyrenza est un outil de **préparation documentaire**.
La rédaction définitive de l'acte authentique, sa signature et son
dépôt restent du ressort exclusif du notaire mandaté. Le réviseur
spécialisé `cre-professional-output-review` marque comme **issue
bloquante** tout mémorandum oubliant l'obligation d'acte authentique.

---

## 3. Droits d'enregistrement (RETT) + Structuration des opérations

### 3.1 Asset deal — taux standard

Les **droits d'enregistrement** sur la mutation à titre onéreux
d'immeubles s'élèvent typiquement à **5,80 %** du prix :

* 4,50 % du département (art. 1594 D CGI)
* 1,20 % de la commune (art. 1584 CGI)
* Frais d'assiette et de recouvrement 2,37 % sur les droits du
  département (= 0,107 %)
* Cumul effectif ≈ 5,80 % (peut être majoré jusqu'à 6,40 % par
  certains conseils départementaux post-2014)

**Régime TVA-droits réduits** — pour les ventes d'immeubles neufs
(< 5 ans depuis achèvement) ou terrains à bâtir : TVA 20 % +
droits d'enregistrement réduits à **0,715 %**.

### 3.2 Share deal — art. 726 CGI

Cession de titres de **société à prépondérance immobilière (SPI)** —
imposition à **5 %** :

* SPI = société dont l'actif est composé pour plus de 50 % d'immeubles
  ou de droits réels immobiliers situés en France
* Test à la date de la cession
* Échappatoire SCI heavily contestée + restreinte par
  jurisprudence et doctrine fiscale

**Mémo silencieux** sur l'art. 726 CGI lors d'une opération
share-deal sur un actif immobilier français = **issue majeure**
relevée par le réviseur spécialisé.

### 3.3 TVA sur les transactions immobilières

* **Art. 257 CGI** — TVA de plein droit sur les ventes d'immeubles
  neufs (< 5 ans), terrains à bâtir, livraisons à soi-même
* **Art. 260, 5° bis CGI** — option pour la TVA sur les locations
  + cessions de locaux commerciaux / professionnels (option
  irrévocable 9 ans)
* **TVA 20 %** taux standard ; 10 % pour logement intermédiaire ;
  5,5 % pour logement social

### 3.4 Plus-values immobilières

* **IS (Impôt sur les Sociétés)** — 25 % standard ; secteurs SIIC
  bénéficient de l'exit tax 19 % à l'entrée puis exonération
* **Régime particulier des particuliers** — abattements pour
  durée de détention (exonération à 22 ans IR + 30 ans CSG-CRDS)

---

## 4. Statut des baux commerciaux — Code de commerce L.145-1 ss.

### 4.1 Cadre 3-6-9 — droit de résiliation triennale

**Art. L.145-1 ss. C. com.** — régime protecteur fortement encadré
applicable aux **baux d'immeubles à usage de commerce, d'industrie
ou d'artisanat** (notion de fonds de commerce — définie strictement) :

* **Durée minimale 9 ans** — bail commercial classique
* **Résiliation triennale par le preneur** — chaque période
  triennale, sur préavis de 6 mois (art. L.145-4 C. com.) ; sauf
  exceptions (baux > 9 ans ; investissements lourds du preneur ;
  locaux à usage exclusif de bureaux ; etc.)
* **Renunciation du preneur impossible** — ordre public économique

### 4.2 Droit au renouvellement + indemnité d'éviction

* **Renouvellement automatique** — sauf congé motivé du bailleur
* **Indemnité d'éviction (art. L.145-14 C. com.)** — due si le
  bailleur refuse le renouvellement sans motif grave et légitime ;
  équivaut typiquement à la valeur du fonds de commerce + frais
  de déménagement et réinstallation
* **Impact valorisation** — l'indemnité d'éviction est l'un des
  paramètres les plus matériels en valorisation d'actif commercial
  loué

### 4.3 Indexation et plafonnement à renouvellement

* **Indices applicables** :
  * **ILC** (Indice des Loyers Commerciaux) — locaux affectés à
    activités commerciales ou artisanales (publié par INSEE)
  * **ILAT** (Indice des Loyers des Activités Tertiaires) —
    bureaux et activités tertiaires (créé en 2011)
  * **ICC** (Indice du Coût de la Construction) — historique ;
    encore utilisé pour certains baux antérieurs
* **Plafonnement à renouvellement (art. L.145-34 C. com.)** —
  variation du loyer renouvelé limitée à l'évolution de l'ILC /
  ILAT / ICC
* **Déplafonnement** — possible uniquement en cas de modification
  notable des facteurs locaux de commercialité (art. L.145-38 ss.)

### 4.4 Loi Pinel 2014 — réformes substantielles

* Limitations sur les charges récupérables (décret 2014-1317)
* Transparence sur les charges
* Étatique de répartition des charges + travaux entre bailleur
  et preneur
* Limitation des indices d'indexation à ILC ou ILAT
* Possibilité de dérogation au statut pour baux dérogatoires
  (< 3 ans cumulés)

### 4.5 Mémo Cyrenza — exigences réviseur

Tout mémorandum de lease abstraction ou underwriting sur immeuble
commercial français doit explicitement traiter :
* La durée + droit de résiliation triennale
* Le risque d'indemnité d'éviction au renouvellement
* L'indice d'indexation applicable + dernière révision
* La répartition charges Pinel-conforme

Le silence sur ces points constitue une **issue bloquante**
(modifie fondamentalement la valorisation).

---

## 5. Cadre fiscal récurrent

### 5.1 Taxe foncière + Cotisation Foncière des Entreprises (CFE)

* **Taxe foncière sur propriétés bâties (TFPB)** — propriétaire ;
  taux fixé par commune + EPCI + département
* **CFE (Cotisation Foncière des Entreprises)** — contribuable :
  l'occupant économique ; assise sur la valeur locative cadastrale
* **CVAE (Cotisation sur la Valeur Ajoutée des Entreprises)** —
  en suppression progressive 2024-2027 selon LF

### 5.2 IFI (Impôt sur la Fortune Immobilière)

* **IFI** — depuis 2018 (remplaçant l'ISF) ; assiette : actifs
  immobiliers nets ≥ 1,3 M€ détenus par personnes physiques
* **Détention via SCI / SPI** — transparence pour IFI ;
  participations imposables prorata RE
* **Exclusion** — biens affectés à l'activité professionnelle
  (sous conditions strictes)

### 5.3 Régime SIIC (Société d'Investissement Immobilier Cotée)

* **SIIC** — Loi de finances 2003 (régime SIIC, art. 208 C CGI) :
  * Société cotée sur marché réglementé (Euronext Paris)
  * 80 % activité immobilière minimum
  * 95 % du résultat de location distribué + 60 % des plus-values
    de cession + 100 % des dividendes reçus de filiales SIIC
  * Exit tax 19 % sur les plus-values latentes à l'entrée du régime
  * Transparence fiscale au niveau SIIC
  * Acteurs majeurs : Klepierre, Unibail-Rodamco-Westfield,
    Gecina, Covivio, Icade

### 5.4 OPCI / SCPI / FPCI

* **OPCI (Organisme de Placement Collectif Immobilier)** — agréé
  AMF ; institutionnel ou retail
* **SCPI (Société Civile de Placement Immobilier)** — structure
  historique grand public
* **FPCI (Fonds Professionnel de Capital Investissement)** —
  PE professionnel ; usage croissant en CRE

---

## 6. Urbanisme et environnement

### 6.1 Cadre planification — Code de l'urbanisme

* **PLU (Plan Local d'Urbanisme)** — règlement communal /
  intercommunal ; remplace l'ancien POS
* **PLUi** — PLU intercommunal pour communes groupées
* **SCoT (Schéma de Cohérence Territoriale)** — cadre supra-communal
* **Permis de construire** — travaux importants
* **Déclaration préalable** — travaux mineurs
* **ZAC (Zone d'Aménagement Concerté)** — zones de développement

### 6.2 Loi Climat et Résilience 2021 — ZAN

* **Loi du 22 août 2021 portant lutte contre le dérèglement
  climatique** — Zéro Artificialisation Nette (ZAN) à horizon 2050,
  avec étape intermédiaire de réduction de 50 % d'ici 2030
* Impact direct sur les opportunités de développement greenfield
* Décrets d'application 2022-2024 — déclinaison régionale

### 6.3 ICPE et environnement

* **Code de l'environnement, art. L.511-1 ss.** — Installations
  Classées pour la Protection de l'Environnement (ICPE) — régime
  de déclaration / enregistrement / autorisation
* **Art. L.514-20 C. env.** — obligation de déclaration de
  l'activité industrielle préalable du vendeur
* **ERP (État des Risques et Pollutions)** — annexe obligatoire
  à toute promesse de vente / bail
* **Friches industrielles** — Loi Industrie verte 2023 + dispositifs
  de réhabilitation

### 6.4 Diagnostics obligatoires (DPE et autres)

* **DPE (Diagnostic de Performance Énergétique)** — obligatoire à
  la vente + bail ; classes A à G
* **Loi Climat 2021** — gel des loyers logements F+G ; interdiction
  de location G en 2025, F en 2028, E en 2034
* **Pour le commercial** — Décret tertiaire (DEET) : objectifs de
  réduction de consommation énergétique des bâtiments tertiaires
  > 1000 m² (-40 % en 2030, -50 % en 2040, -60 % en 2050)

---

## 7. Contrôle des investissements étrangers en France (IEF)

### 7.1 Régime — Code monétaire et financier, art. L.151-3

Le **dispositif de contrôle des investissements étrangers en France**
soumet à autorisation préalable du **Ministère de l'Économie** les
investissements étrangers dans des secteurs sensibles :

* Souveraineté nationale
* Défense nationale
* Sécurité publique
* Secteurs critiques : énergie, eau, transports, télécoms,
  santé, alimentation, technologies critiques (AI, semi-conducteurs,
  cybersécurité, biotechnologies)

### 7.2 Touchpoints CRE-spécifiques

L'investissement immobilier pur n'est pas en principe soumis au
dispositif IEF. Mais :
* Acquisition d'un gestionnaire d'actifs ou de SIIC français
* Acquisition d'immeubles abritant des activités critiques
  (centres de données, télécoms, énergie)
* Sites en zones de défense restreinte

**Cyrenza :** signal IEF dans tout investment memo concernant un
acquéreur étranger ; recommandation de demande de rescrit
préalable en cas de doute.

---

## 8. Lutte anti-blanchiment et financement du terrorisme (LCB-FT)

### 8.1 Personnes assujetties — art. L.561-2 CMF

Dans le secteur immobilier, sont assujettis :

* **Notaires** (régime professionnel propre)
* **Agents immobiliers et intermédiaires** — loi Hoguet
  + transposition de la 5ème directive AML (art. L.561-2 16°
  CMF) — toute opération supérieure à un certain seuil ;
  TRACFIN comme cellule de renseignement financier
* **Administrateurs de biens / syndics** — sous conditions
* **OPCI / SCPI** (sociétés de gestion)

### 8.2 Obligations — art. L.561-5 ss. CMF

* **Identification du client** + bénéficiaire effectif (art. L.561-5)
* **Évaluation des risques** par classification (art. L.561-4-1) —
  risque faible / standard / élevé
* **Mesures de vigilance renforcée** (art. L.561-10) — PPE,
  juridictions à risque, opérations atypiques
* **Mesures de vigilance allégée** (art. L.561-9) — risque faible
* **Déclaration de soupçon à TRACFIN** (art. L.561-15) — obligation
* **Conservation des documents pendant 5 ans** après cessation de
  la relation d'affaires (art. L.561-12)

### 8.3 Cyrenza — Conformité LCB-FT

* Agents `cre-acquisition` et `cre-tenant-credit` produisent des
  dossiers KYC structurés
* Filtrage PPE + listes de sanctions consolidées (UE + OFAC + ONU)
* Évaluation du risque LCB-FT du contrepartie
* Trace d'audit de chaque diligence effectuée
* **Conservation 5 ans** des dossiers KYC + diligences + déclarations
  de soupçon configurée par défaut

**IMPORTANT :** Cyrenza ne se substitue pas au déclarant TRACFIN ni
au responsable conformité — la qualification d'une opération comme
suspecte reste un acte humain.

---

## 9. Règlement IA (UE 2024/1689) — Spécificités CRE

### 9.1 Application aux acteurs CRE

* **PropTech IA avec fixation automatisée des loyers** —
  potentiellement classifiée comme tarification algorithmique
  avec considérations RGPD
* **Outils de valorisation automatisée (AVM)** — outils
  d'évaluation IA ; non per se haut risque mais attentes RGPD +
  AMF (modèles de risque) pertinentes pour véhicules régulés
* **IA de tenant screening** — si orientée vers la solvabilité du
  preneur, potentiellement **haut risque selon Annexe III §5(b)**
  (évaluation de la solvabilité)

### 9.2 Position Cyrenza

* **Cyrenza est intégrateur GPAI (art. 25)** — pas de classification
  haut risque propre
* **Le déployeur** (utilisateur de la plateforme Cyrenza) pour
  tenant screening / fixation de loyer peut être en haut risque,
  alors :
  * Analyse d'impact des droits fondamentaux (FRIA, art. 27)
  * Surveillance humaine (art. 14)
  * Documentation des incidents graves (art. 73)

---

## 10. Résidence des données + Hébergement

### 10.1 Régions disponibles

* **Paris** — `eu-west-3` (recommandé pour clients français)
* **Frankfurt** — `eu-central-1` (option)
* **Dublin** — `eu-west-1` (option)
* **Paris + région de sauvegarde** — option haute disponibilité

### 10.2 Transfert hors UE

Par défaut, aucun transfert hors UE. Options (avec opt-in tenant
via `cross_border_inference_consent`) :
* Fournisseur certifié US-FedRAMP pour inférence IA
* Conformité Schrems-II (TIA + CCT + mesures techniques
  supplémentaires)

### 10.3 Considérations AMF / ACPR

Les véhicules régulés (OPCI agréés AMF, SCPI, sociétés de gestion)
sont soumis aux orientations AMF / ACPR sur l'externalisation
informatique :
* Évaluation des risques
* Notification AMF en cas d'externalisation matérielle
* Droits d'audit du gestionnaire + autorité
* Stratégie de sortie

Le DPA Cyrenza inclut des clauses standard de conformité.

---

## 11. Certifications et audits

* **SOC 2 Type II** — audit annuel ; rapport disponible sous NDA
* **ISO 27001:2022** — valide
* **ISO 27018:2019** — valide
* **HDS (Hébergeur de Données de Santé)** — non applicable au CRE
* **Certifications AMF / ACPR-orientées** — en cours d'évaluation
* **DORA** (Règlement (UE) 2022/2554) — clauses contractuelles
  pour les véhicules régulés ; effectif depuis janvier 2025

---

## 12. Stipulations contractuelles

Dans le Master Service Agreement (MSA) pour acteurs CRE français :

1. **Convention de traitement de données (DPA)** conformément à
   l'art. 28 RGPD + Loi Informatique et Libertés
2. **Coopération LCB-FT** — pour les dossiers KYC produits par
   Cyrenza : disponibilité + droit d'audit du client + conservation
   5 ans
3. **Clauses d'externalisation conformes AMF / ACPR** — pour
   véhicules régulés
4. **Localisation des données** — Paris par défaut ; engagement
   contractuel
5. **Stipulations DORA** — pour véhicules régulés
6. **Droit d'audit** — annuel par le client + ad hoc en cas de motif
7. **Droits de résiliation** + **portabilité des données** +
   **réversibilité**
8. **Assurance** — RC professionnelle + Cyber + Data breach

---

## 13. Liste de vérification pour avocat externe

| # | Point de vérification | Statut |
|---|---|---|
| 1 | Exactitude des références Code civil sur l'acte authentique (art. 4 Loi 25 ventôse XI + art. 710-1 CC) | À vérifier |
| 2 | Actualité des taux de droits d'enregistrement (5,80 % + variations départementales) | À vérifier |
| 3 | Exactitude de l'art. 726 CGI sur SPI (5 %) | À vérifier |
| 4 | Cohérence avec le régime TVA immobilière (art. 257 + 260, 5° bis CGI) | À vérifier |
| 5 | Exactitude du cadre 3-6-9 (art. L.145-4 C. com.) + indemnité d'éviction (art. L.145-14) | À vérifier |
| 6 | Cohérence avec les indices d'indexation (ILC / ILAT / ICC) + plafonnement (L.145-34) | À vérifier |
| 7 | Conformité Loi Pinel 2014 sur les charges récupérables | À vérifier |
| 8 | Exactitude du décret tertiaire (DEET) — objectifs 2030 / 2040 / 2050 | À vérifier |
| 9 | Cohérence avec la loi Climat et Résilience 2021 (ZAN) | À vérifier |
| 10 | Exactitude du dispositif IEF (art. L.151-3 CMF) — secteurs critiques | À vérifier |
| 11 | Conformité LCB-FT (art. L.561-2 16° CMF) — agents immobiliers + seuils | À vérifier |
| 12 | Conservation 5 ans (art. L.561-12 CMF) correctement configurée | À vérifier |
| 13 | Conformité régime SIIC (art. 208 C CGI) — distributions, exit tax | À vérifier |
| 14 | Stipulations DORA pour véhicules régulés (à compter de janvier 2025) | À vérifier |
| 15 | Protection des transferts transfrontaliers (FR-US pour fournisseurs IA) | À vérifier |

---

## 14. Annexes

### Annexe A — Glossaire

* **ACPR** — Autorité de Contrôle Prudentiel et de Résolution
* **AMF** — Autorité des Marchés Financiers
* **AVM** — Automated Valuation Model
* **C. civ.** — Code civil
* **C. com.** — Code de commerce
* **CCT** — Clauses Contractuelles Types
* **CFE** — Cotisation Foncière des Entreprises
* **CGI** — Code général des impôts
* **CMF** — Code monétaire et financier
* **CNIL** — Commission Nationale de l'Informatique et des Libertés
* **CVAE** — Cotisation sur la Valeur Ajoutée des Entreprises
* **DEET** — Décret tertiaire (réduction conso énergétique)
* **DORA** — Digital Operational Resilience Act
* **DPA** — Data Processing Agreement
* **DPE** — Diagnostic de Performance Énergétique
* **DPO** — Délégué à la Protection des Données
* **ERP** — État des Risques et Pollutions
* **FPCI** — Fonds Professionnel de Capital Investissement
* **FRIA** — Fundamental Rights Impact Assessment
* **GPAI** — General-Purpose AI
* **ICPE** — Installation Classée pour la Protection de l'Environnement
* **IEF** — Investissements Étrangers en France
* **IFI** — Impôt sur la Fortune Immobilière
* **ILAT** — Indice des Loyers des Activités Tertiaires
* **ILC** — Indice des Loyers Commerciaux
* **IS** — Impôt sur les Sociétés
* **LCB-FT** — Lutte Contre le Blanchiment et le Financement du
  Terrorisme
* **LF** — Loi de Finances
* **LOI** — Letter of Intent
* **MSA** — Master Service Agreement
* **OPCI** — Organisme de Placement Collectif Immobilier
* **PPE** — Personne Politiquement Exposée
* **PROV** — marqueur de provenance Cyrenza
* **RETT** — Real Estate Transfer Tax (droits d'enregistrement)
* **RGPD** — Règlement Général sur la Protection des Données
* **RSSI** — Responsable de la Sécurité des Systèmes d'Information
* **SCI** — Société Civile Immobilière
* **SCoT** — Schéma de Cohérence Territoriale
* **SCPI** — Société Civile de Placement Immobilier
* **SIIC** — Société d'Investissement Immobilier Cotée
* **SPI** — Société à Prépondérance Immobilière
* **SPF** — Service de la Publicité Foncière
* **TIA** — Transfer Impact Assessment
* **TRACFIN** — Cellule de renseignement financier français
* **TVA** — Taxe sur la Valeur Ajoutée
* **ZAN** — Zéro Artificialisation Nette

### Annexe B — Contacts

* **DPO Cyrenza** — communiqué dans le DPA
* **Équipe sécurité Cyrenza** — communiquée dans le contrat-cadre
* **Procédure d'urgence (incident de sécurité)** — hotline 24/7
  communiquée dans le DPA

---

## English Summary

This document is the French Commercial Real Estate compliance
narrative for Cyrenza, the AI platform serving French CRE actors —
institutional investors (OPCI, SCPI, FPCI, SIIC); asset managers;
licensed real-estate brokers (loi Hoguet n° 70-9 of 2 January 1970);
property managers; developers; long-term holders.

**Frameworks addressed:**

1. **Property law** — Code civil (art. 1582 ss. on sale; art. 710-1
   on publicity; art. 1709 ss. on leases); acte authentique
   mandatory under art. 4 Loi 25 ventôse an XI (= 1803);
   notary-managed transfers
2. **Land registration** — Service de la publicité foncière (former
   Conservation des hypothèques); Decrees of 4 Jan 1955 + 14 Oct
   1955; opposability to third parties from registration
3. **Real Estate Transfer Tax** — Droits d'enregistrement standard
   5.80 % (4.50 % département + 1.20 % commune + assiette);
   art. 726 CGI — 5 % on share-deal of société à prépondérance
   immobilière (anti-avoidance)
4. **VAT (TVA) on property** — art. 257 CGI (mandatory on new builds
   < 5 years); art. 260, 5° bis CGI (option-to-tax on commercial
   leases + transfers, irrevocable 9 years)
5. **Commercial leases (statut des baux commerciaux)** — Code de
   commerce art. L.145-1 ss.; protective regime; minimum 9-year
   term + tenant break right every 3 years (3-6-9 framework);
   landlord automatic renewal obligation OR indemnité d'éviction
   (key valuation driver); ILC / ILAT / ICC indexation;
   loi Pinel 2014 on charge recovery
6. **Recurring tax** — Taxe foncière + CFE; IFI for individuals
   ≥ €1.3m; SIIC regime (art. 208 C CGI) — 95 % rental distribution,
   60 % gains, exit tax 19 %; OPCI / SCPI / FPCI vehicles
7. **Planning + environmental** — PLU + SCoT; Loi Climat et
   Résilience 2021 ZAN target (zéro artificialisation nette by
   2050); ICPE regime under L.511-1 ss. C. env.; ERP buyer
   disclosure obligations; Décret tertiaire energy targets for
   tertiary buildings > 1000 m²
8. **Foreign investment screening (IEF)** — art. L.151-3 CMF;
   sensitive sectors regime; CRE-specific touchpoints (data
   centres, critical infrastructure)
9. **AML / CFT (LCB-FT)** — art. L.561-1 ss. CMF; brokers
   obligated under art. L.561-2 16° CMF; TRACFIN reporting;
   5-year retention (art. L.561-12)
10. **AI Act compliance** — credit-scoring (Annex III §5(b))
    potentially triggered by tenant-screening AI; FRIA + human
    oversight + serious-incident documentation required for
    deployers
11. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO
    27018:2019; AMF / ACPR-oriented certifications under
    evaluation; DORA contract clauses for regulated vehicles

**France-specific notes:**

* Paris (`eu-west-3`) is default region for French tenants;
  cross-border to US blocked by default
* Title insurance not customary; notaire role + Service de la
  publicité foncière serve as functional substitute
* Statut des baux commerciaux is the single most outcome-
  determinative regime in French CRE; valuation hinges on
  indemnité d'éviction analysis
* CRE professional-output review service `cre-professional-output-review`
  enforces FR-specific blocking / major issues at synthesis time

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* Paris hosting default; EU-only by default
* 5-year retention for AML / KYC artefacts (art. L.561-12 CMF)
* Foundation model providers contractually prohibited from using
  tenant data for training
* PROV markers tie every factual statement in artifacts back to
  source

**Contractual representations:**

* DPA aligned with Art. 28 GDPR + Loi Informatique et Libertés
* AMF / ACPR-aligned outsourcing clauses for regulated tenants
* DORA-compliant clauses for regulated tenants from January 2025
* Hosting commitment in Paris; no transfer outside EU without
  explicit opt-in
* No reuse of tenant data for training (foundation models OR
  Cyrenza)
* Annual client right-to-audit + ad-hoc audit rights
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for AML breach
  + personal data breaches

**Status:** DRAFT — outside French real-estate / tax / data-
protection counsel review pending. Verification checklist
(15 items) provided in section 13.

**Date:** May 2026
