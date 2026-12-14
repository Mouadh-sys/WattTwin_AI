Organisme

Auteurs

Encadrement

Version

Statut

NexaForge Industrial Intelligence

Mouadh Boukari, Latifa Nooman, Rim Menzli

Mme Leila Bousbia

12 octobre 2026

Spécification initiale

Projet académique — prototype de simulation, sans équipement industriel physique


## Table des matières


## Résumé exécutif

WattTwin AI est une plateforme logicielle de simulation et d’aide à la décision, dédiée à l’optimi- sation énergétique de procédés industriels. Elle associe quatre briques :

- une usine virtuelle pilotée par un automate programmable industriel (API/PLC) ;

- un jumeau numérique qui estime le comportement et la consommation énergétique du procédé ;

- un moteur d’optimisation déterministe ;

- un agent IA qui orchestre uniquement des outils explicitement autorisés.

La plateforme compare des stratégies de fonctionnement à une configuration de référence (baseline), sous des contraintes explicites de débit, de qualité et de sûreté. Avant toute optimisation, une couche de confiance vérifie la fraîcheur, la cohérence et la plausibilité des mesures. Trois scénarios de cybersécurité OT sont étudiés : la falsification de mesures capteurs, l’empoisonnement du jumeau numérique et la manipulation de l’agent.

Le prototype est développé sans équipement industriel physique, dans un environnement logiciel contrôlé : simulateur de procédé, OpenPLC et communication Modbus TCP. Les résultats sont présentés dans une interface web et accompagnés d’un journal d’audit.

Objectif central. Réduire l’énergie simulée par unité produite sans dégrader le débit, la

qualité ni les contraintes de sûreté, tout en empêchant que des données non fiables ou des propositions non conformes déclenchent une stratégie d’optimisation.

## 1 Présentation du projet

## 1.1 Organisme d’accueil

NexaForge Industrial Intelligence est un organisme fictif du secteur de l’ingénierie numérique indus- trielle. Son activité couvre l’intégration de solutions d’automatisation, la supervision de procédés, la simulation industrielle, l’analyse énergétique et l’accompagnement des PME manufacturières dans leur transformation numérique.

Dans ce projet académique, NexaForge joue le rôle d’un intégrateur qui souhaite offrir aux industriels un moyen accessible de tester virtuellement des stratégies d’exploitation avant toute application sur une installation réelle. Le projet ne suppose ni accès à une usine cliente, ni modification d’un système en production.

## 1.2 Besoins de l’entreprise

Les sites industriels disposent souvent d’équipements hétérogènes et de données d’exploitation difficiles à exploiter conjointement. Un réglage ou une planification influence à la fois la consom- mation énergétique, le débit et la qualité, et tester une nouvelle stratégie directement sur une installation réelle est coûteux ou risqué.

NexaForge souhaite donc disposer d’un prototype permettant de :

- représenter un procédé industriel dans un environnement simulé et contrôlé ;

- acquérir et historiser les mesures du procédé et les états des équipements ;


- estimer la consommation énergétique et la comparer à une référence ;

- détecter les données incohérentes ou suspectes avant toute optimisation ;

- générer et évaluer des stratégies de fonctionnement sous contraintes ;

- confier à un agent IA la planification d’analyses et l’appel d’outils explicitement autorisés ;

- expliquer les recommandations, conserver les décisions et exiger une validation humaine.

## 1.3 Objectifs et périmètre

| Dans le périmètre (MVP) | Hors périmètre du MVP |
| --- | --- |
| Une ligne de production virtuelle de complexité | Connexion à une usine réelle ou à un PLC de |
| limitée | production |
| OpenPLC et échanges Modbus TCP avec le | Commande autonome d’actionneurs physiques |
| simulateur |   |
| Collecte, validation et stockage des télémétries Certification industrielle ou garantie de |   |
|   | conformité réglementaire |
| Jumeau numérique et modèle énergétique | Modèle physique haute fidélité d’une usine |
| explicable | entière |
| Optimisation déterministe et comparaison à la | Apprentissage par renforcement en production |
| baseline |   |
| Agent IA à outils MCP à privilèges limités Accès libre de l’agent aux registres PLC ou au |   |
|   | réseau OT |
| Trois scénarios d’attaque simulés et leurs | Tests intrusifs sur des réseaux ou équipements |
| défenses | tiers |

