#!/usr/bin/env python3
"""
zememdb : mémoire persistante pour assistants IA (Claude, GitHub Copilot…), sans embeddings.

Un serveur MCP en stdio, écrit en Python 3.9+ avec la bibliothèque standard uniquement.
Un souvenir = un fichier Markdown lisible et éditable à la main.

Outils MCP : remember · recall · search · list · update · forget · index
Stockage   : --dir DOSSIER, sinon $ZEMEMDB_DIR, sinon ~/.zememdb
Recherche  : BM25 pondéré par champs (titre, tags, corps)
             + normalisation (minuscules, sans accents) + stemming léger fr/en
             + tolérance aux fautes (trigrammes) + bonus récence / usage.

Usage :
    python3 zememdb.py                      serveur MCP stdio (défaut)
    python3 zememdb.py search "requête"     même outils en ligne de commande
    python3 zememdb.py remember "texte" --tags a,b
    python3 zememdb.py recall [--id ID | --query Q]
    python3 zememdb.py list [--tags a] [--sort recent|hits|title]
    python3 zememdb.py update ID [--content T] [--tags a,b] [--add-tags c] [--append]
    python3 zememdb.py forget ID
    python3 zememdb.py index                rescan complet + régénère INDEX.md

Conventions du code (voir README.md § Conventions) :
    - toute fonction et méthode s'appelle rj_<verbe>_<objet> ;
    - les classes sont en PascalCase, les constantes en MAJUSCULES ;
    - stdout est réservé au protocole MCP, tout journal va sur stderr.

Licence MIT, © 2026 RZL.
"""
from __future__ import annotations

import argparse
import heapq
import json
import math
import os
import re
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from functools import lru_cache

NAME, VERSION = "zememdb", "1.0.0"
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_DIR = "~/.zememdb"
INDEX_FILE = "INDEX.md"      # sommaire généré, jamais indexé comme souvenir

K1, B = 1.4, 0.75               # paramètres BM25
W_TITLE, W_TAGS = 3, 4          # poids des champs (multiplicateur de tf)
FUZZY_MIN, FUZZY_W = 0.45, 0.6  # seuil Jaccard des trigrammes / poids d'un terme approché
EDIT1_SCORE = 0.8               # similarité attribuée à un terme à une faute près
DEDUP = 0.8                     # Jaccard au-delà duquel remember met à jour au lieu de créer
HALF_LIFE = 60 * 86400          # demi-vie du bonus de récence (secondes)

# ───────────────────────────── texte ─────────────────────────────


class FoldTable(dict):
    """Table pour str.translate : minuscule + sans accent, 1 car. -> 1 car. (offsets préservés)."""

    def __missing__(self, o):
        c = chr(o)
        base = next((x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x)), c)
        low = base.lower()
        self[o] = r = low if len(low) == 1 else base
        return r


FOLD = FoldTable()
WORD = re.compile(r"[^\W_]+")
STOP = frozenset("""
le la les un une des du de et ou mais donc ni car au aux en dans par pour sur sous avec sans
ce cet cette ces se sa son ses mon ma mes ton ta tes notre nos votre vos leur leurs
je tu il elle on nous vous ils elles me te lui que qui quoi dont est sont etre ete
avoir ai as avons avez ont ne pas plus tres comme si tout tous toute toutes aussi qu
the an and or but of to in on at by for with without from as is are was were be been
it its this that these those you he she we they my your our their not no do does did
so if then than there here what which who how when where why will would can could should
ny sy ary dia fa ka no izay amin ho any eto teo ireo io ilay
""".split())
SUFFIXES = sorted(set("""
issements issement ations ation ements ement ments ment ances ance ences ence ites ite
euses euse eurs eur eux ives ive ingly ings ing ers er ies es ed s e y
""".split()), key=len, reverse=True)


def rj_fold(s: str) -> str:
    return s.translate(FOLD)


