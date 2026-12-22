# Criée

Historique des prix de l'hôtel des ventes de **WoW Forever** et conseils de vente, sans scanner l'HV ni connecter son personnage.

Un robot GitHub relève l'HV grâce à l'API officielle de Blizzard (six vérifications par heure, Blizzard publiant environ une fois par heure), garde l'historique et publie un site (GitHub Pages), consultable aussi sur téléphone. Pour chaque objet, le site affiche :

- un **conseil** (« Vends maintenant », « Attends, vise X », « Vends vite », « Vends au marchand »…) tiré d'un modèle de prévision, avec son **taux de réussite réel** sur les cas passés ;
- une **veille des patchs** : les lignes des notes officielles qui touchent chaque objet, et l'effet mesuré sur son prix ;
- un **prix conseillé** et ce qu'il te reste une fois la commission payée (5 % à l'HV de faction, 15 % au Blackwater) ;
- la **courbe** sur 7, 30 ou 90 jours : prix du marché, plus bas, médiane 7 jours, ventes estimées, plancher du prix marchand ;
- **quand vendre** : prix selon l'heure et le jour de la semaine, ventes selon l'heure ;
- les **enchères en cours** (avec les « murs » de prix) et une **calculette** (commission, dépôt, comparaison avec le marchand) ;
- **Ma liste** (objets suivis), **Mouvements** (plus fortes hausses et baisses) et **Marché** (carte jour × heure).

## L'addon