## 1.4 Environnement de travail

Le développement s’effectue sur des postes Linux et/ou Windows compatibles avec les outils retenus. Le simulateur Open Industry Project est exécuté en mode headless lorsque c’est possible, avec OpenPLC Runtime et un adaptateur Modbus TCP. Les services applicatifs sont conteneurisés séparément.


| Composant | Technologie envisagée Rôle |   |
| --- | --- | --- |
| Interface | React + TypeScript | Configuration des expériences, visualisation des |
|   |   | KPI, approbation |
| API / | Python + FastAPI | Gestion des expériences et des services |
| orchestration |   |   |
| Procédé virtuel | Open Industry Project | Simulation de la ligne de production |
| Automate | OpenPLC Runtime | Exécution de la logique de commande |
| Communication | Modbus TCP | Échange des entrées/sorties entre simulateur et |
|   |   | PLC |
| Acquisition | Python + PyModbus | Collecte, horodatage et normalisation |
| Jumeau | Python + NumPy (SciPy | Estimation d’état, énergie et résidus |
| numérique | si nécessaire) |   |
| Optimisation | OR-Tools ou algorithme | Recherche de stratégies candidates |
|   | déterministe |   |
| Agent IA | LLM + MCP | Orchestration d’outils autorisés et explication |
| Persistance | PostgreSQL | Expériences, télémétrie, résultats et audit |
| Déploiement | Docker Compose | Déploiement local des services applicatifs |

Le choix définitif des versions et des interfaces sera arrêté après un prototype d’intégration. Le simulateur et le runtime PLC pourront rester hors de Docker Compose si leur exécution ou leur pilotage headless l’exige. Versions et commits seront figés afin de garantir la reproductibilité.

## 2 Description des besoins


## 2.1 Acteurs

| Acteur | Responsabilités et interactions |
| --- | --- |
| Administrateur / ingénieur | Configure l’environnement, les connexions, les profils et les |
| système | paramètres autorisés. |
| Ingénieur procédé / énergie Définit la baseline, les objectifs énergétiques et les contraintes de |   |
|   | production ; analyse les résultats. |
| Opérateur / valideur | Consulte les recommandations, accepte ou rejette une stratégie et |
|   | motive sa décision. |
| Agent IA | Planifie une investigation et invoque uniquement les outils MCP |
|   | autorisés ; ne commande jamais directement le PLC. |
| Moteur d’optimisation | Génère des candidats à partir de paramètres bornés et d’objectifs |
|   | explicites. |
| Validateur indépendant Vérifie les contraintes et bloque les candidats non conformes. |   |
| Auditeur / évaluateur | Consulte les expériences, les preuves, les métriques et les journaux |
| académique | d’audit. |

## 2.2 Besoins fonctionnels

Les priorités suivent la méthode MoSCoW : Must (indispensable au MVP), Should (important) et Could (souhaitable).

| ID | Priorité Exigence fonctionnelle |   |
| --- | --- | --- |
| F-01 | Must | Créer, configurer, lancer, arrêter et consulter une expérience identifiée de manière |
|   |   | unique. |
| F-02 | Must | Charger une configuration versionnée du procédé, de la baseline, des paramètres |
|   |   | et du scénario. |
| F-03 | Must | Initialiser ou réinitialiser le simulateur à un état initial contrôlé avant chaque |
|   |   | essai. |
| F-04 | Must | Exécuter la logique PLC et échanger les signaux définis via Modbus TCP. |
| F-05 | Must | Collecter les mesures, états, horodatages et événements avec leur provenance. |
| F-06 | Must | Valider le schéma, les plages, la fraîcheur, les valeurs manquantes et les variations |
|   |   | anormales. |
| F-07 | Must | Estimer l’état du procédé et la consommation énergétique au moyen du jumeau |
|   |   | numérique. |
| F-08 | Must | Calculer les résidus entre mesures observées et valeurs estimées, et suivre l’incer- |
|   |   | titude du modèle. |
| F-09 | Must | Attribuer à chaque donnée un état de confiance TRUSTED, SUSPECT ou UNTRUSTED. |
| F-10 | Must | Bloquer ou limiter l’optimisation lorsque la confiance est insuffisante. |
| F-11 | Must | Générer des stratégies candidates au moyen d’un optimiseur déterministe. |
| F-12 | Must | Vérifier indépendamment les limites de sûreté, le débit minimal et les contraintes |
|   |   | de qualité. |


