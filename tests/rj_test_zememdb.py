"""Tests de zememdb (stdlib unittest). Lancer : python3 -m unittest discover -s tests -v"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import zememdb as Z  # noqa: E402


class RjTestStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.s = Z.MemoryStore(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def rj_call(self, name, **a):
        return Z.rj_call_tool(self.s, name, a)

    def test_rj_remember_search_recall(self):
        out = self.rj_call("remember", content="# Build\nLe noyau 7.0 se compile avec make.", tags=["build"])
        self.assertIn("créé : build", out)
        self.assertIn("[build]", self.rj_call("search", query="compilation noyau"))
        self.assertIn("make", self.rj_call("recall", id="build"))
        self.assertEqual(self.s.notes["build"].hits, 1)

    def test_rj_accents_stemming_fuzzy(self):
        self.rj_call("remember", content="Les drivers CAN déclenchent une interruption à chaque trame reçue.")
        self.assertNotIn("Aucun", self.rj_call("search", query="DRIVER Trames"))
        self.assertNotIn("Aucun", self.rj_call("search", query="interuption"))

    def test_rj_near_duplicate_merged(self):
        self.rj_call("remember", content="CAN_RX_QUEUE_LEN vaut 32 dans can_drv.h pour le bus moteur.")
        out = self.rj_call("remember", content="CAN_RX_QUEUE_LEN vaut 32 dans can_drv.h pour le bus moteur !", tags=["can"])
        self.assertIn("fusionné", out)
        self.assertEqual(len(self.s.notes), 1)

    def test_rj_remember_existing_id_refused(self):
        self.rj_call("remember", content="a b c d", id="x1")
        out = Z.rj_handle(self.s, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                   "params": {"name": "remember", "arguments": {"content": "zz", "id": "x1"}}})
        self.assertTrue(out["result"]["isError"])

    def test_rj_update(self):
        self.rj_call("remember", content="Version 1", id="v", tags=["a", "b"])
        self.rj_call("update", id="v", content="ligne 2", append=True, add_tags=["c"], remove_tags=["a"])
        n = self.s.notes["v"]
        self.assertIn("Version 1", n.body)
        self.assertIn("ligne 2", n.body)
        self.assertEqual(n.tags, ["b", "c"])
        self.rj_call("update", id="v", content="Version 2", tags=["z"])
        self.assertEqual((n.body, n.tags), ("Version 2", ["z"]))
        self.assertNotIn("Aucun", self.rj_call("search", query="version", tags=["z"]))

    def test_rj_list_and_pagination(self):
        for i in range(5):
            self.rj_call("remember", content=f"note unique numero{i} sujet{i * 7}", tags=["t"] if i % 2 else [])
        self.assertIn("5 souvenirs", self.rj_call("list"))
        self.assertIn("2 souvenirs avec #t", self.rj_call("list", tags=["t"]))
        self.assertIn("offset=2", self.rj_call("list", limit=2))

    def test_rj_forget_and_trash(self):
        self.rj_call("remember", content="à oublier", id="tmp")
        self.rj_call("forget", id="tmp")
        self.assertNotIn("tmp", self.s.notes)
        self.assertEqual(len(os.listdir(os.path.join(self.tmp.name, ".trash"))), 1)
        with self.assertRaises(ValueError):
            self.rj_call("forget", id="../etc/passwd")

    def test_rj_index_file_and_manual_edit(self):
        self.rj_call("remember", content="première note", id="p1", tags=["x"])
        idx = open(os.path.join(self.tmp.name, Z.INDEX_FILE), encoding="utf-8").read()
        self.assertIn("(p1.md)", idx)
        self.assertNotIn("INDEX", self.s.notes)
        with open(os.path.join(self.tmp.name, "main.md"), "w", encoding="utf-8") as f:
            f.write("---\ntitle: Écrite à la main\ntags: [manuel]\n---\nmot-cle zorglub\n")
        self.assertIn("[main]", self.rj_call("search", query="zorglub"))  # sync automatique
        self.assertIn("2 souvenirs", self.rj_call("index"))


class RjTestProtocol(unittest.TestCase):
    def test_rj_stdio_session(self):
        with tempfile.TemporaryDirectory() as d:
            msgs = [
                {"jsonrpc": "2.0", "id": 0, "method": "initialize",
                 "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                 "params": {"name": "remember", "arguments": {"content": "bonjour monde"}}},
                {"jsonrpc": "2.0", "id": 3, "method": "nope"},
            ]
            inp = "\n".join(json.dumps(m) for m in msgs) + "\nnot json\n"
            r = subprocess.run([sys.executable, os.path.join(ROOT, "zememdb.py"), "--dir", d],
                               input=inp, capture_output=True, text=True, encoding="utf-8", timeout=30)
            replies = [json.loads(line) for line in r.stdout.splitlines()]
            self.assertEqual([m.get("id") for m in replies], [0, 1, 2, 3, None])
            self.assertEqual(replies[0]["result"]["protocolVersion"], "2025-06-18")
            names = [t["name"] for t in replies[1]["result"]["tools"]]
            self.assertEqual(names, ["remember", "recall", "search", "list", "update", "forget", "index"])
            self.assertFalse(replies[2]["result"]["isError"])
            self.assertEqual(replies[3]["error"]["code"], -32601)
            self.assertEqual(replies[4]["error"]["code"], -32700)

    def test_rj_cli(self):
        with tempfile.TemporaryDirectory() as d:
            run = lambda *a: subprocess.run([sys.executable, os.path.join(ROOT, "zememdb.py"), "--dir", d, *a],
                                            capture_output=True, text=True, encoding="utf-8", timeout=30)
            self.assertIn("créé", run("remember", "Python est installé en 3.12", "--tags", "python").stdout)
            self.assertIn("python", run("search", "python").stdout)
            self.assertEqual(run("forget", "inconnu").returncode, 1)


# Faux endpoint compatible OpenAI : un « sens » par concept, pour que « grésille » et « crackle »
# se retrouvent sans mot commun, comme avec un vrai modèle d'embeddings.
CONCEPTS = {"son": 0, "audio": 0, "grésille": 0, "crackle": 0, "haut-parleur": 0,
            "cuisine": 1, "crêpes": 1, "farine": 1, "recette": 1}


def rj_fake_vector(text):
    v = [0.05, 0.05, 0.05]
    for w in text.lower().split():
        if w.strip(".,:") in CONCEPTS:
            v[CONCEPTS[w.strip(".,:")]] += 1
    return v


class RjFakeEndpoint(BaseHTTPRequestHandler):
    calls = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        RjFakeEndpoint.calls.append((self.path, self.headers.get("Authorization")))
        if self.path == "/v1/embeddings":
            out = {"data": [{"index": i, "embedding": rj_fake_vector(t)} for i, t in enumerate(body["input"])]}
        elif self.path == "/v1/rerank":
            q = rj_fake_vector(body["query"])
            out = {"results": [{"index": i, "relevance_score": 0.9 if rj_fake_vector(d)[:2] == q[:2]
                                and max(q[:2]) > 1 else 0.00001} for i, d in enumerate(body["documents"])]}
        else:
            self.send_error(404)
            return
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


class RjTestSemantic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = HTTPServer(("127.0.0.1", 0), RjFakeEndpoint)
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.http.server_port}/v1"

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        RjFakeEndpoint.calls.clear()

    def tearDown(self):
        self.tmp.cleanup()

    def rj_store(self, url=None, rerank="rr"):
        return Z.MemoryStore(self.tmp.name, Z.Semantic(url or self.url, "k", "emb", rerank, "test"))

    def rj_fill(self, s):
        s.rj_remember("# Problème de son\nLe haut-parleur fait un crackle pendant la lecture.", id="audio")
        s.rj_remember("# Recette\nCrêpes : farine, oeufs, lait.", id="cuisine")
        s.rj_remember("# Réseau\nLe routeur est en 192.168.1.1.", id="reseau")

    def test_rj_meaning_without_common_word(self):
        s = self.rj_store()
        self.rj_fill(s)
        self.assertEqual(s.rj_search("grésille", 5, semantic=False), [])   # BM25 : aucun mot commun
        res = s.rj_search("grésille", 5)
        self.assertEqual([n.id for _, n, _ in res], ["audio"])
        self.assertIn(("/v1/rerank", "Bearer k"), RjFakeEndpoint.calls)

    def test_rj_vectors_cached_on_disk(self):
        s = self.rj_store()
        self.rj_fill(s)
        s.rj_search("grésille", 5)
        self.assertTrue(os.path.exists(os.path.join(self.tmp.name, Z.VEC_FILE)))
        s2 = self.rj_store()
        self.assertEqual(len(s2.vecs), 3)
        RjFakeEndpoint.calls.clear()
        s2.rj_search("grésille", 5)
        embeds = [c for c in RjFakeEndpoint.calls if c[0] == "/v1/embeddings"]
        self.assertEqual(len(embeds), 1)  # la requête seulement, les souvenirs viennent du cache
        s2.rj_update("reseau", content="Le routeur est en 10.0.0.1.")
        RjFakeEndpoint.calls.clear()
        s2.rj_search("routeur", 5)
        self.assertEqual(len([c for c in RjFakeEndpoint.calls if c[0] == "/v1/embeddings"]), 2)

    def test_rj_without_reranker(self):
        s = self.rj_store(rerank="")
        self.rj_fill(s)
        self.assertEqual([n.id for _, n, _ in s.rj_search("grésille", 5)], ["audio"])
        self.assertNotIn("/v1/rerank", [c[0] for c in RjFakeEndpoint.calls])

    def test_rj_fallback_when_endpoint_down(self):
        s = self.rj_store(url="http://127.0.0.1:9/v1")   # port fermé
        self.rj_fill(s)
        t = time.perf_counter()
        res = s.rj_search("routeur", 5)
        self.assertEqual([n.id for _, n, _ in res], ["reseau"])     # BM25 seul
        self.assertFalse(s.sem.rj_ready("/embeddings"))               # en pause
        s.rj_search("crêpes", 5)
        self.assertLess(time.perf_counter() - t, Z.TIMEOUT)
        self.assertIn("vectorisés", s.rj_reindex())

    def test_rj_dedup_stays_lexical(self):
        s = self.rj_store()
        s.rj_remember("# Son\nLe haut-parleur grésille.", id="a")
        RjFakeEndpoint.calls.clear()
        s.rj_remember("# Crêpes\nfarine et lait", id="b")
        self.assertEqual(RjFakeEndpoint.calls, [])  # remember n'appelle jamais l'endpoint

    def test_rj_config(self):
        keys = ("ZEMEMDB_API_URL", "ZEMEMDB_API_KEY", "ZEMEMDB_EMBED_MODEL", "ZEMEMDB_RERANK_MODEL",
                "XDG_CONFIG_HOME", "ZEKAI_BASE_URL", "ZEKAI_API_KEY")
        old = {k: os.environ.pop(k, None) for k in keys}
        try:
            os.environ["XDG_CONFIG_HOME"] = self.tmp.name
            self.assertIsNone(Z.rj_load_semantic(False))
            self.assertIsNone(Z.rj_load_semantic(True))    # pas de config ZeKai : BM25 seul
            os.makedirs(os.path.join(self.tmp.name, "zekai"))
            with open(os.path.join(self.tmp.name, "zekai", "config.toml"), "w") as f:
                f.write('[model]\nbase_url = ""\napi_key = "sk"\n[memory]\n'
                        'embedding_model = "granite"\nrerank_model = "bge"\n')
            sem = Z.rj_load_semantic(True)
            self.assertEqual((sem.url, sem.key, sem.embed_model, sem.rerank_model),
                             (Z.ZEKAI_ENDPOINT, "sk", "granite", "bge"))
            os.environ["ZEMEMDB_RERANK_MODEL"] = "off"
            os.environ["ZEMEMDB_API_URL"] = "http://x/v1/"
            sem = Z.rj_load_semantic(True)
            self.assertEqual((sem.url, sem.rerank_model), ("http://x/v1", ""))
            self.assertIn("meaning", json.dumps(Z.rj_tools(Z.MemoryStore(self.tmp.name, sem))))
        finally:
            for k, v in old.items():
                os.environ.pop(k, None)
                if v is not None:
                    os.environ[k] = v


class RjTestPerf(unittest.TestCase):
    def test_rj_2000_notes(self):
        with tempfile.TemporaryDirectory() as d:
            for i in range(2000):
                with open(os.path.join(d, f"n{i}.md"), "w", encoding="utf-8") as f:
                    f.write(f"note {i} mot{i % 97} theme{i % 13} " * 10)
            t = time.perf_counter()
            s = Z.MemoryStore(d)
            s.rj_search("mot5 theme3", 8)
            self.assertLess(time.perf_counter() - t, 5)
            self.assertEqual(len(s.notes), 2000)


if __name__ == "__main__":
    unittest.main()