[**Criee.zip**](https://yomsman33.github.io/criee/addon/Criee.zip) affiche ces prix et ces conseils en jeu : au survol d'un objet, dans une fenêtre (`/criee`) qui trie tes sacs, et par un bouton « Mettre ce prix » à l'HV. Extrais tout le zip, puis lance `Installer Criee.cmd` (PC) ou `Installer Criee Mac.command` (Mac) ; les détails sont dans `LISEZMOI.txt`.

Un addon ne peut pas aller sur Internet. L'installeur crée donc une petite tâche qui télécharge les nouveaux prix toutes les 10 minutes. En jeu, ils se rechargent tout seuls : WoW relit un addon « à la demande » sur le disque quand il le charge, une seule fois par session, d'où les 20 emplacements `Criee_MAJ01` à `Criee_MAJ20`, consommés un par un.

## Limites à connaître

- **L'historique de départ vient d'[Umbral Market](https://umbralmarket.com/forever)** (Data by Umbral Market) : prix et stock jour par jour depuis le 10 novembre 2026, importés une seule fois. Les ventes et les prix selon l'heure, eux, partent du premier relevé de Criée. Ces données ne doivent être ni revendues ni republiées comme un flux de prix. Pour s'en passer : `umbral = false` dans `config.toml`.
- **Les prévisions sont des probabilités**, apprises sur quelques semaines d'un serveur jeune. Les baisses sont bien plus sûres que les hausses, et un patch peut tout changer du jour au lendemain.
- **Les ventes sont estimées** en comparant deux relevés : une annulation peut passer pour une vente. Elles sont affichées comme des estimations.
- **Équipement à bonus aléatoire** (« of the Bear », « of the Eagle »…) : toutes les versions partagent le même numéro d'objet et sont mélangées. Pour ces objets, compare avec les enchères en jeu.
- **L'API de WoW Forever n'est pas documentée** par Blizzard : elle peut changer. Le dépôt contient un diagnostic (`Diagnostic de l'API`) pour vérifier ce qu'elle renvoie.
- Le dépôt et le site sont **publics** (c'est ce qui rend GitHub Actions et Pages gratuits). Ils ne contiennent que des prix de l'HV.
- Le dépôt est un projet de fan, non affilié à Blizzard. Les données sont soumises aux conditions d'utilisation des API Blizzard.

## Installation (environ 20 minutes, une seule fois)

### 1. Clé API Blizzard (gratuite)

1. Va sur <https://develop.battle.net/access/clients> et connecte-toi avec ton compte Battle.net.
2. **Create Client** : nom `Criee`, URL de redirection inutile (tu peux mettre `https://localhost`), coche « I do not have a service URL ».
3. Note le **Client ID** et le **Client Secret**. Ne les envoie à personne, pas même dans une conversation.

> Si le site de Blizzard affiche une erreur 500 à la création, réessaie un peu plus tard : c'est un souci connu de leur côté.

### 2. Les secrets dans GitHub

Dans le dépôt `criee` : **Settings → Secrets and variables → Actions → New repository secret**, deux fois :

| Nom | Valeur |
|---|---|
| `BLIZZARD_CLIENT_ID` | ton Client ID |
| `BLIZZARD_CLIENT_SECRET` | ton Client Secret |

### 3. Un réglage GitHub

- **Settings → Pages → Build and deployment → Source** : « GitHub Actions ».

### 4. Premier lancement

1. Onglet **Actions → Diagnostic de l'API → Run workflow**. Le journal doit montrer des milliers d'enchères pour `Alliance 111` et `Blackwater 117`. Si ce n'est pas le cas, envoie le journal (il ne contient pas tes secrets).
2. **Actions → Relevé de l'HV → Run workflow**. Ensuite, il tourne tout seul.
3. L'adresse du site s'affiche dans **Settings → Pages** (du type `https://<ton-pseudo>.github.io/criee/`).

## Réglages

Tout est dans [`config.toml`](config.toml) : région, type de serveur (`ruleset`), HV suivis et leur commission, langue des noms d'objets, durée de conservation. Pour un autre type de serveur, change `ruleset` et les `id` des HV (les correspondances sont en commentaire).

Si un marchand refuse un objet alors que le site conseille de le lui vendre, ajoute son id à `no_vendor` : la revente au marchand ne sera plus proposée.

À vérifier en jeu quand tu peux : le **dépôt** demandé pour un objet en 12, 24 et 48 h. L'estimation utilise 15 % du prix marchand par tranche de 12 h (`deposit_rate_12h`).

## Si ça s'arrête

- GitHub coupe les tâches planifiées d'un dépôt resté 60 jours sans activité. Le relevé se réactive lui-même à chaque passage pour l'éviter ; si tu reçois quand même un e-mail à ce sujet, va dans **Actions → Relevé de l'HV → Enable workflow**.
- Un relevé en échec envoie un e-mail de GitHub : clé API refusée, ou API Blizzard muette depuis plus de 6 heures. Une panne plus courte est ignorée, le passage suivant reprend tout seul.

## Comment ça marche

```
API Blizzard ──(chaque heure)──▶ criee/collect.py ──▶ branche data (historique) ──▶ criee/site.py ──▶ GitHub Pages
```

- `criee/market.py` : lecture des enchères, prix le plus bas, **prix du marché** (prix moyen des 15 % d'unités les moins chères, peu sensible aux appâts), carnet d'offres.
- `criee/sales.py` : **ventes estimées** entre deux relevés (lot entamé = vente certaine ; lot disparu alors qu'un lot moins cher est resté = annulé ; enchère qui ne pouvait pas expirer = vendue ou annulée, pondérée par son prix…).
- `criee/history.py` : import unique de l'historique d'Umbral Market.
- `criee/model.py` : prévision à 2-6 jours (retour à la normale, stock, variabilité), réentraînée à chaque relevé et notée sur des jours qu'elle n'a pas vus. Le bilan est affiché dans l'onglet Marché.
- `criee/patches.py` : lecture des notes de patch officielles et lien avec les objets.
- `criee/store.py` : historique heure par heure (14 jours), jour par jour (400 jours), profils cumulés heure / jour de la semaine. La branche `data` ne garde qu'un commit, pour que le dépôt ne grossisse pas.
- `criee/indicators.py` : médianes 7 et 30 jours, centile, tendance, variabilité, écoulement, **conseil** et **prix conseillé** (jamais sous le prix marchand + commission + dépôt).
- `criee/addon.py` et `addon/` : données pour le jeu, addon et installeurs. `tests/addon/` contient un mini-WoW qui exécute l'addon hors du jeu.
- `site/` : le site, en JavaScript sans dépendance.

Tests : `python -m pytest -q tests` (dont un test de bout en bout avec un faux serveur Blizzard). Aperçu avec des données simulées : `python tests/demo.py /tmp/data /tmp/site` puis `python -m http.server -d /tmp/site`.

## Licence

MIT.