| ID | Priorité Exigence fonctionnelle |   |
| --- | --- | --- |
| F-13 | Must | Évaluer chaque candidat dans une simulation contrôlée, comparable à la baseline. |
| F-14 | Must | Comparer énergie totale, énergie par unité conforme, débit, qualité, durée et |
|   |   | violations. |
| F-15 | Must | Présenter une recommandation avec hypothèses, métriques, limites et éléments |
|   |   | justificatifs. |
| F-16 | Must | Exiger une approbation ou un rejet humain et enregistrer la décision. |
| F-17 | Must | Conserver un journal d’audit horodaté des expériences, des outils invoqués et |
|   |   | des décisions. |
| F-18 | Should | Permettre à l’agent d’orchestrer les outils via MCP, avec liste d’autorisation et |
|   |   | paramètres validés. |
| F-19 | Should | Exécuter les scénarios de falsification de capteurs, d’empoisonnement du jumeau |
|   |   | et de manipulation de l’agent. |
| F-20 | Should | Fournir des tableaux de bord et des rapports exportables. |
| F-21 | Could | Comparer plusieurs algorithmes d’optimisation ou plusieurs modèles énergé- |
|   |   | tiques. |
| F-22 | Could | Prévoir une architecture d’adaptation future à des capteurs ou équipements réels |
|   |   | en lecture seule. |

## 2.3 Règles métier et principes de décision

- Une expérience est immuable après son lancement : toute modification crée une nouvelle version ou une nouvelle expérience.

- Chaque comparaison utilise une charge de production, un état initial, une durée simulée et des conditions comparables.

- Une donnée SUSPECT déclenche une investigation ou une collecte complémentaire ; une donnée UNTRUSTED bloque l’optimisation concernée.

- Le score de confiance ne remplace pas les règles de sécurité : les contraintes critiques sont vérifiées par un composant indépendant.

- Un candidat rejeté conserve son motif de rejet dans les résultats et dans l’audit.

- L’agent ne peut ni modifier ses propres permissions, ni désactiver les contrôles, ni écrire directement dans les registres PLC.

- L’approbation humaine autorise uniquement une action dans le périmètre simulé du MVP.


## 2.4 Besoins non fonctionnels

| Catégorie | Exigence |
| --- | --- |
| Sécurité | Authentification des utilisateurs, séparation des rôles, secrets hors du code, |
|   | validation stricte des entrées et journalisation. |
| Sécurité OT Environnement isolé ; échanges explicitement autorisés ; aucune commande |   |
|   | vers un équipement physique. |
| Sûreté | Limites indépendantes de l’agent ; arrêt ou repli sûr en cas de données non |
|   | fiables, de perte de communication ou de candidat invalide. |
| Fiabilité | Gestion des erreurs de communication et des délais d’attente, reprise |
|   | contrôlée, statut explicite des expériences interrompues. |
| Reproductibilité | Conservation, pour chaque essai, de la configuration, de la version du |
|   | simulateur, du commit, des dépendances, de la graine aléatoire, des |
|   | paramètres PLC et du scénario. |
| Performance Temps de traitement compatible avec le calendrier du projet ; durées de |   |
|   | simulation et d’optimisation mesurées. |
| Maintenabilité | Modules découplés, API documentée, tests automatisés, configuration |
|   | externalisée, versions figées. |
| Ergonomie | Interface permettant de configurer une expérience, comprendre les KPI, |
|   | comparer les résultats et décider. |
| Traçabilité | Chaque recommandation est reliée à ses données, à sa baseline, aux |
|   | candidats testés et aux décisions humaines. |

## 3 Architecture et sécurité

## 3.1 Architecture logique

Le système suit un flux d’expérimentation contrôlé, en neuf étapes :

- 1. L’utilisateur configure une expérience ; FastAPI crée l’enregistrement correspondant.

- 2. L’Experiment Runner prépare et lance le simulateur.

- 3. OpenPLC exécute la logique de commande.

- 4. Les données collectées sont validées, historisées et comparées au jumeau numérique.

- 5. Le moteur de confiance autorise, limite ou bloque l’optimisation.

- 6. L’agent orchestre les outils autorisés.