@lru_cache(maxsize=1 << 16)
def rj_stem(w: str) -> str:
    if len(w) > 4 and not w.isdigit():
        for suf in SUFFIXES:
            if w.endswith(suf) and len(w) - len(suf) >= 3:
                return w[: -len(suf)]
    return w


def rj_tokens(text: str) -> list[str]:
    return [rj_stem(w) for w in WORD.findall(rj_fold(text))
            if (len(w) > 1 or w.isdigit()) and w not in STOP]


def rj_grams(t: str) -> set[str]:
    s = f"${t}$"
    return {s[i:i + 3] for i in range(len(s) - 2)}


def rj_deletes(t: str) -> set[str]:
    """Variantes à une lettre supprimée (SymSpell) : rattrape ajout, oubli, substitution, inversion."""
    return {t[:i] + t[i + 1:] for i in range(len(t))} | {t}


def rj_now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def rj_to_ts(s: str, default: float) -> float:
    try:
        return datetime.fromisoformat(s).timestamp()
    except (TypeError, ValueError):
        return default


def rj_norm_tags(tags) -> list[str]:
    if isinstance(tags, str):
        tags = tags.split(",")
    out: list[str] = []
    for t in tags or []:
        t = re.sub(r"[^\w.-]+", "-", rj_fold(str(t)).strip()).strip("-")
        if t and t not in out:
            out.append(t)
    return out


def rj_slugify(s: str, n: int = 40) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", rj_fold(s)).strip("-")
    if len(s) > n:  # coupe sur une limite de mot
        s = s[:n + 1].rsplit("-", 1)[0] if "-" in s[:n + 1] else s[:n]
    return s or "note"


def rj_first_line(text: str) -> str:
    for line in text.splitlines():
        line = line.strip().lstrip("#").strip()
        if line:
            return line[:80]
    return "note"


def rj_oneline(s: str) -> str:
    return " ".join(s.split())


def rj_parse_markdown(text: str) -> tuple[dict, str]:
    """Sépare le frontmatter (clé: valeur) du corps Markdown."""
    meta, body = {}, text
    if text.startswith("---\n"):
        end = text.find("\n---", 3)
        if end != -1:
            for line in text[4:end].splitlines():
                k, sep, v = line.partition(":")
                if sep:
                    meta[k.strip().lower()] = v.strip()
            body = text[end + 4:].lstrip("\n")
    return meta, body

# ───────────────────────────── stockage ─────────────────────────────


class Note:
    """Un souvenir : métadonnées + corps + statistiques d'index."""
    __slots__ = ("id", "path", "mtime", "title", "tags", "created", "updated",
                 "hits", "body", "tf", "length", "ts")

    def __init__(self, id, path, title, tags, created, updated, hits, body, mtime=0):
        self.id, self.path, self.mtime = id, path, mtime
        self.title, self.tags, self.body = title, tags, body
        self.created, self.updated, self.hits = created, updated, hits
        self.tf: Counter = Counter()
        self.length, self.ts = 0, 0.0

    def rj_render(self) -> str:
        return (f"---\nid: {self.id}\ntitle: {rj_oneline(self.title)}\ntags: [{', '.join(self.tags)}]\n"
                f"created: {self.created}\nupdated: {self.updated}\nhits: {self.hits}\n---\n"
                f"{self.body.strip()}\n")


