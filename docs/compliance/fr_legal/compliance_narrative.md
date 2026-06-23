# Cyrenza — Conformité aux exigences applicables aux cabinets d'avocats français

**Statut :** PROJET (à valider par un avocat français spécialisé en droit du
numérique + déontologie professionnelle avant mise en circulation aux clients)
**Date du projet :** Mai 2026
**Périmètre :** Conformité de la plateforme Cyrenza pour les cabinets d'avocats
inscrits aux barreaux français (Barreau de Paris + autres barreaux régionaux)
exerçant en France métropolitaine et outre-mer
**Audience cible :** RSSI / DPO / Bâtonnier / Comité d'éthique du cabinet client ;
juriste interne en charge de l'évaluation des solutions d'IA juridique ; auditeur
externe (commissaire aux comptes IT / consultant cybersécurité)

---

## 1. Sommaire exécutif

Ce document décrit la posture de conformité de Cyrenza vis-à-vis des exigences
réglementaires et déontologiques applicables aux cabinets d'avocats inscrits
aux barreaux français lorsqu'ils utilisent une plateforme d'IA pour la
production de prestations juridiques destinées à leurs clients.

Cyrenza fournit une plateforme SaaS d'intelligence artificielle générative
spécialisée par verticale métier (juridique, finance, immobilier commercial,
immobilier résidentiel, assurance, conseil, marketing, opérations) avec 187+
agents spécialistes. La présente note traite spécifiquement de la verticale
juridique sur le marché français.

**Cadres réglementaires + déontologiques de référence :**

