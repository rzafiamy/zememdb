# zememdb

**Mémoire persistante pour assistants IA (Claude, GitHub Copilot…), sans embeddings.**
Un serveur [MCP](https://modelcontextprotocol.io) en stdio, un seul fichier Python, zéro dépendance :
chaque souvenir est un fichier Markdown lisible, éditable à la main et versionnable.

> *English summary: zememdb is a zero-dependency, single-file Python MCP server (stdio) that gives
> Claude and GitHub Copilot a shared long-term memory stored as plain Markdown files. Search is
> BM25 with accent folding, light French/English stemming and typo tolerance — no embeddings.*

![Fiche de design](docs/zememdb-design.png)

📄 Fiche de design d'une page : [`docs/zememdb-design.pdf`](docs/zememdb-design.pdf)

## Sommaire

- [Pourquoi sans embeddings ?](#pourquoi-sans-embeddings-)
- [Fonctionnalités](#fonctionnalités)
- [Prérequis](#prérequis)
- [Lancer zememdb](#lancer-zememdb) : [Linux / macOS (.sh)](#linux--macos--rj_zememdbsh) · [Windows (.bat)](#windows--rj_zememdbbat)
- [Brancher sur Claude](#brancher-sur-claude)
- [Brancher sur GitHub Copilot](#brancher-sur-github-copilot)
- [Une mémoire partagée Claude + Copilot](#une-mémoire-partagée-claude--copilot)
- [Les outils](#les-outils)
- [Ligne de commande](#ligne-de-commande)
- [Format des fichiers](#format-des-fichiers)
- [Comment marche la recherche](#comment-marche-la-recherche)
- [Option : embeddings et reranker](#option--embeddings-et-reranker)
- [Configuration](#configuration)
- [Conventions du code](#conventions-du-code)
- [Tests](#tests)
- [Limites](#limites)
- [Licence](#licence)

## Pourquoi sans embeddings ?

Pour une mémoire personnelle de quelques centaines à quelques dizaines de milliers de notes, les
embeddings coûtent plus qu'ils ne rapportent : un modèle à charger, une base vectorielle, un
recalcul à chaque modification et un stockage opaque.

zememdb mise sur une recherche lexicale bien réglée **et sur le LLM client** : c'est lui qui
reformule la requête et ajoute les synonymes. Les instructions fournies (`CLAUDE.md`,
`.github/copilot-instructions.md`) le lui demandent explicitement.

Si un endpoint d'embeddings et de reranking est à portée, zememdb sait s'en servir **en option**
(voir [Option : embeddings et reranker](#option--embeddings-et-reranker)) ; sans lui, ou s'il tombe,
il revient à cette recherche lexicale.

## Fonctionnalités

- **7 outils MCP** : `remember`, `recall`, `search`, `list`, `update`, `forget`, `index`.
- **Recherche BM25** pondérée par champ (tags ×4, titre ×3), insensible aux accents et à la casse,
  stemming léger français/anglais, mots vides fr/en/mg.
- **Tolérance aux fautes** : une faute près (ajout, oubli, substitution, inversion), et proximité en trigrammes.
- **Anti-doublon** : un souvenir quasi identique à un existant est fusionné au lieu d'être dupliqué.
- **Fichiers Markdown** avec frontmatter ; une édition à la main est prise en compte à l'appel suivant.
- **`INDEX.md`** régénéré à chaque écriture : un sommaire par tag, lisible sans MCP.
- **Sûr** : écritures atomiques, `forget` déplace dans `.trash/` au lieu d'effacer, ids vérifiés
  (pas d'accès hors du dossier).
- **Option sémantique** : embeddings + reranker d'un endpoint compatible OpenAI (par exemple les
  réglages de ZeKai), fusionnés à BM25 ; retour automatique à BM25 seul en cas d'absence ou de panne.
- **Même mémoire en ligne de commande**, pour les scripts et les agents sans MCP.
- Python 3.9+, **bibliothèque standard uniquement**, Linux, macOS et Windows.

## Prérequis

- **Python 3.9 ou plus récent.** Aucune installation de paquet.
- Récupérer le dépôt :

```bash
git clone https://github.com/rzafiamy/zememdb.git
cd zememdb
```

## Lancer zememdb

zememdb a deux modes :

| Commande | Mode |
|---|---|
| sans argument (ou `serve`) | **serveur MCP stdio** : c'est ce que lancent Claude et Copilot |
| `search`, `remember`, `recall`, `list`, `update`, `forget`, `index` | **ligne de commande** : un appel, un résultat |

En mode serveur, zememdb attend des messages JSON-RPC sur l'entrée standard : lancé à la main dans
un terminal, il semble « ne rien faire », c'est normal (`Ctrl+C` pour quitter). Ce sont les clients
MCP qui le démarrent.

### Linux / macOS : `rj_zememdb.sh`

```bash
chmod +x rj_zememdb.sh                  # une fois
./rj_zememdb.sh --version               # vérifie que Python est trouvé
./rj_zememdb.sh                         # serveur MCP stdio
./rj_zememdb.sh search "can buffer rx"   # ligne de commande
./rj_zememdb.sh --dir ~/notes/memoire list
```

Le script cherche `python3` (sinon `python`), force l'UTF-8 et relaie tous les arguments à `zememdb.py`.

### Windows : `rj_zememdb.bat`

```bat
rj_zememdb.bat --version
rj_zememdb.bat
rj_zememdb.bat search "can buffer rx"
rj_zememdb.bat --dir D:\notes\memoire list
```

Le script utilise le lanceur `py -3` s'il est installé (sinon `python`), force l'UTF-8 et relaie
tous les arguments. Les souvenirs vont par défaut dans `%USERPROFILE%\.zememdb`.

### Directement avec Python

```bash
python3 zememdb.py --help
```

## Brancher sur Claude

### Claude Code

```bash
# pour tous tes projets (recommandé pour une mémoire personnelle)
claude mcp add zememdb --scope user -- python3 /chemin/vers/zememdb/zememdb.py

# Windows
claude mcp add zememdb --scope user -- C:\chemin\vers\zememdb\rj_zememdb.bat
```

Vérifie avec `claude mcp list`, puis `/mcp` dans une session. Ajoute ensuite la section
« Mémoire persistante » de [`CLAUDE.md`](CLAUDE.md) à ton `~/.claude/CLAUDE.md` (ou au
`CLAUDE.md` du projet) : c'est elle qui dit à Claude **quand** et **comment** utiliser la mémoire.

Pour un fichier `.mcp.json` de projet, voir [`examples/claude-code.mcp.json`](examples/claude-code.mcp.json).

### Claude Desktop

Dans `claude_desktop_config.json` (menu *Paramètres → Développeur → Modifier la configuration*),
voir [`examples/claude_desktop_config.json`](examples/claude_desktop_config.json) :

```json
{ "mcpServers": { "zememdb": { "command": "python3", "args": ["/chemin/vers/zememdb/zememdb.py"] } } }
```

Sous Windows, mets le chemin de `rj_zememdb.bat` dans `command`.

## Brancher sur GitHub Copilot

### VS Code (Copilot Chat, mode Agent)

Crée `.vscode/mcp.json` dans ton projet (ou utilise *MCP: Add Server* pour la configuration
utilisateur), voir [`examples/vscode.mcp.json`](examples/vscode.mcp.json) :

```json
{
  "servers": {
    "zememdb": { "type": "stdio", "command": "python3", "args": ["/chemin/vers/zememdb/zememdb.py"] }
  }
}
```

Puis copie [`.github/copilot-instructions.md`](.github/copilot-instructions.md) dans le dossier
`.github/` de ton projet : Copilot le lit automatiquement. Dans Copilot Chat, passe en mode
**Agent** ; les outils apparaissent sous `zememdb` dans le sélecteur d'outils.

### Copilot CLI

Ajoute le serveur avec `/mcp add` dans une session, ou dans `~/.copilot/mcp-config.json`, voir
[`examples/copilot-cli.mcp-config.json`](examples/copilot-cli.mcp-config.json).

### Sans MCP

Un agent qui peut lancer des commandes utilise la [ligne de commande](#ligne-de-commande) ; il
peut aussi lire directement `~/.zememdb/INDEX.md` et les fichiers `.md`.

## Une mémoire partagée Claude + Copilot

Les deux assistants lancent le même serveur sur le **même dossier** (`~/.zememdb` par défaut) :
ce que Claude mémorise, Copilot le retrouve, et inversement. Les deux fichiers d'instructions
contiennent **le même protocole** :

1. **chercher avant** de répondre sur un sujet déjà vu, avec plusieurs mots-clés **et synonymes** fr/en ;
2. **un souvenir = un sujet**, rédigé pour être compris seul, titré, tagué, daté en absolu ;
3. **`update`** plutôt qu'un doublon, **`forget`** ce qui est faux ou périmé ;
4. **jamais** de secret ni de donnée personnelle sensible.

Pour une mémoire **par projet** plutôt que globale, donne aux deux clients le même
`ZEMEMDB_DIR` (ou `--dir`), par exemple `<projet>/.zememdb`.

## Les outils

| Outil | Arguments | Rôle |
|---|---|---|
| `remember` | `content`, `tags?`, `title?`, `id?` | Crée un souvenir. Un quasi-doublon (Jaccard ≥ 0,8) est fusionné dans l'existant. |
| `recall` | `id?` ou `query?`, `k?` | Lit en entier un souvenir (`id`) ou les `k` meilleurs (`query`). Sans argument : les plus récents. |
| `search` | `query`, `tags?`, `k?` | Ids, titres, scores et extraits ciblés. Requête vide + tags : souvenirs de ces tags. |
| `list` | `tags?`, `sort?`, `limit?`, `offset?` | Vue d'ensemble paginée, tri `recent`, `hits` ou `title`. |
| `update` | `id`, `content?`, `title?`, `tags?`, `add_tags?`, `remove_tags?`, `append?` | Modifie un souvenir ; seuls les champs donnés changent. |
| `forget` | `id` | Déplace le fichier dans `.trash/` (récupérable). |
| `index` | — | Relit tout le disque, régénère `INDEX.md`, renvoie des statistiques. |

## Ligne de commande

```bash
python3 zememdb.py remember "# Buffer RX du driver CAN\nCAN_RX_QUEUE_LEN = 32 dans can_drv.h." --tags can,driver
python3 zememdb.py search "can buffer tampon rx reception queue"
python3 zememdb.py search "" --tags can
python3 zememdb.py recall --id buffer-rx-du-driver-can
python3 zememdb.py recall --query "can buffer" -k 2
python3 zememdb.py list --sort hits --limit 20
python3 zememdb.py update buffer-rx-du-driver-can --content "Passé à 64 sur la carte rev C." --append --add-tags stm32
python3 zememdb.py forget buffer-rx-du-driver-can
python3 zememdb.py index
```

`\n` dans un argument devient un saut de ligne ; `-` lit le contenu sur l'entrée standard
(`cat note.md | python3 zememdb.py remember - --tags x`).

Code de sortie `0` si tout va bien, `1` en cas d'erreur (message sur stderr).

## Format des fichiers

```
~/.zememdb/
├── can-rx-buffer.md       un souvenir (le nom du fichier est son id)
├── watchdog-stm32.md
├── INDEX.md               sommaire généré, ne pas éditer
└── .trash/                souvenirs oubliés : can-rx-buffer.1796147106.md
```

```markdown
---
id: can-rx-buffer
title: Buffer RX du driver CAN
tags: [can, driver, stm32]
created: 2026-12-01T18:45:06+01:00
updated: 2026-12-01T18:45:06+01:00
hits: 3
---
`CAN_RX_QUEUE_LEN` vaut 32 dans `can_drv.h` : à 500 kbit/s, 16 trames perdaient
des messages pendant les rafales du calculateur moteur (relevé le 2026-11-28).
```

Tu peux créer ou modifier ces fichiers à la main : zememdb compare les dates de modification à
chaque appel et ne relit que ce qui a changé. Un fichier sans frontmatter est accepté (titre =
première ligne). Le dossier se versionne très bien avec git.

## Comment marche la recherche

1. **Normaliser** : minuscules, accents retirés (`é → e`), en gardant les positions pour les extraits.
2. **Découper** en mots, retirer les mots vides français, anglais et malgaches.
3. **Raciner** : suffixes courants retirés (`drivers`, `driver` → `driv` ; `trames` → `tram`).
4. **Corriger** un terme inconnu : voisins à une faute près (index des suppressions, façon
   SymSpell), puis voisins en trigrammes (Jaccard ≥ 0,45), avec un poids réduit.
5. **Scorer** avec BM25 (`k1 = 1,4`, `b = 0,75`) ; un mot dans les tags compte 4 fois, dans le titre 3 fois.
6. **Pondérer** par la récence (demi-vie de 60 jours) et le nombre de lectures.
7. **Extraire** le passage le plus dense en termes de la requête.

Les réglages sont des constantes en tête de `zememdb.py`.

## Option : embeddings et reranker

Avec un endpoint compatible OpenAI qui offre `/embeddings` (et, si possible, `/rerank` au format
Cohere / Jina / llama.cpp), la recherche comprend aussi le sens : « le son grésille » trouve
le souvenir sur l'audio qui « crackle », sans mot commun.

**Activer**, au choix :

```bash
# réutiliser les réglages de ZeKai (~/.config/zekai/config.toml) :
#   [model] base_url, api_key ; [memory] embedding_model, rerank_model
claude mcp add zememdb --scope user -- python3 /chemin/vers/zememdb/zememdb.py --zekai

# ou n'importe quel endpoint (Ollama, LM Studio, llama.cpp, TEI…)
export ZEMEMDB_API_URL=http://localhost:8080/v1
export ZEMEMDB_EMBED_MODEL=bge-m3
export ZEMEMDB_RERANK_MODEL=bge-reranker-v2-m3   # facultatif
export ZEMEMDB_API_KEY=...                         # facultatif
```

| Réglage | Rôle |
|---|---|
| `--zekai` ou `ZEMEMDB_ZEKAI=1` | lit l'endpoint, la clé et les deux modèles de ZeKai (`ZEKAI_BASE_URL` et `ZEKAI_API_KEY` priment, comme pour ZeKai ; `base_url` vide = endpoint Makix) |
| `ZEMEMDB_API_URL` | base de l'endpoint (`…/v1`) ; prime sur ZeKai |
| `ZEMEMDB_API_KEY` | clé envoyée en `Authorization: Bearer` ; prime sur ZeKai |
| `ZEMEMDB_EMBED_MODEL` | modèle d'embeddings ; `off` le coupe |
| `ZEMEMDB_RERANK_MODEL` | modèle de reranking ; `off` le coupe |

**Déroulé d'une recherche** (`search`, `recall` avec `query`) :

1. BM25 classe les souvenirs comme d'habitude ;
2. la requête est vectorisée, comparée (cosinus) aux vecteurs des souvenirs ;
3. les deux classements (50 premiers de chacun) sont fusionnés par rang réciproque (RRF, k = 60) ;
4. le reranker trie les 20 meilleurs candidats ;
5. un résultat est gardé si le reranker le confirme (≥ 0,01), ou si son sens se détache nettement
   (cosinus ≥ 0,80 et au moins 0,05 au-dessus de la moyenne), ou s'il partage des mots avec la
   requête sans que le reranker ne l'écarte (≥ 0,001). Les scores affichés sont alors ceux du reranker (0 à 1).

**Retour à BM25** : sans modèle configuré, rien ne change. Si l'endpoint ne répond pas (10 s au
plus), l'étape en panne est sautée pendant 5 minutes, avec un message sur stderr : sans vecteurs,
l'ordre BM25 (éventuellement reranké) ; sans reranker, la fusion RRF ; sans rien, BM25 seul.
`remember` (anti-doublon) n'appelle jamais l'endpoint.

**Vecteurs** : mis en cache dans `.embeddings.json` (à côté des souvenirs, ignoré par l'index),
recalculés seulement pour un souvenir modifié ou si le modèle change. Une recherche vectorise au
plus 8 s de souvenirs en retard ; `index` les vectorise tous et dit combien le sont.
Chaque souvenir envoyé à l'endpoint est son titre, ses tags et son corps (1 500 caractères au plus) :
**n'active l'option qu'avec un endpoint de confiance**.

## Configuration

| Réglage | Défaut | Rôle |
|---|---|---|
| `--dir DOSSIER` | — | dossier des souvenirs (prioritaire) |
| `ZEMEMDB_DIR` | `~/.zememdb` | dossier des souvenirs |

Mesures (relevé du 1er décembre 2026, 10 000 notes synthétiques de 30 à 150 mots) : indexation au
démarrage 0,69 s, vérification du disque 13 ms par appel, recherche autour de la milliseconde.

## Conventions du code

- **Un seul fichier**, `zememdb.py`, **bibliothèque standard uniquement**.
- Toute fonction et méthode s'appelle **`rj_<verbe>_<objet>`** (`rj_search`, `rj_write_index`,
  `rj_call_tool`) ; les fichiers rejouables (lanceurs, tests) portent aussi le préfixe `rj_`.
- Classes en `PascalCase` (`MemoryStore`, `Note`), constantes en `MAJUSCULES` (`DEDUP`, `HALF_LIFE`).
- **stdout est réservé au protocole MCP** ; tout journal va sur stderr.
- Écritures atomiques (`fichier.tmp` puis `os.replace`) ; rien n'est jamais supprimé définitivement.
- Les messages destinés au modèle sont courts : chaque token compte dans son contexte.
- Toute modification visible est notée dans [`CHANGELOG.md`](CHANGELOG.md).

## Tests

```bash
python3 -m unittest discover -s tests -p "rj_test_*.py" -v
```

Ils couvrent les outils, la recherche (accents, racines, fautes), l'anti-doublon, la pagination,
la corbeille, les éditions à la main, une session MCP complète en stdio, la ligne de commande et
un test de charge de 2 000 notes.

## Limites

- **Recherche lexicale** (sans l'option sémantique) : « tampon » ne trouve pas « buffer » si aucun
  des deux mots n'est dans la requête. Le LLM client doit fournir les synonymes.
- **Option sémantique** : chaque recherche fait un ou deux appels réseau (environ 0,3 s mesuré le
  2026-12-02 avec les modèles de ZeKai) ; le cosinus est calculé en Python pur, sensible au-delà de
  quelques milliers de souvenirs.
- **Index en mémoire** : confortable jusqu'à quelques dizaines de milliers de souvenirs.
- **Un processus par client** : deux clients écrivant au même instant le même souvenir, la
  dernière écriture gagne (les fichiers ne sont jamais corrompus).
- Le stemming est volontairement simple ; il vise le français et l'anglais.

## Licence

[MIT](LICENSE) © 2026 RZL.