class MemoryStore:
    """Index BM25 en mémoire, synchronisé avec les fichiers .md du dossier."""

    def __init__(self, root: str):
        self.root = os.path.abspath(os.path.expanduser(root))
        self.trash = os.path.join(self.root, ".trash")
        self.notes: dict[str, Note] = {}
        self.post: dict[str, dict[str, int]] = defaultdict(dict)   # terme -> {id: tf}
        self.tri: dict[str, set[str]] = defaultdict(set)           # trigramme -> termes
        self.dels: dict[str, set[str]] = defaultdict(set)          # variante -1 lettre -> termes
        self.total = 0
        os.makedirs(self.root, exist_ok=True)
        self.rj_sync()

    def rj_path(self, id: str) -> str:
        return os.path.join(self.root, id + ".md")

    # ── index ──
    def rj_unindex(self, id: str):
        n = self.notes.pop(id, None)
        if n:
            self.total -= n.length
            for t in n.tf:
                p = self.post.get(t)
                if p is not None:
                    p.pop(id, None)
                    if not p:
                        del self.post[t]

    def rj_index(self, n: Note):
        self.rj_unindex(n.id)
        tf = Counter(rj_tokens(n.body))
        for t in rj_tokens(n.title):
            tf[t] += W_TITLE
        for t in rj_tokens(" ".join(n.tags)):
            tf[t] += W_TAGS
        n.tf, n.length = tf, sum(tf.values())
        n.ts = rj_to_ts(n.updated, n.mtime / 1e9)
        self.notes[n.id] = n
        self.total += n.length
        for t, c in tf.items():
            p = self.post[t]
            if not p and len(t) >= 3:
                for g in rj_grams(t):
                    self.tri[g].add(t)
                if len(t) >= 4:
                    for v in rj_deletes(t):
                        self.dels[v].add(t)
            p[n.id] = c

    def rj_load(self, id: str, path: str, mtime: int):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                meta, body = rj_parse_markdown(f.read())
        except OSError:
            self.rj_unindex(id)
            return
        fallback = datetime.fromtimestamp(mtime / 1e9).astimezone().isoformat(timespec="seconds")
        try:
            hits = int(meta.get("hits", 0))
        except ValueError:
            hits = 0
        tags = meta.get("tags", "").strip("[]").replace("'", "").replace('"', "")
        n = Note(id, path, meta.get("title") or rj_first_line(body), rj_norm_tags(tags),
                 meta.get("created", fallback), meta.get("updated", fallback), hits, body, mtime)
        self.rj_index(n)

    def rj_sync(self):
        """Resynchronise l'index avec le disque (ne relit que les fichiers modifiés)."""
        seen = set()
        with os.scandir(self.root) as it:
            for e in it:
                if (e.name.endswith(".md") and not e.name.startswith(".")
                        and e.name != INDEX_FILE and e.is_file()):
                    id = e.name[:-3]
                    seen.add(id)
                    m = e.stat().st_mtime_ns
                    n = self.notes.get(id)
                    if n is None or n.mtime != m:
                        self.rj_load(id, e.path, m)
        for id in self.notes.keys() - seen:
            self.rj_unindex(id)

    def rj_write(self, n: Note, reindex: bool = True):
        """Écriture atomique (fichier temporaire + os.replace)."""
        tmp = f"{n.path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(n.rj_render())
        os.replace(tmp, n.path)
        n.mtime = os.stat(n.path).st_mtime_ns
        if reindex:
            self.rj_index(n)

    # ── recherche ──
    def rj_expand(self, qterms: list[str]) -> dict[str, float]:
        """Termes connus gardés tels quels ; un terme inconnu est remplacé par ses voisins :
        à une faute près (index des suppressions) ou proches en trigrammes."""
        out: dict[str, float] = {}
        for q in qterms:
            if q in self.post:
                out[q] = max(out.get(q, 0), 1.0)
            elif len(q) >= 3:
                gq = rj_grams(q)
                shared = Counter(t for g in gq for t in self.tri.get(g, ()))
                best = {}
                for t, s in shared.items():
                    if t in self.post:
                        j = s / (len(gq) + len(rj_grams(t)) - s)
                        if j >= FUZZY_MIN:
                            best[t] = j
                if len(q) >= 4:
                    for v in rj_deletes(q):
                        for t in self.dels.get(v, ()):
                            if t in self.post:
                                best[t] = max(best.get(t, 0), EDIT1_SCORE)
                for j, t in heapq.nlargest(2, ((j, t) for t, j in best.items())):
                    out[t] = max(out.get(t, 0), j * FUZZY_W)
        return out

    def rj_search(self, query: str, k: int, tags=None) -> list[tuple[float, Note, set]]:
        tags = rj_norm_tags(tags)
        keep = (lambda n: all(t in n.tags for t in tags)) if tags else (lambda n: True)
        q = self.rj_expand(rj_tokens(query or ""))
        if not q:  # pas de requête exploitable : filtre par tags, plus récents d'abord
            if not tags:
                return []
            pool = [n for n in self.notes.values() if keep(n)]
            return [(0.0, n, set()) for n in heapq.nlargest(k, pool, key=lambda n: n.ts)]
        count = len(self.notes)
        avg = self.total / count if count else 1.0
        scores: dict[str, float] = defaultdict(float)
        for term, w in q.items():
            p = self.post[term]
            idf = math.log(1 + (count - len(p) + 0.5) / (len(p) + 0.5))
            for id, tf in p.items():
                dl = self.notes[id].length
                scores[id] += w * idf * tf * (K1 + 1) / (tf + K1 * (1 - B + B * dl / avg))
        now = time.time()
        ranked = []
        for id, s in scores.items():
            n = self.notes[id]
            if keep(n):
                boost = 1 + 0.1 * math.log1p(n.hits) + 0.2 * 0.5 ** (max(0, now - n.ts) / HALF_LIFE)
                ranked.append((s * boost, n))
        return [(s, n, set(q)) for s, n in heapq.nlargest(k, ranked, key=lambda x: x[0])]

    @staticmethod
    def rj_snippet(n: Note, qset: set, width: int = 220) -> str:
        """Extrait centré sur la zone la plus dense en termes de la requête."""
        body, pos = n.body, []
        if qset:
            for m in WORD.finditer(rj_fold(body)):
                if rj_stem(m.group()) in qset:
                    pos.append(m.start())
                    if len(pos) >= 64:
                        break
        start = 0
        if pos:
            span = int(width * 0.8)
            best = max(pos, key=lambda p: sum(1 for x in pos if p <= x < p + span))
            start = max(0, best - 40)
        s = rj_oneline(body[start:start + width])
        return ("…" if start else "") + s + ("…" if start + width < len(body) else "")

    def rj_near_duplicate(self, content: str):
        new = set(rj_tokens(content))
        if not new:
            return None
        for _, n, _ in self.rj_search(content[:2000], 3):
            old = set(rj_tokens(n.body))
            if len(new & old) / len(new | old) >= DEDUP:
                return n
        return None

    def rj_full(self, n: Note) -> str:
        n.hits += 1
        self.rj_write(n, reindex=False)
        tags = " ".join("#" + t for t in n.tags)
        return f"## {n.title}\nid: {n.id} · maj {n.updated[:10]} {tags}\n\n{n.body.strip()}"

    # ── outils ──
    def rj_remember(self, content, tags=None, title=None, id=None) -> str:
        """Crée un souvenir ; un quasi-doublon d'un souvenir existant est fusionné à sa place."""
        content = (content or "").strip()
        if not content:
            raise ValueError("content est vide")
        if id and id in self.notes:
            raise ValueError(f"l'id {id} existe déjà : utilise update")
        tags = rj_norm_tags(tags)
        n = None if id else self.rj_near_duplicate(content)
        if n:
            n.body, n.updated = content, rj_now_iso()
            n.tags += [t for t in tags if t not in n.tags]
            if title:
                n.title = rj_oneline(title)
            verb = "fusionné avec un quasi-doublon"
        else:
            base = rj_slugify(id or title or rj_first_line(content))
            nid, i = base, 2
            while nid in self.notes or os.path.exists(self.rj_path(nid)) or nid + ".md" == INDEX_FILE:
                nid, i = f"{base}-{i}", i + 1
            ts = rj_now_iso()
            n = Note(nid, self.rj_path(nid), rj_oneline(title or rj_first_line(content)),
                     tags, ts, ts, 0, content)
            verb = "créé"
        self.rj_write(n)
        return f"{verb} : {n.id}  ({len(self.notes)} souvenirs)"

    def rj_update(self, id, content=None, title=None, tags=None, add_tags=None,
                  remove_tags=None, append=False) -> str:
        """Modifie un souvenir existant ; seuls les champs fournis changent."""
        n = self.notes.get(id)
        if not n:
            raise ValueError(f"id inconnu : {id}")
        content = (content or "").strip()
        changed = []
        if content:
            n.body = f"{n.body.rstrip()}\n\n{content}" if append else content
            changed.append("contenu complété" if append else "contenu")
        if title:
            n.title = rj_oneline(title)
            changed.append("titre")
        if tags is not None:
            n.tags = rj_norm_tags(tags)
            changed.append("tags")
        for t in rj_norm_tags(add_tags):
            if t not in n.tags:
                n.tags.append(t)
                changed.append(f"+#{t}")
        for t in rj_norm_tags(remove_tags):
            if t in n.tags:
                n.tags.remove(t)
                changed.append(f"-#{t}")
        if not changed:
            return f"rien à changer : {id}"
        n.updated = rj_now_iso()
        self.rj_write(n)
        return f"mis à jour : {id} ({', '.join(changed)})"

    def rj_list(self, tags=None, sort="recent", limit=50, offset=0) -> str:
        tags = rj_norm_tags(tags)
        pool = [n for n in self.notes.values() if all(t in n.tags for t in tags)]
        key = {"hits": lambda n: (-n.hits, -n.ts), "title": lambda n: rj_fold(n.title)}.get(
            sort, lambda n: -n.ts)
        pool.sort(key=key)
        page = pool[offset:offset + limit]
        head = f"{len(pool)} souvenirs" + (f" avec {' '.join('#' + t for t in tags)}" if tags else "")
        if offset + limit < len(pool):
            head += f" (affichés {offset + 1}-{offset + len(page)}, suite : offset={offset + limit})"
        lines = [head + " :"]
        lines += [f"- [{n.id}] {n.title}  {' '.join('#' + t for t in n.tags)}  "
                  f"({n.updated[:10]}, lu {n.hits}x)" for n in page]
        return "\n".join(lines)

    def rj_write_index(self):
        """Régénère INDEX.md : sommaire Markdown groupé par tag (lisible sans MCP)."""
        by_tag: dict[str, list[Note]] = defaultdict(list)
        for n in self.notes.values():
            for t in n.tags or ["sans-tag"]:
                by_tag[t].append(n)
        out = [f"# Index zememdb\n\n{len(self.notes)} souvenirs · généré le {rj_now_iso()} · "
               "fichier régénéré automatiquement, ne pas éditer.\n"]
        for t in sorted(by_tag):
            out.append(f"\n## #{t}\n")
            for n in sorted(by_tag[t], key=lambda n: -n.ts):
                out.append(f"- [{rj_oneline(n.title)}]({n.id}.md) · `{n.id}` · {n.updated[:10]}")
        path = os.path.join(self.root, INDEX_FILE)
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(out) + "\n")
        os.replace(tmp, path)

    def rj_reindex(self) -> str:
        """Reconstruit tout l'index depuis le disque, régénère INDEX.md et renvoie des statistiques."""
        t0 = time.perf_counter()
        self.notes.clear(), self.post.clear(), self.tri.clear(), self.dels.clear()
        self.total = 0
        self.rj_sync()
        self.rj_write_index()
        tags = Counter(t for n in self.notes.values() for t in n.tags)
        top = " ".join(f"#{t}({c})" for t, c in tags.most_common(15))
        return (f"index reconstruit en {(time.perf_counter() - t0) * 1000:.0f} ms : "
                f"{len(self.notes)} souvenirs, {len(self.post)} termes, {len(tags)} tags\n"
                f"tags principaux : {top or '-'}\nsommaire : {os.path.join(self.root, INDEX_FILE)}")

    def rj_recall(self, id=None, query=None, k=3) -> str:
        if id:
            n = self.notes.get(id)
            if not n:
                raise ValueError(f"id inconnu : {id}")
            return self.rj_full(n)
        if query:
            res = self.rj_search(query, k)
            return "\n\n---\n\n".join(self.rj_full(n) for _, n, _ in res) or "Aucun souvenir pertinent."
        return self.rj_list(limit=20)

    def rj_search_text(self, query="", k=8, tags=None) -> str:
        res = self.rj_search(query, k, tags)
        if not res:
            return "Aucun résultat. Essaie d'autres mots-clés ou synonymes (fr/en)."
        out = []
        for s, n, q in res:
            tags_s = " ".join("#" + t for t in n.tags)
            out.append(f"[{n.id}] {n.title}  ({s:.2f}) {tags_s}\n  {self.rj_snippet(n, q)}")
        return "\n".join(out)

    def rj_forget(self, id) -> str:
        n = self.notes.get(id)
        if not n:
            raise ValueError(f"id inconnu : {id}")
        os.makedirs(self.trash, exist_ok=True)
        os.replace(n.path, os.path.join(self.trash, f"{id}.{int(time.time())}.md"))
        self.rj_unindex(id)
        return f"oublié : {id}  (récupérable dans {self.trash})"

