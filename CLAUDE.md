# CLAUDE.md

Instructions pour Claude (Claude Code, Claude Desktop). Pour utiliser zememdb dans un autre
projet, copie la section « Mémoire persistante » dans son CLAUDE.md (ou dans `~/.claude/CLAUDE.md`).

## Mémoire persistante : zememdb

Tu disposes d'une mémoire longue durée via le serveur MCP **zememdb** (outils `remember`, `recall`,
`search`, `list`, `update`, `forget`, `index`). Elle est partagée entre Claude et GitHub Copilot :
ce qu'un assistant mémorise, l'autre le retrouve. Chaque souvenir est un fichier Markdown dans
`~/.zememdb/` (ou `$ZEMEMDB_DIR`).

### Quand l'utiliser

- **Au début d'une tâche**, ou quand l'utilisateur évoque un sujet déjà traité (« comme la dernière fois »,
  un projet, une préférence) : `search` d'abord, puis `recall` sur les ids pertinents.
- **Quand tu apprends quelque chose de durable** : préférence ou correction de l'utilisateur, décision
  de projet, chemin, commande qui marche, piège résolu → `remember`.
- **Quand un souvenir est faux ou périmé** : `update` pour le corriger, `forget` s'il n'a plus lieu d'être.
  Ne crée jamais un second souvenir qui contredit le premier.

### Comment chercher

La recherche est **lexicale (BM25)** : elle ignore accents, majuscules et fautes de frappe
légères, mais ne comprend pas les synonymes. Si l'option sémantique est active (la description de
`search` parle alors de « meaning »), elle comprend aussi le sens ; les mots-clés aident quand même.
Donne donc **plusieurs mots-clés et leurs synonymes, en français et en anglais** :

- bon : `search(query="watchdog chien de garde IWDG reset redémarrage timeout")`
- mauvais : `search(query="pourquoi la carte redémarre ?")`

Filtre par tag si tu connais le domaine : `search(query="buffer taille", tags=["can"])`.
`list` donne une vue d'ensemble ; `recall()` sans argument liste les plus récents.

### Comment mémoriser

- **Un souvenir = un sujet**, rédigé pour être compris seul, sans le contexte de la conversation.
- Première ligne = titre clair (`# Watchdog du MCU STM32`), puis les faits. Dates absolues
  (« le 2026-12-01 », jamais « hier »).
- 1 à 4 **tags** courts et stables (`can`, `stm32`, `preference`) : ils pèsent lourd dans la recherche.
- Pour les préférences et corrections, ajoute le **pourquoi** (`**Pourquoi :**`) et quand l'appliquer.
- Avant de créer, cherche s'il existe déjà un souvenir sur le sujet : si oui, `update` (avec
  `append=true` pour compléter) plutôt que `remember`.

### À ne pas mémoriser

Secrets (mots de passe, jetons, clés), données personnelles sensibles, contenu temporaire propre
à la conversation, et ce que le dépôt contient déjà (code, historique git).

### Sans MCP

Si les outils MCP ne sont pas disponibles, la même mémoire s'utilise en ligne de commande :

```bash
python3 zememdb.py search "mots clés synonymes"     # Windows : rj_zememdb.bat search "…"
python3 zememdb.py recall --id <id>
python3 zememdb.py remember "# Titre\nFaits…" --tags a,b
python3 zememdb.py update <id> --content "…" --append
```

Le sommaire `~/.zememdb/INDEX.md` liste tous les souvenirs par tag.

## Développer zememdb (ce dépôt)

- Un seul fichier, `zememdb.py`, **bibliothèque standard uniquement** : n'ajoute aucune dépendance.
- Toute fonction ou méthode s'appelle `rj_<verbe>_<objet>` ; classes en PascalCase, constantes en MAJUSCULES.
- **stdout est réservé au protocole MCP** : tout journal va sur stderr.
- Écritures atomiques (fichier temporaire + `os.replace`) ; `forget` déplace vers `.trash/`, ne supprime jamais.
- Tests : `python3 -m unittest discover -s tests -p "rj_test_*.py" -v` ; ils doivent passer avant tout commit.
- Toute modification visible va dans `CHANGELOG.md` (section « Non publié »).
