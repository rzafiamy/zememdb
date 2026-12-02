# Changelog

Toutes les modifications notables de zememdb sont notées ici.
Format : [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) ; versions : [SemVer](https://semver.org/lang/fr/).

## [Non publié]

### Ajouté

- Recherche sémantique en option : embeddings et reranker d'un endpoint compatible OpenAI
  (`/embeddings`, `/rerank`), fusionnés à BM25 par rang réciproque (RRF). Activée par `--zekai`
  (réglages de ZeKai) ou `ZEMEMDB_API_URL`, `ZEMEMDB_API_KEY`, `ZEMEMDB_EMBED_MODEL`,
  `ZEMEMDB_RERANK_MODEL`. Sans configuration ou en cas de panne, retour à BM25 seul.
- Cache des vecteurs `.embeddings.json`, recalculé seulement pour les souvenirs modifiés.
- `index` indique l'état de la recherche sémantique ; la description de l'outil `search` dit au
  modèle si la recherche comprend le sens.
- Tests avec un faux endpoint local (sens, cache, sans reranker, panne, configuration).

### Modifié

- Un score de recherche inférieur à 0,01 s'affiche en notation scientifique.

## [1.0.0] - 2026-12-01

### Ajouté

- Serveur MCP stdio en un seul fichier (`zememdb.py`), Python 3.9+, bibliothèque standard uniquement ;
  protocoles MCP 2024-11-05 à 2025-11-25.
- Sept outils : `remember`, `recall`, `search`, `list`, `update`, `forget`, `index`.
- Stockage d'un souvenir par fichier Markdown avec frontmatter, dans `~/.zememdb` ou `$ZEMEMDB_DIR`.
- Recherche BM25 pondérée par champ (tags ×4, titre ×3), normalisation des accents, stemming léger
  fr/en, mots vides fr/en/mg, tolérance aux fautes (une faute près et trigrammes), bonus de récence
  et de lecture, extraits ciblés.
- Fusion automatique des quasi-doublons à la création.
- Sommaire `INDEX.md` régénéré à chaque écriture ; corbeille `.trash/` pour `forget`.
- Resynchronisation automatique après une édition des fichiers à la main.
- Ligne de commande offrant les mêmes outils.
- Lanceurs `rj_zememdb.sh` (Linux, macOS) et `rj_zememdb.bat` (Windows).
- Instructions d'usage de la mémoire pour Claude (`CLAUDE.md`) et GitHub Copilot
  (`.github/copilot-instructions.md`), exemples de configuration MCP dans `examples/`.
- Fiche de design d'une page (`docs/zememdb-design.pdf`).
- Tests unitaires (`tests/rj_test_zememdb.py`).

[Non publié]: https://github.com/rzafiamy/zememdb/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/rzafiamy/zememdb/releases/tag/v1.0.0