# ───────────────────────────── MCP / JSON-RPC ─────────────────────────────


S = {"type": "string"}
TAGS = {"type": "array", "items": S}
TOOLS = [
    {"name": "remember",
     "description": "Create a durable memory as Markdown (one self-contained fact or topic). "
                    "A near-duplicate of an existing memory is merged into it instead. "
                    "To change an existing memory, use `update`.",
     "inputSchema": {"type": "object", "required": ["content"], "properties": {
         "content": {**S, "description": "Markdown text."},
         "tags": {**TAGS, "description": "Short keywords; heavily weighted in search."},
         "title": {**S, "description": "Optional title (default: first line of content)."},
         "id": {**S, "description": "Optional id for the new memory (default: slug of the title)."}}},
     "annotations": {"destructiveHint": False}},
    {"name": "recall",
     "description": "Read memories in full. Give `id` for one exact memory, or `query` for the "
                    "top-k best matches in full. With no arguments, lists the most recent memories.",
     "inputSchema": {"type": "object", "properties": {
         "id": S, "query": S,
         "k": {"type": "integer", "minimum": 1, "maximum": 20, "default": 3}}},
     "annotations": {"readOnlyHint": True}},
    {"name": "search",
     "description": "Keyword search (BM25, no embeddings): returns ids, titles and snippets. "
                    "Matching is lexical, accent/case-insensitive and typo-tolerant but NOT semantic, "
                    "so put several keywords AND synonyms (French and English) in `query`. "
                    "Filter by `tags`; an empty query with tags lists tagged memories.",
     "inputSchema": {"type": "object", "properties": {
         "query": S, "tags": TAGS,
         "k": {"type": "integer", "minimum": 1, "maximum": 50, "default": 8}}},
     "annotations": {"readOnlyHint": True}},
    {"name": "list",
     "description": "List memories (id, title, tags, date, read count), optionally filtered by tags. "
                    "Paginated with `limit`/`offset`.",
     "inputSchema": {"type": "object", "properties": {
         "tags": TAGS,
         "sort": {"type": "string", "enum": ["recent", "hits", "title"], "default": "recent"},
         "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 50},
         "offset": {"type": "integer", "minimum": 0, "default": 0}}},
     "annotations": {"readOnlyHint": True}},
    {"name": "update",
     "description": "Modify an existing memory by id. Only the given fields change: `content` "
                    "replaces the body (or is appended if `append` is true), `tags` replaces all tags, "
                    "`add_tags`/`remove_tags` edit them.",
     "inputSchema": {"type": "object", "required": ["id"], "properties": {
         "id": S, "content": S, "title": S, "tags": TAGS, "add_tags": TAGS, "remove_tags": TAGS,
         "append": {"type": "boolean", "default": False}}},
     "annotations": {"destructiveHint": True}},
    {"name": "forget",
     "description": "Delete a memory by id (moved to .trash, recoverable by hand).",
     "inputSchema": {"type": "object", "required": ["id"], "properties": {"id": S}},
     "annotations": {"destructiveHint": True}},
    {"name": "index",
     "description": "Rebuild the search index from disk (after manual edits of the .md files), "
                    "regenerate the INDEX.md table of contents, and return statistics "
                    "(memory count, terms, most used tags).",
     "inputSchema": {"type": "object", "properties": {}},
     "annotations": {"readOnlyHint": False, "idempotentHint": True}},
]
INSTRUCTIONS = ("zememdb: persistent Markdown memory. Use `search` (several keywords + synonyms) before "
                "answering questions about past context, `recall` to read full memories, "
                "`remember` for new durable facts (one topic per memory, with tags), `update` to correct "
                "or extend one, `forget` for obsolete ones, `list`/`index` for an overview.")