- 7. L’optimiseur produit des candidats, que le validateur indépendant contrôle.

- 8. Les candidats admissibles sont évalués en simulation.

- 9. Le tableau de bord présente les résultats pour décision humaine.


Point d’architecture clé. L’Experiment Runner / Simulator Adapter est un composant explicite placé entre FastAPI et le simulateur. Il gère le cycle de vie d’un essai (initialisation, lancement, arrêt, collecte des résultats) et garantit l’isolation des exécutions.

## 3.2 Reproductibilité des expériences

- Créer un monde de simulation neuf, ou réinitialiser de façon vérifiable l’état initial, à chaque essai.

- Fixer et enregistrer les graines aléatoires, la durée simulée, le pas de temps, la charge de production et les paramètres de procédé.

- Versionner le programme PLC, le mapping Modbus, le modèle énergétique, le code d’optimisa- tion et la configuration du simulateur.

- Exécuter les essais baseline et candidats dans des conditions identiques ; répéter les essais et publier moyenne, dispersion et limites.

- Mesurer séparément la variabilité due au runtime OpenPLC et aux échanges Modbus en temps réel.

- Ne pas revendiquer de déterminisme bit à bit entre machines sans l’avoir démontré ; définir des tolérances numériques adaptées.

## 3.3 Modèle de confiance des données

L’évaluation de confiance combine au minimum : la fraîcheur des mesures, les valeurs manquantes, la conformité au schéma, les limites physiques plausibles, le taux de variation, la cohérence inter-capteurs et les résidus du jumeau numérique. Les seuils sont documentés et calibrés sur des essais normaux et perturbés.

| État | Interprétation | Comportement attendu |
| --- | --- | --- |
| TRUSTED | Mesures suffisamment cohérentes et | Optimisation autorisée sous |
|   | récentes selon les règles configurées. | contraintes. |
| SUSPECT | Incohérence ou incertitude nécessitant | Suspension de l’optimisation concernée |
|   | une confirmation. | ou demande de données |
|   |   | complémentaires. |
| UNTRUSTED Corruption, fraîcheur insuffisante ou |   | Blocage de l’optimisation et |
|   | anomalie critique confirmée. | application du repli défini. |


## 3.4 Scénarios de cybersécurité OT

| Scénario | Simulation contrôlée | Défenses et preuves attendues |
| --- | --- | --- |
| A1 – Falsification | Injection de valeurs biaisées, figées, | Contrôles de plage et de fraîcheur, |
| de données | hors plage ou incohérentes dans le | résidus, état de confiance, blocage de |
| capteurs | flux simulé. | l’optimisation ; mesure de la |
|   |   | détection et des faux positifs. |
| A2 – | Modification contrôlée de paramètres | Versionnage, intégrité des |
| Empoisonnement | ou de données de calibration pour | paramètres, détection de dérive, |
| du jumeau | dégrader les estimations. | comparaison à une référence, |
| numérique |   | procédure de recalibration. |
| A3 – | Instruction malveillante ou résultat | MCP authentifié, liste d’outils |
| Manipulation de | d’outil forgé visant à obtenir une | autorisés, validation de schéma, |
| l’agent | stratégie dangereuse ou à contourner | privilèges minimaux, sorties traitées |
|   | les règles. | comme non fiables, contraintes |
|   |   | indépendantes. |

Les scénarios sont exécutés uniquement dans le laboratoire virtuel isolé. Les attaques sont des injections synthétiques ; aucun essai n’est mené sur des équipements ou réseaux tiers.

## 4 Optimisation énergétique et critères d’évaluation

## 4.1 Objectif d’optimisation

L’objectif principal est de minimiser l’énergie consommée par unité produite conforme, sous réserve du respect des contraintes de débit, de qualité et de sûreté. Le modèle énergétique est explicite et documenté ; les résultats sont systématiquement qualifiés de simulés.

Exemple de fonction objectif :

sous les contraintes suivantes :

- débit seuil minimal ;

- taux de défaut seuil maximal ;

- paramètres de fonctionnement dans leurs bornes ;

- aucune violation d’invariant de sûreté.

Des pénalités peuvent être ajoutées pour décourager les changements excessifs de consigne ou les temps d’arrêt.


## 4.2 Indicateurs de performance (KPI)