1. **Loi n° 71-1130 du 31 décembre 1971** portant réforme de certaines
   professions judiciaires et juridiques (loi fondatrice de la profession
   d'avocat)
2. **Décret n° 91-1197 du 27 novembre 1991** organisant la profession d'avocat
3. **Règlement Intérieur National (RIN)** — adopté par le Conseil National
   des Barreaux (CNB), opposable à tous les avocats français
4. **Règlement Intérieur du Barreau de Paris (RIBP)** — applicable aux
   avocats inscrits au Barreau de Paris, qui s'ajoute aux exigences du RIN
5. **Article 226-13 du Code pénal** — sanction pénale du secret
   professionnel
6. **Règlement (UE) 2016/679 (RGPD)** — règlement général sur la protection
   des données
7. **Loi n° 78-17 du 6 janvier 1978 modifiée (Loi Informatique et Libertés
   — LIL)** — implémentation française du RGPD
8. **Code monétaire et financier (CMF)** — articles L.561-1 à L.561-50
   (lutte contre le blanchiment et le financement du terrorisme — LCB-FT)
9. **Règlement (UE) 2024/1689 (AI Act)** — règlement européen sur
   l'intelligence artificielle
10. **Avis et recommandations du CNB** — y compris l'avis du CNB sur
    l'utilisation des outils d'IA dans la pratique du droit (en cours
    d'élaboration / publication progressive)

---

## 2. Cadre déontologique (RIN + RIBP + Code de déontologie)

### 2.1 Article 1 du RIN — Principes essentiels de la profession

Les avocats français exercent leur profession dans le respect des principes
essentiels de la profession définis à l'article 1.3 du RIN :

* **Indépendance** — l'avocat exerce ses fonctions avec indépendance vis-à-vis
  de tout intérêt personnel, financier, ou de tiers
* **Dignité, conscience, probité, et délicatesse**
* **Honneur, loyauté, désintéressement, confraternité**
* **Humanité, respect du contradictoire, modération, courtoisie**

Cyrenza est conçue de manière à préserver ces principes : la plateforme
fournit des outils d'aide à la décision et de production de contenu,
sans jamais se substituer au jugement professionnel de l'avocat. Les
prestations produites avec l'aide de Cyrenza demeurent l'œuvre de
l'avocat, qui en assume l'entière responsabilité professionnelle.

### 2.2 Article 2 du RIN — Secret professionnel

L'article 2 du RIN dispose que **le secret professionnel de l'avocat est
général, absolu et illimité dans le temps**. Il couvre :

* L'identité du client
* L'objet et la teneur du mandat
* Les correspondances (sauf celles portant la mention « officielle »)
* Les pièces et documents confiés
* Les notes d'entretien
* Tous les éléments dont l'avocat a connaissance dans le cadre de son
  exercice professionnel

**Conséquences pour l'utilisation de Cyrenza :**

1. **Hébergement des données dans une juridiction respectueuse du secret
   professionnel** — Cyrenza propose des options d'hébergement en France
   (région `eu-west-3` Paris) ou dans l'Union européenne (régions
   `eu-west-1` Dublin, `eu-central-1` Francfort, `eu-west-3` Paris) afin
   de minimiser l'exposition à des juridictions étrangères potentiellement
   incompatibles avec le secret professionnel français.

2. **Cloisonnement strict des données par cabinet (multi-tenancy)** —
   les données d'un cabinet ne sont jamais accessibles à un autre cabinet
   client de Cyrenza. Sécurité technique : Row-Level Security PostgreSQL
   + isolation Weaviate par tenant + chiffrement par tenant.

3. **Cloisonnement par dossier (matter-level isolation)** — au sein d'un
   même cabinet, Cyrenza permet le cloisonnement par dossier client
   (matter-based access control), permettant la mise en œuvre de
   barrières éthiques internes (ethical walls) pour les conflits d'intérêts.

4. **Pas d'utilisation des données client pour l'entraînement de modèles**
   — les données traitées par Cyrenza pour le compte d'un cabinet client
   ne sont JAMAIS utilisées pour entraîner ou améliorer les modèles de
   fondation (Anthropic Claude, OpenAI GPT, Google Gemini). Engagement
   contractuel formalisé dans le Data Processing Agreement (DPA) avec
   chaque fournisseur de modèle.

5. **Interdiction d'accès du personnel Cyrenza aux données client** — le
   personnel Cyrenza n'a pas accès aux données métier des cabinets
   clients sauf demande explicite du client à des fins de support
   technique. Toute intervention est tracée dans un journal d'audit
   inviolable.

6. **Chiffrement de bout en bout** — les données sont chiffrées au repos
   (AES-256) et en transit (TLS 1.3). Les clés de chiffrement sont gérées
   via des KMS (Google Cloud KMS / AWS KMS) avec rotation périodique.

### 2.3 Article 226-13 du Code pénal — Sanction pénale du secret

L'article 226-13 du Code pénal sanctionne d'**un an d'emprisonnement et de
15 000 euros d'amende** la violation du secret professionnel par toute
personne qui en est dépositaire « soit par état ou par profession, soit en
raison d'une fonction ou d'une mission temporaire ».

L'avocat reste personnellement responsable du respect du secret
professionnel même lorsqu'il utilise des outils technologiques tiers
(comme Cyrenza). Cyrenza fournit les garanties techniques nécessaires
pour permettre à l'avocat de respecter son obligation, mais la
responsabilité de l'utilisation conforme demeure celle de l'avocat.

**Recommandations opérationnelles pour les cabinets :**

* Désigner un référent IA (souvent le RSSI ou un associé) chargé de la
  validation des cas d'usage Cyrenza au regard du secret professionnel
* Former les avocats utilisateurs sur les bonnes pratiques (ne pas
  partager d'identifiants, ne pas exporter de données vers des outils
  tiers non validés)
* Auditer périodiquement les logs d'accès pour détecter les usages
  anormaux
* Inclure une clause d'information dans les conventions d'honoraires
  mentionnant l'utilisation d'outils d'IA dans la production de
  prestations (recommandation CNB en cours d'élaboration)

### 2.4 Avis et travaux du CNB sur l'IA juridique

Le **Conseil National des Barreaux (CNB)** a engagé des travaux sur
l'utilisation de l'intelligence artificielle dans la pratique du droit.
Les principales orientations en cours :

* **Devoir de compétence (article 1.3 RIN)** — l'avocat utilisant un outil
  d'IA doit comprendre ses limites et vérifier systématiquement les
  productions (notamment les références jurisprudentielles, les citations
  d'articles, et les analyses juridiques)
* **Devoir d'information du client** — informer le client de l'utilisation
  d'outils d'IA dans la production de la prestation (pratique encore en
  cours de codification)
* **Devoir de prudence** — ne pas confier à l'IA des tâches qui requièrent
  un jugement humain (négociation, plaidoirie, conseil stratégique)
* **Vérification systématique des productions** — l'avocat doit relire et
  vérifier toute production de l'IA avant de l'inclure dans une
  prestation client (pas de copier-coller automatique)

Cyrenza intègre des dispositifs techniques pour faciliter le respect de
ces principes :

* **Système de relecteur automatique (artifact reviewer)** — chaque
  livrable produit passe par un agent relecteur spécialisé (par exemple,
  `system-reviewer-legal-transactional` pour les actes M&A) qui vérifie
  la cohérence, les citations, et les risques de qualité avant
  délivrance à l'utilisateur
* **Marqueurs de provenance (PROV markers)** — toute affirmation
  factuelle dans un livrable Cyrenza est rattachée à sa source
  (document client, recherche jurisprudentielle, base de connaissance
  cabinet) via un marqueur cliquable, permettant à l'avocat de vérifier
  immédiatement la source
* **Avertissements de confiance (confidence indicators)** — Cyrenza
  signale visuellement les passages générés sans source fiable ou
  reposant sur des estimations

---

## 3. Protection des données personnelles (RGPD + LIL)

### 3.1 Cadre général

Cyrenza traite des données personnelles dans le cadre de la fourniture
du service. La société agit en qualité de **sous-traitant** au sens de
l'article 4 §8 du RGPD pour le compte de ses clients (cabinets d'avocats),
qui sont **responsables de traitement** au sens de l'article 4 §7.

**Bases légales du traitement :**

* Exécution du contrat (art. 6 §1 b RGPD) — fourniture du service Cyrenza
* Intérêt légitime du responsable de traitement (art. 6 §1 f RGPD) —
  amélioration du service, sécurité
* Consentement (art. 6 §1 a RGPD) — fonctionnalités optionnelles (par
  exemple, partage de feedback agrégé pour amélioration du modèle —
  uniquement si le cabinet client opte explicitement)

### 3.2 Catégories de données traitées

* **Données d'identification utilisateur** — nom, prénom, adresse e-mail
  professionnelle, fonction, cabinet
* **Données métier confiées par le client** — documents juridiques,
  notes, analyses, communications avec le client final, pièces
  procédurales (NB : certaines de ces données peuvent inclure des
  données personnelles de tiers — clients du cabinet, parties adverses,
  témoins, etc.)
* **Données techniques** — logs d'accès, métriques de performance,
  identifiants techniques de session

**Données sensibles** (art. 9 RGPD) — Cyrenza peut être amenée à traiter
des données sensibles dans le cadre de l'utilisation par les avocats
(données de santé, opinions politiques, condamnations pénales, etc.).
Le traitement de ces données est encadré par :

* Articles 22 + 27-29 LIL (régimes particuliers)
* Article L. 1110-4 du Code de la santé publique pour les données de
  santé
* Hébergement HDS (Hébergeur de Données de Santé) sur option pour les
  cabinets traitant régulièrement des contentieux médicaux

### 3.3 Localisation des données + transferts internationaux

**Régions de stockage disponibles pour les cabinets français :**

* **France (Paris)** — région `eu-west-3` (par défaut pour les nouveaux
  tenants français)
* **Allemagne (Francfort)** — région `eu-central-1`
* **Irlande (Dublin)** — région `eu-west-1`

**Transferts hors UE :**

Cyrenza s'engage à ne pas transférer les données du cabinet client hors
de l'Union européenne sans accord explicite du cabinet, à l'exception des
cas suivants :

* Appels API aux modèles de fondation (Anthropic, OpenAI, Google) — par
  défaut, Cyrenza utilise les déploiements régionaux européens des
  fournisseurs de modèles ; transferts hors UE uniquement si le modèle
  demandé n'est pas disponible en région UE et avec accord du tenant
  (paramètre `cross_border_inference_consent` au niveau tenant)
* Support technique — accès du personnel Cyrenza basé hors UE uniquement
  sur demande explicite du client + traçabilité complète

**Garanties pour les transferts hors UE (art. 46 RGPD) :**

* Clauses contractuelles types (CCT) de la Commission européenne
  (décision 2021/914)
* Évaluation d'impact des transferts (TIA — Transfer Impact Assessment)
  conformément à l'arrêt CJUE Schrems II (C-311/18, 16 juillet 2020)
* Mesures supplémentaires techniques (chiffrement de bout en bout,
  pseudonymisation où applicable)
* Pas de transfert vers les États-Unis pour les données qualifiées de
  privilégiées au sens du secret professionnel français (sauf accord
  explicite + DPA renforcé)

### 3.4 Droits des personnes concernées

Cyrenza fournit aux cabinets clients (en tant que responsables de
traitement) les outils techniques pour répondre aux droits des personnes
concernées :

* **Droit d'accès** (art. 15 RGPD) — endpoint API dédié + export GDPR
* **Droit de rectification** (art. 16 RGPD) — interface admin
* **Droit à l'effacement** (art. 17 RGPD) — endpoint `/v1/gdpr/data-purge`
  avec cascade complète + délai de réponse 30 jours (alignement RGPD ;
  réduit à 15 jours pour les cabinets en option premium)
* **Droit à la limitation** (art. 18 RGPD) — possibilité de geler le
  traitement
* **Droit à la portabilité** (art. 20 RGPD) — endpoint d'export en
  format structuré (JSON / CSV)
* **Droit d'opposition** (art. 21 RGPD) — interface utilisateur
* **Droit relatif aux décisions automatisées** (art. 22 RGPD) — Cyrenza
  ne prend pas de décisions purement automatisées produisant des effets
  juridiques sur les personnes ; toutes les productions de la plateforme
  font l'objet d'une revue humaine par l'avocat

### 3.5 Sécurité du traitement (art. 32 RGPD)

Cyrenza met en œuvre des mesures techniques et organisationnelles
appropriées pour garantir un niveau de sécurité adapté au risque :

* **Chiffrement** — AES-256 au repos ; TLS 1.3 en transit ; clés gérées
  via KMS avec rotation tous les 90 jours
* **Pseudonymisation** — où techniquement possible et compatible avec
  les besoins métier
* **Disponibilité** — SLA 99,9% ; sauvegardes quotidiennes ; PRA testé
  annuellement
* **Tests de sécurité** — pen-tests trimestriels par un tiers externe
  qualifié PASSI (Prestataire d'Audit de la Sécurité des Systèmes
  d'Information, qualification ANSSI) ; audit annuel SOC 2 Type II ;
  certification ISO 27001 + ISO 27018
* **Détection d'intrusion** — SIEM 24/7 + équipe SOC dédiée
* **Gestion des incidents** — procédure documentée + notification CNIL
  sous 72h en cas de violation (art. 33 RGPD) + notification aux
  cabinets clients sous 24h

### 3.6 Notification des violations (art. 33 + 34 RGPD)

En cas de violation de données personnelles :

* **Notification à la CNIL** — sous 72 heures à compter de la prise de
  connaissance de la violation par Cyrenza, conformément à l'article 33
  RGPD
* **Notification au cabinet client** (responsable de traitement) — sous
  24 heures à compter de la prise de connaissance, accompagnée de toutes
  les informations nécessaires pour permettre au cabinet de notifier la
  CNIL et ses propres clients
* **Notification aux personnes concernées** (art. 34 RGPD) — sous la
  responsabilité du cabinet client (responsable de traitement) avec
  l'assistance de Cyrenza

### 3.7 Délégué à la Protection des Données (DPO)

Cyrenza a désigné un Délégué à la Protection des Données (DPO) inscrit
auprès de la CNIL. Coordonnées du DPO communiquées dans le DPA signé
avec chaque cabinet client.

Le DPO Cyrenza est l'interlocuteur des DPO des cabinets clients pour
toute question liée à la protection des données.

### 3.8 Autorité de contrôle — CNIL

L'autorité de contrôle compétente pour Cyrenza en France est la
**Commission Nationale de l'Informatique et des Libertés (CNIL)**, dont
le siège est situé 3 Place de Fontenoy, 75007 Paris.

Cyrenza coopère pleinement avec la CNIL dans le cadre de ses missions
de contrôle et de sanction. Les cabinets clients conservent leur droit
de saisir la CNIL en cas de litige avec Cyrenza relatif au traitement
des données.

---

## 4. Lutte contre le blanchiment et le financement du terrorisme (LCB-FT)

### 4.1 Cadre applicable aux avocats français

Les avocats français sont assujettis aux obligations de lutte contre le
blanchiment et le financement du terrorisme (LCB-FT) dans certaines
situations professionnelles définies à l'**article L.561-3 du Code
monétaire et financier (CMF)** :

* Transactions financières ou immobilières au profit du client
* Constitution, gestion, ou administration de sociétés
* Constitution, gestion, ou administration de fiducies, trusts, ou
  structures similaires
* Création, gestion, ou administration de fonds d'investissement
* Achat ou vente de fonds de commerce, parts sociales, ou actions

L'autorité de contrôle est l'**ordre des avocats du barreau dont
l'avocat est membre** (le bâtonnier ou la commission désignée), avec
remontée à **TRACFIN** (Traitement du Renseignement et Action contre les
Circuits Financiers Clandestins, service du Ministère de l'Économie).

### 4.2 Apport de Cyrenza à la conformité LCB-FT

Cyrenza fournit aux cabinets clients des outils facilitant la mise en
œuvre des obligations LCB-FT :

* **Vérification d'identité du client (KYC)** — l'agent
  `legal-client-onboarding` peut produire des fiches KYC structurées
  intégrant les vérifications standards (PEP, sanctions, listes
  consolidées EU + ONU)
* **Évaluation des risques** — outils d'analyse pour la classification
  du risque BC/FT du client (basse / standard / élevée)
* **Documentation des diligences** — création automatique de pistes
  d'audit pour chaque diligence effectuée
* **Filtrage des sanctions** — intégration optionnelle avec les bases
  de sanctions consolidées (EU sanctions list, OFAC, ONU)

**IMPORTANT :** Cyrenza ne se substitue pas au jugement de l'avocat
quant à la qualification d'une situation comme suspecte au sens de
l'article L.561-15 CMF. La déclaration de soupçon à TRACFIN demeure
une décision de l'avocat sous le contrôle du bâtonnier (art. L.561-26
CMF — règle de filtrage par le bâtonnier).

### 4.3 Conservation des données LCB-FT

Conformément à l'article L.561-12 CMF, les avocats doivent conserver
les documents relatifs à l'identification du client et aux opérations
réalisées pendant **5 ans** à compter de la fin de la relation d'affaires.

Cyrenza configure automatiquement une période de rétention de 5 ans
pour les fiches KYC + documents de diligence LCB-FT, avec verrouillage
contre la suppression prématurée.

---

## 5. AI Act — Règlement européen 2024/1689

### 5.1 Application à Cyrenza et aux cabinets utilisateurs

Le Règlement (UE) 2024/1689 du 13 juin 2024 établissant des règles
harmonisées concernant l'intelligence artificielle (AI Act) est entré en
vigueur le 1er août 2024 avec application progressive :

* **2 février 2025** — interdictions (pratiques d'IA à risque
  inacceptable, art. 5)
* **2 août 2025** — obligations relatives aux modèles d'IA à usage
  général (art. 51-56)
* **2 août 2026** — obligations relatives aux systèmes d'IA à haut
  risque (art. 6-49)
* **2 août 2027** — application complète

**Classification de Cyrenza :**

Cyrenza est un **système d'IA à finalité générale (GPAI)** au sens de
l'article 3 §63 AI Act, fondé sur des modèles d'IA à usage général
(Anthropic Claude, OpenAI GPT, Google Gemini). En tant qu'intégrateur
(art. 25), Cyrenza assume des obligations spécifiques :

* Documentation technique (art. 53) — disponible sur demande
* Politique de respect du droit d'auteur de l'UE (art. 53 §1 c) —
  les modèles de fondation utilisés respectent les exigences EU
* Transparence sur les contenus utilisés pour l'entraînement (art. 53
  §1 d) — communiqué via les documentations des fournisseurs de modèles
* Marquage des sorties générées par IA (art. 50 §2) — Cyrenza intègre
  systématiquement un marquage des productions IA dans les métadonnées
  des artefacts livrés

**Applications à haut risque (Annexe III AI Act) :**

Certains cas d'usage des cabinets clients peuvent qualifier comme
applications à haut risque :

* **Annexe III §8 a** — Systèmes d'IA destinés à être utilisés par une
  autorité judiciaire ou en son nom pour aider à la recherche et à
  l'interprétation des faits et du droit, et à l'application de la loi
  à un ensemble concret de faits

Pour les cabinets fournissant des services aux autorités judiciaires
(par exemple, expertises judiciaires), le cabinet (en tant que
déployeur — art. 3 §4) assume des obligations supplémentaires :

* Évaluation d'impact sur les droits fondamentaux (FRIA) avant
  déploiement (art. 27)
* Surveillance humaine appropriée (art. 14)
* Documentation des incidents graves (art. 73)

Cyrenza fournit le cadre technique permettant aux cabinets de répondre
à ces obligations (logs d'usage exhaustifs, mécanismes de surveillance
humaine intégrés, signalement automatique des dérives).

### 5.2 Implémentation française de l'AI Act

La France n'a pas encore désigné définitivement l'autorité nationale de
surveillance pour l'AI Act. Coordination provisoire entre :

* **CNIL** — pour les aspects données personnelles + biométrie
* **DGE (Direction Générale des Entreprises)** — coordination ministérielle
* **ANSSI** — pour les aspects cybersécurité des systèmes IA
* **AMF + ACPR** — pour les services financiers

Cyrenza suivra l'évolution de la désignation et adaptera sa gouvernance
en conséquence.

### 5.3 Obligation d'information du client (art. 50 AI Act)

L'article 50 §1 de l'AI Act impose l'information de l'utilisateur final
sur l'utilisation d'un système d'IA. Pour les cabinets utilisateurs de
Cyrenza :

* Recommandation : inclure une mention dans les conventions d'honoraires
  ou les conditions générales du cabinet précisant l'utilisation
  d'outils d'IA dans la production des prestations
* Modèle de mention disponible en annexe des accords de service Cyrenza

---

## 6. Certifications et audits

### 6.1 Certifications en cours / acquises

* **SOC 2 Type II** — audit annuel par un cabinet indépendant ; rapport
  mis à disposition des clients sous accord de confidentialité (NDA)
* **ISO 27001:2022** — système de management de la sécurité de
  l'information ; certificat valide
* **ISO 27018:2019** — protection des données personnelles dans le cloud ;
  certificat valide
* **HDS (Hébergeur de Données de Santé)** — sur option pour les cabinets
  traitant régulièrement des contentieux médicaux ; certification ASIP
  Santé
* **SecNumCloud (qualification ANSSI)** — pour les déploiements destinés
  aux opérateurs d'importance vitale (OIV) ou opérateurs de services
  essentiels (OSE) ; en cours de qualification (cible 2027)
* **HIPAA** — alignement opérationnel pour les cabinets US-FR de droit
  de la santé ; pas de certification formelle car réglementation
  américaine

### 6.2 Audits indépendants

* **Pen-test trimestriel** — réalisé par un tiers externe qualifié PASSI ;
  rapport synthétique mis à disposition sur demande
* **Audit annuel ISO 27001 + 27018** — par organisme certificateur agréé
* **Audit SOC 2 Type II annuel** — par cabinet d'audit américain reconnu
* **Audit Shadow CISO** (sur demande) — pour les cabinets souhaitant
  compléter leurs propres procédures

---

## 7. Posture des contrôles (Control Posture)

### 7.1 Gouvernance

* Comité de direction de la sécurité (Security Steering Committee) —
  réunion trimestrielle
* Politique de sécurité de l'information formalisée + révisée annuellement
* Charte d'utilisation acceptable + formation obligatoire pour tous les
  employés Cyrenza (renouvelée annuellement)
* Politique de gestion des fournisseurs (incluant les fournisseurs de
  modèles de fondation) — évaluation initiale + revue annuelle

### 7.2 Identité et contrôle d'accès

* SSO obligatoire pour tous les accès au plan de contrôle Cyrenza
* MFA obligatoire pour tous les comptes administrateurs
* Principe du moindre privilège (least privilege) — accès strictement
  limité au besoin métier
* Revue trimestrielle des droits d'accès
* Révocation des accès dans l'heure suivant la fin de relation employé

### 7.3 Protection des données

* Chiffrement au repos AES-256 (clés managées par KMS, rotation 90 jours)
* Chiffrement en transit TLS 1.3 minimum
* Tokenisation des identifiants sensibles dans les logs
* Anonymisation/pseudonymisation des données utilisées pour le
  développement et les tests

### 7.4 Confidentialité client (Client Confidentiality)

* Multi-tenancy strict — Row-Level Security PostgreSQL + isolation
  Weaviate par tenant + chiffrement par tenant
* Cloisonnement par dossier (matter-based access control) sur option
* Pas de "machine learning sur données client" sans opt-in explicite
  + DPA spécifique

### 7.5 Barrières éthiques (Ethical Walls)

* Mécanisme natif de ethical walls / Chinese walls pour les cabinets
  multi-pratiques avec conflits potentiels
* Audit log inviolable des accès cross-matter
* Validation par administrateur du cabinet pour la levée d'une barrière

### 7.6 Gestion des incidents

* Plan de réponse aux incidents documenté + testé annuellement
* Équipe SOC 24/7
* SLA de notification — 24h aux cabinets clients ; 72h à la CNIL ;
  immédiat (< 4h) pour incidents majeurs
* Procédure de communication post-incident (root cause analysis +
  mesures correctives)

### 7.7 Audit + journalisation

* Logs d'accès complets conservés 12 mois (extensible sur demande
  jusqu'à 7 ans)
* Logs immuables (write-once) pour les opérations administratives
  critiques
* Export des logs disponible aux cabinets clients via API
* Détection d'anomalies par SIEM avec alertes temps réel

---

## 8. Représentations et garanties contractuelles

Dans le cadre du Master Service Agreement (MSA) avec les cabinets
clients, Cyrenza déclare et garantit :

1. **Conformité réglementaire** — Cyrenza respecte le RGPD, l'AI Act
   (selon le calendrier d'application), et toutes les réglementations
   françaises et européennes applicables à son activité
2. **Hébergement** — les données du cabinet sont hébergées dans la
   région choisie (par défaut France) sans transfert hors UE sauf
   accord explicite
3. **Pas de réutilisation des données** — les données du cabinet ne sont
   pas utilisées pour entraîner les modèles de fondation, ni pour
   améliorer Cyrenza pour d'autres cabinets, sans opt-in explicite
4. **Sous-traitants** — liste des sous-traitants ultérieurs (modèles de
   fondation, hébergeurs, fournisseurs de services) communiquée +
   notification préalable de tout changement
5. **Audits client** — droit du cabinet de réaliser un audit annuel
   sur Cyrenza (sur place ou à distance) avec préavis raisonnable
6. **Réversibilité** — engagement de restitution des données au format
   standard (JSON / CSV / DOCX selon nature) à la résiliation, sans
   coût supplémentaire ; suppression complète sous 30 jours après
   restitution
7. **Limitation de responsabilité** — Cyrenza assume une responsabilité
   contractuelle plafonnée selon les standards du marché SaaS B2B
   (typiquement 12 mois de redevances), avec exception pour la
   violation du secret professionnel et des données personnelles
   (responsabilité non plafonnée sauf cas de force majeure)
8. **Assurance professionnelle** — Cyrenza maintient une assurance
   responsabilité civile professionnelle + cyber + data breach avec
   plafonds adaptés au marché (montant communiqué dans le DPA)

---

## 9. Liste de vérification pour avocat-conseil externe (DRAFT review)

Ce projet doit être validé par un avocat français spécialisé en droit
du numérique + déontologie professionnelle avant mise en circulation
auprès des cabinets clients. La liste de vérification ci-dessous
identifie les points nécessitant une validation experte :

| # | Point à vérifier | Statut |
|---|---|---|
| 1 | Exactitude des références au RIN + RIBP (numérotation, contenu) | À vérifier |
| 2 | Adéquation de la mention « secret général, absolu, illimité dans le temps » avec la jurisprudence récente | À vérifier |
| 3 | Cohérence avec les positions récentes du CNB sur l'IA juridique | À vérifier |
| 4 | Exactitude des seuils + délais LCB-FT (CMF) | À vérifier |
| 5 | Validation de la structure responsable de traitement / sous-traitant pour l'utilisation de Cyrenza | À vérifier |
| 6 | Conformité de la procédure de notification CNIL (72h + délai cabinet 24h) | À vérifier |
| 7 | Exactitude des références AI Act (notamment Annexe III §8 a) | À vérifier |
| 8 | Adéquation de la mention sur les transferts hors UE post-Schrems II | À vérifier |
| 9 | Validation des recommandations opérationnelles (charte interne, formation) | À vérifier |
| 10 | Cohérence des engagements de durée de rétention LCB-FT (5 ans CMF) | À vérifier |
| 11 | Adéquation des références TRACFIN + filtrage par bâtonnier (art. L.561-26 CMF) | À vérifier |
| 12 | Conformité des certifications mentionnées (HDS sur option, SecNumCloud cible) | À vérifier |
| 13 | Validation des clauses contractuelles MSA (limitation de responsabilité, assurance) | À vérifier |
| 14 | Adéquation de la gouvernance proposée pour le suivi de la désignation de l'autorité française AI Act | À vérifier |
| 15 | Vérification de la conformité de la procédure de réversibilité (30 jours suppression post-restitution) avec les exigences ordinales | À vérifier |

---

## 10. Annexes

### Annexe A — Glossaire

* **CNB** — Conseil National des Barreaux
* **RIN** — Règlement Intérieur National (de la profession d'avocat)
* **RIBP** — Règlement Intérieur du Barreau de Paris
* **CNIL** — Commission Nationale de l'Informatique et des Libertés
* **TRACFIN** — Traitement du Renseignement et Action contre les Circuits
  Financiers Clandestins
* **DPO** — Data Protection Officer / Délégué à la Protection des Données
* **DPA** — Data Processing Agreement / Accord de traitement des données
* **PASSI** — Prestataire d'Audit de la Sécurité des Systèmes
  d'Information (qualification ANSSI)
* **HDS** — Hébergeur de Données de Santé (certification ASIP Santé)
* **SecNumCloud** — Qualification ANSSI pour le cloud souverain
* **OIV** — Opérateur d'Importance Vitale
* **OSE** — Opérateur de Services Essentiels
* **TIA** — Transfer Impact Assessment (évaluation d'impact des
  transferts post-Schrems II)
* **FRIA** — Fundamental Rights Impact Assessment (évaluation d'impact
  sur les droits fondamentaux, AI Act)

### Annexe B — Coordonnées

* **DPO Cyrenza** — communiqué dans le DPA
* **Equipe sécurité Cyrenza** — communiqué dans le contrat-cadre
* **Procédure d'urgence (incident sécurité)** — hotline 24/7 communiquée
  dans le DPA

---

## English Summary

This document is the French Legal compliance narrative for Cyrenza, the
AI platform serving law firms registered with French bars (Paris Bar +
regional bars).

**Frameworks addressed:**

1. **Profession of avocat** — Loi 71-1130 (1971) + Décret 91-1197 (1991)
   + Règlement Intérieur National (RIN) of the CNB + Règlement Intérieur
   du Barreau de Paris (RIBP)
2. **Professional secrecy** — Article 226-13 Code pénal (criminal
   sanction: 1 year prison + €15,000 fine for breach of professional
   secrecy); RIN article 2 (secret « général, absolu, illimité dans le
   temps »)
3. **Data protection** — GDPR + Loi Informatique et Libertés (LIL); CNIL
   supervisory authority; 72-hour breach notification (Cyrenza commits
   to 24-hour notification to client firms)
4. **AML** — Articles L.561-1 to L.561-50 Code monétaire et financier
   (CMF); 5-year retention of KYC documents; bâtonnier filtering before
   TRACFIN reporting (art. L.561-26 CMF)
5. **EU AI Act 2024/1689** — phased application 2025-2027; Cyrenza is a
   GPAI integrator (art. 25); Annex III §8a covers AI used by/for
   judicial authorities; FRIA + human oversight obligations apply to
   law firms acting as deployers
6. **Certifications** — SOC 2 Type II, ISO 27001:2022, ISO 27018:2019;
   HDS optional for medical-litigation firms; SecNumCloud (ANSSI) target
   2027 for OIV/OSE deployments

**Posture:**

* Multi-tenancy with PostgreSQL Row-Level Security + Weaviate per-tenant
  isolation + per-tenant encryption
* Matter-level isolation + ethical walls for conflict-of-interest
  management
* Default hosting in `eu-west-3` (Paris); options for `eu-central-1`
  (Frankfurt) and `eu-west-1` (Dublin)
* Cross-border AI inference disabled by default; opt-in via tenant
  parameter `cross_border_inference_consent`
* Foundation model providers contractually prohibited from using tenant
  data for training (Anthropic, OpenAI, Google)
* PROV markers tie every factual statement in artifacts back to source
  (vault document, web search, firm knowledge); confidence indicators
  flag low-confidence passages

**Contractual representations:**

* Hosting commitment in chosen region; no transfer outside EU without
  explicit opt-in
* No reuse of tenant data for training (foundation models OR Cyrenza
  itself)
* Annual client right-to-audit
* Reversibility — data restitution in standard formats (JSON / CSV /
  DOCX) at termination; full deletion within 30 days post-restitution
* Liability: capped at 12 months of fees (standard SaaS B2B); uncapped
  for professional secrecy + personal data breaches (subject to force
  majeure)
* Insurance: professional liability + cyber + data breach with
  market-aligned limits

**Status:** DRAFT — outside French counsel review pending. Verification
checklist (15 items) provided in section 9 for legal review.

**Date:** May 2026