def rj_clamp_int(v, default: int, hi: int) -> int:
    try:
        return max(1, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def rj_call_tool(store: MemoryStore, name: str, a: dict) -> str:
    if name == "index":
        return store.rj_reindex()
    store.rj_sync()
    if name == "recall":
        return store.rj_recall(a.get("id"), a.get("query"), rj_clamp_int(a.get("k"), 3, 20))
    if name == "search":
        return store.rj_search_text(a.get("query") or "", rj_clamp_int(a.get("k"), 8, 50), a.get("tags"))
    if name == "list":
        try:
            offset = max(0, int(a.get("offset") or 0))
        except (TypeError, ValueError):
            offset = 0
        return store.rj_list(a.get("tags"), a.get("sort") or "recent",
                             rj_clamp_int(a.get("limit"), 50, 200), offset)
    if name == "remember":
        out = store.rj_remember(a.get("content"), a.get("tags"), a.get("title"), a.get("id"))
    elif name == "update":
        out = store.rj_update(a.get("id"), a.get("content"), a.get("title"), a.get("tags"),
                              a.get("add_tags"), a.get("remove_tags"), bool(a.get("append")))
    elif name == "forget":
        out = store.rj_forget(a.get("id"))
    else:
        raise KeyError(name)
    store.rj_write_index()  # le sommaire suit chaque écriture
    return out


def rj_handle(store: MemoryStore, msg):
    """Traite un message JSON-RPC ; renvoie la réponse, ou None pour une notification."""
    if not isinstance(msg, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
    method, mid = msg.get("method"), msg.get("id")
    if method is None or "id" not in msg:   # réponse du client ou notification
        return None

    def rj_ok(result):
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    def rj_err(code, message):
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}

    p = msg.get("params") or {}
    if method == "initialize":
        v = p.get("protocolVersion")
        return rj_ok({"protocolVersion": v if v in PROTOCOLS else PROTOCOLS[1],
                      "capabilities": {"tools": {"listChanged": False}},
                      "serverInfo": {"name": NAME, "version": VERSION},
                      "instructions": INSTRUCTIONS})
    if method == "ping":
        return rj_ok({})
    if method == "tools/list":
        return rj_ok({"tools": TOOLS})
    if method == "tools/call":
        try:
            text, is_err = rj_call_tool(store, p.get("name"), p.get("arguments") or {}), False
        except KeyError as e:
            return rj_err(-32602, f"Unknown tool: {e}")
        except Exception as e:  # erreur métier : renvoyée au modèle, le serveur continue
            text, is_err = f"Erreur : {e}", True
        return rj_ok({"content": [{"type": "text", "text": text}], "isError": is_err})
    return rj_err(-32601, f"Method not found: {method}")


def rj_serve(store: MemoryStore):
    """Boucle stdio : un message JSON-RPC par ligne."""
    print(f"[{NAME}] {len(store.notes)} souvenirs dans {store.root}", file=sys.stderr, flush=True)
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            if isinstance(msg, list):
                reply = [r for r in (rj_handle(store, m) for m in msg) if r] or None
            else:
                reply = rj_handle(store, msg)
        if reply:
            out.write(json.dumps(reply, ensure_ascii=False, separators=(",", ":")) + "\n")
            out.flush()

# ───────────────────────────── point d'entrée ─────────────────────────────


def rj_parse_args(argv):
    ap = argparse.ArgumentParser(prog=NAME, description="Mémoire Markdown pour assistants IA (MCP stdio).")
    ap.add_argument("--dir", help=f"dossier des souvenirs (défaut : $ZEMEMDB_DIR ou {DEFAULT_DIR})")
    ap.add_argument("--version", action="version", version=f"{NAME} {VERSION}")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("serve", help="serveur MCP stdio (défaut)")
    r = sub.add_parser("remember", help="mémoriser un texte")
    r.add_argument("content", help="texte Markdown, ou - pour lire l'entrée standard")
    r.add_argument("--tags", default="")
    r.add_argument("--title")
    r.add_argument("--id")
    c = sub.add_parser("recall", help="lire un souvenir (--id) ou les meilleurs (--query)")
    c.add_argument("--id")
    c.add_argument("--query")
    c.add_argument("-k", type=int, default=3)
    s = sub.add_parser("search", help="rechercher")
    s.add_argument("query", nargs="?", default="")
    s.add_argument("--tags", default="")
    s.add_argument("-k", type=int, default=8)
    li = sub.add_parser("list", help="lister les souvenirs")
    li.add_argument("--tags", default="")
    li.add_argument("--sort", choices=["recent", "hits", "title"], default="recent")
    li.add_argument("--limit", type=int, default=50)
    li.add_argument("--offset", type=int, default=0)
    u = sub.add_parser("update", help="modifier un souvenir existant")
    u.add_argument("id")
    u.add_argument("--content", help="texte, ou - pour lire l'entrée standard")
    u.add_argument("--title")
    u.add_argument("--tags", default=None, help="remplace tous les tags")
    u.add_argument("--add-tags", dest="add_tags", default="")
    u.add_argument("--remove-tags", dest="remove_tags", default="")
    u.add_argument("--append", action="store_true")
    f = sub.add_parser("forget", help="oublier un souvenir")
    f.add_argument("id")
    sub.add_parser("index", help="reconstruire l'index et régénérer INDEX.md")
    return ap.parse_args(argv)


def rj_main(argv=None) -> int:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace", newline="\n")
        except (AttributeError, ValueError):
            pass
    a = rj_parse_args(argv)
    store = MemoryStore(a.dir or os.environ.get("ZEMEMDB_DIR") or DEFAULT_DIR)
    if a.cmd in (None, "serve"):
        rj_serve(store)
        return 0
    args = {k: v for k, v in vars(a).items() if k not in ("cmd", "dir")}
    if args.get("content") == "-":          # contenu lu sur l'entrée standard
        args["content"] = sys.stdin.read()
    elif args.get("content"):               # "\n" tapé dans le terminal = saut de ligne
        args["content"] = args["content"].replace("\\n", "\n")
    for key in ("tags", "add_tags", "remove_tags"):
        if args.get(key) is not None:
            args[key] = rj_norm_tags(args[key])
    try:
        print(rj_call_tool(store, a.cmd, args))
        return 0
    except Exception as e:
        print(f"Erreur : {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    try:
        sys.exit(rj_main())
    except (KeyboardInterrupt, BrokenPipeError):
        pass