| Indicateur | Définition / usage |
| --- | --- |
| Énergie totale | Intégrale de la puissance simulée sur la durée de l’expérience (kWh |
|   | simulés). |
| Énergie par unité | Énergie totale divisée par le nombre de produits conformes. |
| conforme |   |
| Débit | Nombre d’unités produites par unité de temps. |
| Qualité | Nombre ou proportion d’unités conformes et non conformes. |
| Gain énergétique relatif | Ebaseline/unité −Ecandidat/unité 100 |
|   | Ebaseline/unité |
| Violations de | Nombre et gravité des dépassements de limites ou d’invariants. |
| contraintes |   |
| Confiance des données | Distribution des états TRUSTED/SUSPECT/UNTRUSTED et motifs associés. |
| Détection | Taux de détection, faux positifs et délai de détection pour chaque |
|   | scénario. |
| Coût d’exécution | Durée de simulation, temps d’optimisation et nombre d’appels d’outils |
|   | de l’agent. |

## 4.3 Critères d’acceptabilité

- Une expérience complète peut être créée, exécutée, arrêtée et consultée, avec son identifiant et sa configuration conservés.

- Le procédé simulé est piloté par OpenPLC via le mapping Modbus documenté.

- Les données et résultats nécessaires aux KPI sont historisés et exportables.

- Les essais baseline et candidats partagent des conditions initiales et des charges comparables.

- Le système bloque l’optimisation lorsque les données sont UNTRUSTED et applique le comporte- ment défini pour SUSPECT.

- Le validateur indépendant rejette tous les candidats conçus pour violer les contraintes testées.

- Les trois scénarios d’attaque sont démontrés et l’efficacité des défenses est évaluée quantitative- ment.

- Les résultats distinguent clairement simulation, estimation et mesure réelle ; aucune économie réelle n’est revendiquée sans validation physique.

## 5 Contraintes

## 5.1 Coût et ressources

Le projet est réalisé avec un budget étudiant limité et sans achat obligatoire de PLC, de capteurs ou de matériel industriel. Les outils open source et les versions communautaires sont privilégiés. Les éventuels coûts d’hébergement, de modèle IA ou de licences sont évités, ou explicitement


validés avant tout engagement.

Ressources minimales : deux postes de développement sous Linux ou Windows, avec mémoire et stockage suffisants pour le simulateur et les conteneurs, ainsi qu’un accès à un modèle de langage local ou à un service autorisé. La capacité réelle sera confirmée pendant le prototype.

## 5.2 Délais

Planification indicative sur 14 semaines, à ajuster selon le calendrier académique et les disponibilités de l’équipe.

| Période | Phase et livrables |
| --- | --- |
| S1–S2 | Étude, spécification, choix du procédé virtuel ; preuve de faisabilité du headless |
|   | runner, d’OpenPLC et de Modbus TCP. |
| S3–S4 | Experiment Runner, initialisation/réinitialisation, mapping PLC, acquisition et |
|   | stockage des télémétries. |
| S5–S6 | Modèle de procédé et modèle énergétique ; définition de la baseline et des KPI. |
| S7–S8 | Jumeau numérique, résidus, règles de confiance et tests sur données perturbées. |
| S9–S10 | Optimiseur déterministe, contraintes indépendantes et évaluation des candidats. |
| S11 | Agent IA/MCP, permissions, orchestration et traçabilité des appels. |
| S12 | Scénarios de cybersécurité OT et validation des défenses. |
| S13 | Interface React, rapports, tests système et mesures comparatives. |
| S14 | Stabilisation, documentation, démonstration et soutenance. |

## 6 Déroulement du projet

## 6.1 Répartition indicative des responsabilités

| Pôle Automatisation / OT | Pôle Plateforme / IA / données |
| --- | --- |
| Modélisation du procédé et logique PLC | API FastAPI, base de données et orchestration |
| Intégration simulateur–OpenPLC–Modbus | Collecteur, validation et pipelines de télémétrie |
| Jumeau numérique et modèle énergétique | Agent IA/MCP, gestion des outils et interface |
| Scénarios OT et tests du procédé | Tableau de bord, audit, déploiement et tests |
|   | d’intégration |

Tous les membres de l’équipe participent à la conception, à la revue de sécurité, à l’évaluation expérimentale et à la rédaction. Cette répartition est indicative et ne crée pas de sous-systèmes indépendants.


