# Cyrenza — Conformité pour les agences de marketing françaises et équipes marketing internes

**Statut :** PROJET (à valider par avocat français en droit de la
publicité, droit de la concurrence et droit des données personnelles
avant distribution aux clients)
**Date :** mai 2026
**Périmètre :** Conformité de la plateforme Cyrenza pour les agences
de publicité françaises, agences de communication, agences de
relations presse, agences de marketing à la performance, agences
d'influence, ainsi que pour les équipes marketing internes des
entreprises françaises — acteurs publicitaires soumis à
l'autorégulation de l'ARPP, à la supervision de l'ARCOM, à la
police de la consommation (DGCCRF) et à la régulation données
personnelles (CNIL)
**Public cible :** CMO / Directeur marketing / Délégué à la
Protection des Données (DPO) / Direction générale / Responsable
conformité de la société cliente ; juriste interne évaluant des
solutions IA pour le marketing ; commissaire aux comptes ; membre
de l'ARPP / observateur DGCCRF

---

## 1. Résumé exécutif

Ce document décrit la position de conformité de Cyrenza au regard
des exigences réglementaires applicables aux agences de marketing
françaises et aux équipes marketing internes utilisant une plate-
forme d'IA générative pour produire des livrables marketing —
plans de campagne, briefs créatifs, plans de performance, audits
SEO, communiqués de presse, briefs influenceurs, contenus générés
par IA.

Cyrenza est une plateforme SaaS d'IA générative spécialisée par
secteurs (Juridique, Finance, Assurance, Immobilier d'entreprise,
Immobilier résidentiel, Conseil, Marketing, Opérations
commerciales) avec plus de 187 agents spécialisés. Le vertical
Marketing comprend 10 agents spécialisés (Brand, Performance,
Content, SEO, Lifecycle, Influencer, RP, Communication de crise,
Analyst-Relations, Awards) plus deux reviewers spécialisés
(`system-reviewer-marketing-brand` +
`system-reviewer-marketing-performance`).

**Cadres réglementaires et professionnels :**

1. **Code de la consommation L.121-1 et suivants** — pratiques
   commerciales trompeuses (peines pénales + sanctions civiles) ;
   L.121-2 à L.121-5 (caractérisation) ; L.132-1 (sanctions
   pénales)
2. **Loi du 4 août 1994 (Loi Toubon)** — obligation d'utilisation
   du français dans la publicité destinée au consommateur français ;
   traduction au moins aussi visible que la version étrangère
3. **ARPP (Autorité de Régulation Professionnelle de la Publicité)**
   — régulation déontologique professionnelle ; Recommandations
   sectorielles (Image et Respect de la Personne, Développement
   Durable, Communication Numérique etc.) ; JDP (Jury de
   Déontologie Publicitaire)
4. **CSA / ARCOM (Autorité de Régulation de la Communication
   Audiovisuelle et Numérique, depuis 1er janvier 2022)** —
   régulation des communications audiovisuelles + plateformes
   numériques
5. **RGPD + Loi Informatique et Libertés (LIL)** — base légale du
   marketing direct (Art. 6.1.f intérêt légitime ; Art. 21
   opposition ; Considérant 47)
6. **LIL Art. 82 (post Loi 2018-493)** — cookies + traceurs ;
   CNIL Délibération n° 2020-091 + Recommandation n° 2020-092
   ("refus aussi facile que l'acceptation")
7. **Loi Naegelen 2020 (Loi n° 2020-901 du 24 juillet 2020)** —
   démarchage téléphonique (cadre opt-in renforcé pour le
   démarchage téléphonique non sollicité)
8. **Loi Climat et Résilience 2021 (Loi n° 2021-1104)** —
   pénalités spécifiques anti-greenwashing (article 12)
9. **Règlement (UE) 2024/1689 (Règlement IA / IA Act)** — Art. 50
   obligations de transparence pour deepfakes ; Art. 52 marquage
   pour modèles IA à usage général (GPAI)
