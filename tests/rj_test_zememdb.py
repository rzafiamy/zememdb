"""Tests de zememdb (stdlib unittest). Lancer : python3 -m unittest discover -s tests -v"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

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