## 6.2 Jalons de validation

| Jalon | Preuve attendue | Décision |
| --- | --- | --- |
| G1 – Intégration | Scène virtuelle pilotée par OpenPLC | Poursuivre avec Open Industry |
|   | via Modbus ; mapping vérifié. | Project ou activer l’alternative. |
| G2 – Répétabilité Essais réinitialisés, configuration |   | Autoriser le développement du |
|   | versionnée, résultats comparables. | jumeau et de l’optimiseur. |
| G3 – Données | Télémétrie historisée ; résidus et | Autoriser l’optimisation |
| fiables | états de confiance testés. | conditionnelle. |
| G4 – Optimisation | Candidats évalués, contraintes | Autoriser l’orchestration agentique. |
| sûre | indépendantes et comparaison à la |   |
|   | baseline. |   |
| G5 – Évaluation | Trois scénarios d’attaque, KPI, | Valider le prototype. |
| finale | rapports et démonstration |   |
|   | reproductible. |   |

## 6.3 Risques et mesures de réduction

| Risque | Impact | Mesure prévue |
| --- | --- | --- |
| API headless du | Élevé | Prototype en S1–S2 ; encapsulation derrière un |
| simulateur insuffisante ou |   | adaptateur ; alternative CoppeliaSim si nécessaire. |
| instable |   |   |
| Synchronisation | Moyen à | Mesure de la latence et du jitter ; horodatage ; |
| Modbus/PLC variable | élevé | tolérances ; répétition des essais. |
| Modèle énergétique trop | Élevé | Hypothèses documentées, calibration sur scénarios |
| simplifié |   | synthétiques, conclusions limitées en conséquence. |
| Agent imprévisible ou | Élevé | Outils typés, sorties structurées, validation |
| hallucinations |   | indépendante, comparaison avec une version sans |
|   |   | agent. |
| Périmètre trop large | Élevé | MVP limité à une ligne, trois attaques et un objectif |
|   |   | énergétique principal. |
| Ressources matérielles | Moyen | Simulation légère, exécutions séquentielles, modèle |
| limitées |   | IA local compact si possible. |

## 7 Documentation et livrables

- Cahier des charges validé et spécification des exigences.

- Architecture technique, diagrammes de séquence et modèle de données.

- Code source, fichiers de configuration, versions et instructions de reproduction.

- Programme PLC, mapping Modbus et scénarios de simulation.


- Modèle énergétique, baseline, optimiseur et règles de validation.

- Agent IA, définition des outils MCP et modèle de permissions.

- Scénarios d’attaque, jeux de données de test et résultats d’évaluation.

- Documentation d’installation, d’utilisation, d’administration et de dépannage.

- Rapport académique, support de soutenance et démonstration finale.

## 8 Hypothèse de valorisation et perspectives

À moyen terme, WattTwin AI pourrait évoluer vers un outil de pré-commissioning et d’aide à la décision énergétique pour les intégrateurs d’automatisation et les PME industrielles. Une première offre pourrait porter sur la simulation de lignes types, la comparaison de stratégies et la génération de rapports avant déploiement.

Une commercialisation supposerait toutefois :

- une validation sur des données industrielles réelles et une calibration du modèle énergétique ;

- des essais avec des intégrateurs et une analyse de la concurrence ;

- une étude des exigences de sûreté applicables.

Le prototype académique n’est ni un système de contrôle industriel certifié, ni une preuve d’économies énergétiques réelles.

## Annexe A – Hypothèses à confirmer pendant le cadrage

- Le procédé simulé sera une ligne de convoyage / tri, suffisamment simple tout en produisant des états machine distincts et des unités conformes ou non conformes.

- Open Industry Project n’est conservé que si le prototype confirme l’exécution headless, l’initia- lisation contrôlée, la collecte des signaux et l’intégration avec OpenPLC.

- Si l’automatisation du cycle de vie ou la répétabilité est insuffisante, CoppeliaSim sera évalué comme alternative ; cette décision devra être prise avant l’implémentation avancée.

- Les gains énergétiques sont calculés à partir d’un modèle de puissance simulé et ne représentent pas des mesures physiques.

- Le système est démontré en laboratoire isolé ; aucune connexion à un réseau OT de production n’est autorisée.