10. **Codes sectoriels** — Loi Évin 1991 (alcool, tabac) ; Code de
    la santé publique (médicaments) ; Code monétaire et financier
    L.533-12 (services d'investissement)

---

## 2. Cadre d'autorégulation publicitaire

### 2.1 ARPP + JDP — Régulation professionnelle

L'**ARPP (Autorité de Régulation Professionnelle de la Publicité)**
est l'organe d'autorégulation publicitaire français, créé en 1935,
réformé en 2008. L'ARPP fonctionne par :

* **Recommandations sectorielles** — corpus de règles déontologiques
  (Image et Respect de la Personne, Comportements Alimentaires,
  Développement Durable, Communication Numérique, Influence et
  Stratégies d'Influence, Jeux d'Argent et de Hasard, etc.)
* **Conseil d'éthique publicitaire (CEP)** — instance de réflexion
  sur les enjeux éthiques émergents
* **Conseil paritaire de la publicité (CPP)** — instance avec
  associations de consommateurs + environnement
* **Jury de Déontologie Publicitaire (JDP)** — instance de
  traitement des plaintes ; décisions publiées ; non-conformité
  rendue publique
* **Avis avant diffusion** — service confidentiel pour les
  annonceurs (~25 000 avis par an)

### 2.2 ARCOM — Régulation audiovisuelle et numérique

L'**ARCOM** (issue de la fusion CSA + Hadopi en 2022) régule :
* Communications audiovisuelles (TV + radio)
* Plateformes en ligne (LCEN ; transposition DSA)
* Lutte contre la haine en ligne (Loi Avia 2020 — partiellement
  censurée par Conseil constitutionnel)
* Protection des mineurs en ligne

### 2.3 DGCCRF — Police de la consommation

La **DGCCRF (Direction Générale de la Concurrence, de la Consommation
et de la Répression des Fraudes)** assure la mise en œuvre du Code de
la consommation par :
* Enquêtes administratives + sanctions civiles
* Sanctions pénales sous l'autorité du procureur (pratiques
  commerciales trompeuses : 2 ans + 300 000 € ou 10 % CA)
* Coordination avec CNIL pour les pratiques publicitaires utilisant
  des données personnelles

### 2.4 Implications pour l'utilisation de Cyrenza

Les reviewers Cyrenza (`system-reviewer-marketing-brand` +
`system-reviewer-marketing-performance`) appliquent le supplément
FR à chaque livrable marketing :

* **M-F1.** Conformité ARPP — Recommandations sectorielles
* **M-F2.** Conformité Code consommation L.121-1+ — pratiques
  trompeuses
* **M-F3.** Conformité ARCOM pour audiovisuel
* **M-F4.** Conformité Loi Toubon — français requis
* **M-F5.** Conformité Loi Climat 2021 — anti-greenwashing

* **P-F1.** Conformité LIL Art. 82 — cookies + traceurs
* **P-F2.** Conformité CNIL Recommandation 2020-092 — refus-aussi-
  facile
* **P-F3.** Conformité Plan d'action cookies CNIL — sanctions
* **P-F4.** Conformité Loi République numérique 2016 — données
  post-mortem
* **P-F5.** Conformité Loi Naegelen — démarchage téléphonique
  opt-in

---

## 3. Code de la consommation — pratiques trompeuses

### 3.1 Article L.121-1 — pratiques commerciales trompeuses

Une pratique commerciale est trompeuse :

1. Lorsqu'elle est exercée dans des conditions créant **une
   confusion** avec un autre bien ou service, une marque, un nom
   commercial, ou un autre signe distinctif d'un concurrent
2. Lorsqu'elle repose sur des **allégations, indications ou
   présentations fausses ou de nature à induire en erreur** sur
   un ou plusieurs des éléments suivants : existence ; disponibilité ;
   nature ; caractéristiques essentielles (composition, accessoires,
   origine, quantité, mode et date de fabrication, conditions
   d'utilisation et aptitude à l'usage, propriétés et résultats
   attendus de son utilisation, résultats et caractéristiques
   essentielles des tests et contrôles effectués, service après-
   vente nécessaire ; prix ou mode de calcul ; conditions de vente
   ou de prestation ; identité, qualités et droits du professionnel ;
   traitement des réclamations et droits du consommateur)
3. Lorsque la personne pour le compte de laquelle elle est mise en
   œuvre n'est pas clairement identifiable

### 3.2 Sanctions

* **Pénales** (L.132-2) — 2 ans d'emprisonnement + 300 000 €
  d'amende ; pour les personnes morales, peine portée à 10 % du
  chiffre d'affaires moyen annuel
* **Civiles** — annulation du contrat ; dommages et intérêts ;
  publication de la décision aux frais du condamné

### 3.3 Greenwashing — Loi Climat 2021

L'article 12 de la Loi Climat 2021 (n° 2021-1104) renforce la
sanction des pratiques commerciales trompeuses portant sur l'impact
environnemental :
* Allégations "neutralité carbone" et équivalents soumises à
  démonstration ; décret n° 2022-539 du 13 avril 2022 fixe les
  modalités
* Bilan carbone du produit publié ; trajectoire de réduction
  publiée ; modalités de compensation publiées
* Sanction : amende portée jusqu'à 80 % des dépenses engagées
  pour la diffusion de la publicité fausse

Reviewer Cyrenza marque les allégations greenwashing non documentées
comme `blocking`.

### 3.4 Loi Toubon — usage du français

La **Loi n° 94-665 du 4 août 1994** impose :
* Toute publicité destinée au consommateur français doit être en
  français
* Si une langue étrangère est employée, traduction française au
  moins aussi visible / lisible / audible que la version étrangère
* Marques et dénominations exemptées (mais slogans non)
* Sanctions : 750 € (personne physique) / 3 750 € (personne
  morale) par infraction (DGCCRF)

Reviewer Cyrenza vérifie la présence de français dans tout livrable
destiné au public français ; les violations sont marquées comme
`blocking`.

---

## 4. Conformité données personnelles + cookies pour le marketing

### 4.1 LIL Art. 82 + RGPD — cadre cookies

L'article 82 de la Loi Informatique et Libertés (post Loi 2018-493
de mise en conformité RGPD) prévoit :

* Le stockage d'informations sur l'équipement de l'utilisateur, ou
  l'accès à des informations déjà stockées, ne sont permis qu'avec
  le consentement préalable de l'utilisateur, sauf si nécessaires
  à la fourniture du service
* Standard de consentement : RGPD Art. 4(11) + 7 — libre,
  spécifique, éclairé, univoque

### 4.2 CNIL Délibération 2020-091 + Recommandation 2020-092

La **Délibération n° 2020-091 du 17 septembre 2020** précise les
modalités de recueil du consentement aux cookies :
* **Refus aussi facile que l'acceptation** — bouton "tout refuser"
  équivalent en visibilité au "tout accepter" ; pas de parcours
  caché ou supplémentaire pour refuser
* **Granularité** — consentement séparé par finalité (publicité,
  analyse, personnalisation, partage social etc.)
* **Pas de pré-cochage** — consentement actif requis
* **Mémorisation du choix** — durée maximum 6 mois (recommandation)
* **Information préalable** — finalités identifiées clairement

### 4.3 Plan d'action cookies de la CNIL — sanctions

La CNIL a fait du contrôle des cookies une priorité :
* Google : 150 millions € (décembre 2021) + 60 millions € (janvier
  2023)
* Meta / Facebook : 60 millions € (décembre 2021)
* Microsoft : 60 millions € (décembre 2022)
* Tiktok : 5 millions € (décembre 2022)
* Yahoo : 10 millions € (décembre 2023)

Reviewer Cyrenza marque les implémentations cookies non conformes
comme `blocking`.

### 4.4 Architecture marketing-data Cyrenza

* **Données 1st-party** — architecture privilégiée ; recueil de
  consentement conforme LIL Art. 82 ; chiffrement
* **Données 2nd-party** — accord contractuel selon RGPD Art. 28
  (sous-traitance) ou Art. 26 (responsable conjoint)
* **Données 3rd-party (data brokers)** — RGPD Art. 14 information
  de la personne lors d'une collecte indirecte ; documentation de
  la source obligatoire ; Cyrenza génère un audit-trail

---

## 5. Règles de marketing direct

### 5.1 E-mail marketing — RGPD + LIL + Code consommation

Cadre opt-in pour le marketing par e-mail à destination des
particuliers :
* **Code de la consommation L.34-5** — consentement préalable
  obligatoire pour la prospection commerciale par voie électronique
  destinée à un consommateur
* **Exception "soft opt-in" (B2C)** — possible si l'adresse a été
  recueillie auprès du destinataire dans le cadre d'une vente
  antérieure de produits/services analogues, et si la possibilité
  de s'opposer est mentionnée
* **B2B (e-mails professionnels)** — consentement préalable non
  requis pour les e-mails à destination d'adresses professionnelles
  nominatives, à condition que la prospection soit en lien avec la
  fonction de la personne
* **Information obligatoire** — identité de l'annonceur, finalité,
  droit d'opposition (RGPD Art. 21)

### 5.2 SMS marketing — Code consommation + RGPD

SMS = équivalent e-mail commercial → opt-in B2C ; soft opt-in B2C
existant ; pas de soft opt-in B2B.

### 5.3 Démarchage téléphonique — Loi Naegelen 2020

La **Loi n° 2020-901 du 24 juillet 2020 (dite Loi Naegelen)**
instaure :
* **Bloctel obligatoire** — registre national d'opposition au
  démarchage téléphonique ; consultation préalable obligatoire
  par tout démarcheur
* **Plages horaires limitées** — démarchage interdit certaines
  plages (lundi-vendredi 18h-20h, samedi, dimanche etc. selon
  les décrets d'application)
* **Identification claire** — numéro français + identité de
  l'entreprise + finalité au début de l'appel
* **Sanctions** — amende administrative jusqu'à 75 000 € (personne
  physique) / 375 000 € (personne morale) ; cumul possible avec
  sanctions Code consommation

Reviewer Cyrenza intègre la consultation Bloctel + plages horaires
dans tout plan de démarchage téléphonique.

### 5.4 Marketing postal — RGPD + Stop Pub

Le marketing direct postal s'appuie sur le RGPD Art. 6.1.f
(intérêt légitime + considérant 47) :
* Information du destinataire (Art. 14 RGPD)
* Respect du dispositif "Stop Pub" sur les boîtes aux lettres
* Droit d'opposition à tout moment (Art. 21)

---

## 6. Influence et divulgation des partenariats

### 6.1 Cadre juridique

Plusieurs textes encadrent l'influence :

* **Loi n° 2023-451 du 9 juin 2023 (Loi Influence)** — cadre
  spécifique français de l'influence commerciale ; définition
  de l'influenceur ; obligations spécifiques
* **Code de la consommation L.121-1+** — pratiques commerciales
  trompeuses ; identification de la personne pour le compte de
  laquelle la pratique est mise en œuvre
* **ARPP Recommandation Influence et Stratégies d'Influence (v5,
  2023)** — règles déontologiques détaillées
* **DGCCRF Guide pratique** — applicable à l'influence

### 6.2 Standards d'identification

Selon la Loi Influence 2023 + ARPP Recommandation v5 :

* **Mention explicite** — "publicité" ou "collaboration commerciale"
  obligatoire (et non simplement "#sponsorisé" ou "#ad")
* **Position visible** — au début du contenu, pas dissimulée dans
  une masse de hashtags
* **Tous formats** — Instagram (mention "Partenariat rémunéré"),
  TikTok (mention "Promu"), YouTube (en description ET visuelle),
  Twitch (overlay permanent), podcast (annonce verbale claire)
* **Avant toute relation** — contrat écrit (Loi Influence 2023
  art. 5)
* **Mention spécifique** — pour produits sensibles (chirurgie
  esthétique, paris sportifs, médicaments etc.)

Cyrenza-Brief-Templates pour influenceurs intègrent par défaut :
* Mention "publicité" ou "collaboration commerciale"
* Position au début du contenu
* Outils plateformes (Partenariat rémunéré, Promu)
* Validation conformité par responsable marketing

---

## 7. Restrictions sectorielles

### 7.1 Loi Évin — alcool et tabac

La **Loi n° 91-32 du 10 janvier 1991 (Loi Évin)** instaure :

* **Tabac** — interdiction quasi-totale de la publicité (article
  L.3511-1 et suivants Code santé publique) ; sanctions pénales
  + administratives
* **Alcool** — publicité limitée par L.3323-2 + L.3323-4 du Code
  santé publique : seules certaines indications autorisées (degré
  alcoolique, origine, dénomination, composition, mode
  d'élaboration), interdiction TV/cinéma à l'origine (assouplie
  pour TV puis re-restriction partielle), pas d'allusion à un
  effet bénéfique, message sanitaire obligatoire
* **Sanctions** — 75 000 € / 5 ans + retrait pub (art. L.3351-7)

Cyrenza ne soutient pas la création de contenu publicitaire pour
le tabac.

### 7.2 Médicaments — Code santé publique

* **Médicaments à prescription médicale obligatoire** — publicité
  auprès du grand public interdite (L.5122-6 Code santé publique)
* **Médicaments OTC** — publicité soumise à visa préalable de
  l'ANSM (L.5122-9)
* **Dispositifs médicaux** — publicité encadrée par L.5213-1 +
  Règlement (UE) 2017/745

### 7.3 Jeux d'argent

* **ANJ (Autorité Nationale des Jeux)** — autorité de régulation
  depuis 2020
* **Restrictions horaires + contenu** — décret n° 2010-624 et
  arrêtés ANJ
* **Message sanitaire obligatoire** — "Jouer comporte des risques :
  endettement, isolement, dépendance"
* **Restrictions diffusion** — pas de publicité ciblée vers
  mineurs ; pas d'allusion à amélioration de situation financière

### 7.4 Services d'investissement

* **AMF (Autorité des Marchés Financiers)** — règles publicitaires
  pour services financiers (L.533-12 Code monétaire et financier)
* **PRIIPs Regulation** — distribution KID
* **Position AMF DOC-2013-12 + DOC-2014-04** — communications
  promotionnelles services financiers

Voir FR-Finance-Compliance-Pack pour détails.

---

## 8. Gouvernance IA pour le marketing

### 8.1 Règlement IA (UE 2024/1689)

Application au marketing :

1. **Art. 50 — obligations de transparence** — chatbots IA dans
   marketing client doivent indiquer clairement leur nature
2. **Art. 50.4 — contenus synthétiques** — images/audios/vidéos
   générées ou manipulées par IA (deepfakes) doivent être
   identifiables (filigrane technique + mention visible) ;
   exception artistique/satirique
3. **Art. 52 — marquage GPAI** — fournisseurs de modèles IA à
   usage général tiennent obligation de filigrane technique
4. **Bureau IA français (DGE + CNIL)** — coordination de la mise
   en œuvre française

### 8.2 IA programmatique + créative

* **Création IA images + vidéos** — Cyrenza tag le contenu généré
  par IA via métadonnées + mention visible
* **Programmatic + IA targeting** — soumis RGPD Art. 22
  (décisions automatisées) + AIPD si traitement à risque élevé
* **Influenceurs synthétiques (CGI/deepfake)** — obligation de
  divulgation renforcée selon Art. 50

### 8.3 AIPD (Analyse d'Impact Protection des Données / Art. 35
RGPD)

Pour les usages marketing à haut risque :
* Profiling avec impact significatif
* Traitement à grande échelle de données biométriques
* Traitement de données sensibles à des fins publicitaires

Cyrenza fournit des modèles d'AIPD et de risk assessment.

---

## 9. Localisation des données + hébergement

### 9.1 Régions disponibles pour acteurs marketing français

* **Paris** — `eu-west-3` (par défaut pour clients français,
  conformité RGPD + souveraineté)
* **Francfort** — `eu-central-1` (option)
* **Dublin** — `eu-west-1` (option)
* **Paris + région de sauvegarde** — option haute disponibilité

### 9.2 Transferts hors UE

Par défaut aucun transfert hors UE. Options :
* **Bascule vers fournisseur US-FedRAMP** pour cas spécifiques
  (avec opt-in tenant)
* **Opt-in tenant via `cross_border_inference_consent`** pour
  inférence IA chez fournisseurs internationaux (notamment LLM
  US)
* Conformité Schrems-II totale (TIA effectuée ; CCS + mesures
  techniques additionnelles)

### 9.3 Données de tracking marketing — particulièrement sensibles

Données de tracking marketing comprennent typiquement :
* Adresses IP (RGPD Art. 4 — données personnelles)
* Identifiants de dispositifs / cookie IDs
* Historiques de navigation + parcours de clic
* Données de conversion liées aux user IDs
* Données CRM

Cyrenza-architecture marketing prévoit :
* Hébergement RGPD-conforme (Paris par défaut)
* Pseudonymisation où possible
* Documentation des bases de collecte
* Durées de conservation automatisées (90 jours par défaut pour
  tracking ; configurable par tenant)

---

## 10. Certifications + audits

* **SOC 2 Type II** — audit annuel ; rapport disponible sous NDA
* **ISO 27001:2022** — valide
* **ISO 27018:2019** — valide (protection des données dans le cloud)
* **HDS (Hébergeur de Données de Santé)** — pas applicable au
  marketing par défaut ; cible si client avec données santé
  marginale
* **SecNumCloud (ANSSI)** — en évaluation ; cible Q4 2026 (souverain
  pour secteur public + opérateurs essentiels)
* **Code de conduite RGPD sectoriel** — adhésion possible (par ex.
  EDAA Best Practice for Online Behavioral Advertising)

---

## 11. Dispositions contractuelles

Dans le Master Service Agreement (MSA) pour clients marketing
français :

1. **DPA RGPD Art. 28** —
   * Cyrenza sous-traitant
   * Sous-traitants ultérieurs (LLM) listés + autorisés
   * Clauses contractuelles types (CCS Module 2 + 3) pour
     transferts pays tiers
   * Droit d'audit du responsable (client) au moins 1x/an
2. **Bloctel** — intégration en standard pour tout démarchage
   téléphonique
3. **Indemnité L.121-1+ (pratiques trompeuses)** — client
   responsable du fond du livrable ; Cyrenza responsable des
   défauts plateforme
4. **Distribution des obligations IA Act** — Cyrenza intégrateur
   GPAI ; client déployeur ; obligations Art. 25/27/50 réparties
5. **Limitation de responsabilité** — limitée aux honoraires de 12
   mois ; illimitée pour violations RGPD + atteinte à
   confidentialité
6. **Droits de résiliation** + **portabilité des données** +
   **réversibilité** selon RGPD + exigences professionnelles
7. **Assurance** — RC pro + cyber + violation données aux plafonds
   du marché

---

## 12. Liste de vérification pour avocat conseil externe

| # | Point de vérification | Statut |
|---|---|---|
| 1 | Exactitude des références Code consommation L.121-1+ + jurisprudence récente | À vérifier |
| 2 | Cohérence avec les Recommandations ARPP en vigueur | À vérifier |
| 3 | Conformité Loi Toubon — mécanismes de traduction | À vérifier |
| 4 | Conformité LIL Art. 82 + CNIL Délibération 2020-091 | À vérifier |
| 5 | Conformité Recommandation 2020-092 — refus aussi facile | À vérifier |
| 6 | Cohérence avec Plan d'action cookies CNIL + sanctions récentes | À vérifier |
| 7 | Conformité Loi Naegelen 2020 — démarchage téléphonique | À vérifier |
| 8 | Conformité Loi Influence 2023 — divulgation collaborations | À vérifier |
| 9 | Conformité Loi Climat 2021 — anti-greenwashing | À vérifier |
| 10 | Conformité Loi Évin — alcool + tabac | À vérifier |
| 11 | Conformité Code santé publique L.5122 — médicaments | À vérifier |
| 12 | Conformité IA Act Art. 50 + 52 — deepfakes + GPAI | À vérifier |
| 13 | Validation des dispositions MSA (limitation responsabilité, assurance) | À vérifier |
| 14 | Protection transferts hors UE pour données marketing tracking | À vérifier |
| 15 | Procédures de réversibilité (suppression 90 jours tracking) | À vérifier |

---

## 13. Annexes

### Annexe A — Glossaire

* **ARPP** — Autorité de Régulation Professionnelle de la Publicité
* **JDP** — Jury de Déontologie Publicitaire
* **ARCOM** — Autorité de Régulation de la Communication
  Audiovisuelle et Numérique (fusion CSA + Hadopi 2022)
* **DGCCRF** — Direction Générale de la Concurrence, de la
  Consommation et de la Répression des Fraudes
* **CNIL** — Commission Nationale de l'Informatique et des Libertés
* **LIL** — Loi Informatique et Libertés
* **RGPD** — Règlement Général sur la Protection des Données
* **DPO** — Délégué à la Protection des Données
* **AIPD** — Analyse d'Impact relative à la Protection des Données
* **Loi Toubon** — Loi n° 94-665 du 4 août 1994 sur l'usage du
  français
* **Loi Évin** — Loi n° 91-32 du 10 janvier 1991 (alcool + tabac)
* **Loi Naegelen** — Loi n° 2020-901 du 24 juillet 2020 (démarchage
  téléphonique)
* **Loi Influence** — Loi n° 2023-451 du 9 juin 2023
* **ANJ** — Autorité Nationale des Jeux
* **ANSM** — Agence Nationale de Sécurité du Médicament
* **AMF** — Autorité des Marchés Financiers
* **DPA** — Data Processing Agreement / Contrat de sous-traitance
* **CCS** — Clauses Contractuelles Standard
* **TIA** — Transfer Impact Assessment

### Annexe B — Contacts

* **DPO Cyrenza** — communiqué dans le DPA
* **Équipe sécurité Cyrenza** — communiqué dans le contrat-cadre
* **Procédure d'urgence (incident sécurité)** — hotline 24/7
  communiquée dans le DPA

---

## English Summary

This document is the French Marketing compliance narrative for
Cyrenza, the AI platform serving French marketing agencies (brand,
performance, PR, content, influencer, SEO, lifecycle) and in-house
marketing teams.

**Frameworks addressed:**

1. **Advertising self-regulation framework** — ARPP (Autorité de
   Régulation Professionnelle de la Publicité) Recommendations +
   JDP (Jury de Déontologie Publicitaire); ARCOM for audiovisual +
   digital platforms (post-CSA/Hadopi merger 2022); DGCCRF
   consumer-protection enforcement
2. **Consumer protection law** — Code de la consommation L.121-1+
   misleading commercial practices; criminal sanctions (2 years +
   €300k or 10% turnover); civil sanctions (annulment + damages +
   forced publication)
3. **Privacy + cookie compliance** — LIL Art. 82 (post Loi
   2018-493); CNIL Délibération 2020-091 + Recommandation 2020-092
   "refus aussi facile que l'acceptation"; CNIL Plan d'action
   cookies enforcement (Google €150M + €60M, Meta €60M, Microsoft
   €60M, etc.)
4. **Direct marketing** — opt-in for B2C email/SMS; soft opt-in
   B2C carve-out; B2B professional-email exception; Loi Naegelen
   2020 telephone marketing (Bloctel mandatory consultation +
   restricted hours + identification)
5. **Influencer + endorsement disclosure** — Loi Influence 2023
   (n° 2023-451); ARPP Recommendation Influence v5 2023;
   "publicité" or "collaboration commerciale" mention required at
   start, not in hashtag cloud; written contract mandatory
6. **Sectoral restrictions** — Loi Évin 1991 (alcohol + tobacco —
   near-total tobacco ban; alcohol heavily restricted); Code santé
   publique L.5122 (prescription medicines + ANSM visa for OTC);
   ANJ for gambling (mandatory health warning); AMF for financial
   services
7. **Loi Toubon (1994)** — French language requirement for any
   advertising aimed at French consumer; foreign-language
   translation must be at least as visible
8. **Loi Climat 2021 (n° 2021-1104)** — anti-greenwashing
   penalties; carbon-neutrality claims subject to démonstration +
   décret n° 2022-539 disclosure requirements; sanction up to 80%
   of campaign cost
9. **AI governance** — EU AI Act Art. 50 transparency for
   deepfakes/synthetic media; Art. 52 GPAI watermarking;
   Bureau IA (DGE + CNIL) coordination; Art. 22 GDPR for
   automated decisions in profiling/programmatic
10. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO
    27018:2019; SecNumCloud (ANSSI) target Q4 2026

**France-specific notes:**

* CNIL is among the most active EU DPAs on cookies; multiple €60M+
  fines on US tech platforms; reject-as-easy is mandatory
* Loi Toubon imposes French-language requirements that have no
  equivalent in DE/ES/IT/NL — translations must be at least as
  visible
* Loi Influence 2023 is one of the world's strictest
  influencer-marketing laws — written contract + clear "publicité"
  mention + sector-specific restrictions
* Loi Évin imposes near-total tobacco-advertising ban + heavy
  alcohol-advertising restrictions (only specific factual indications
  authorised; mandatory health warning)
* Bloctel mandatory-consultation for telephone marketing + restricted
  hours under Loi Naegelen 2020 — strictest TM regime in EU
* Paris (`eu-west-3`) is default region for French marketing
  tenants; cross-border to US blocked by default; opt-in required

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate
  per-tenant isolation + per-tenant encryption
* RGPD Art. 28 DPA standard; Schrems-II SCCs Module 2/3 for
  any cross-border
* Default hosting in `eu-west-3` (Paris); EU-only by default
* Foundation model providers contractually prohibited from using
  tenant data for training
* Marketing-specific reviewers (`system-reviewer-marketing-brand`
  + `system-reviewer-marketing-performance`) apply the FR
  supplements (M-F1..M-F5 + P-F1..P-F5) on every artifact

**Contractual representations:**

* RGPD Art. 28 DPA standard with sub-processor list + audit rights
* Hosting commitment in chosen region; no transfer outside EU
  without explicit opt-in
* No reuse of tenant data for training (foundation models OR Cyrenza)
* Code consommation L.121-1+ indemnification — client retains
  responsibility for ad output substance; Cyrenza liable for
  platform faults
* AI Act provider/deployer split — Cyrenza is GPAI integrator;
  client is deployer for high-risk profiling cases
* Annual right-to-audit; ad-hoc on incident
* Reversibility — 30 days post-restitution
* Liability: capped at 12 months of fees; uncapped for GDPR
  violations + breach of confidentiality

**Status:** DRAFT — outside French advertising-law and data-
protection counsel review pending. Verification checklist (15
items) provided in section 12.

**Date:** May 2026
