import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import nightly as N  # noqa: E402
import upper_examples as U  # noqa: E402


class TestUpperExamples(unittest.TestCase):
    def test_split(self):
        self.assertEqual(U.split(8, {"win": 256, "lose": 71, "stop": 129}), {"win": 5, "lose": 1, "stop": 2})
        self.assertEqual(sum(U.split(8, {"win": 999, "lose": 1, "stop": 1}).values()), 8)

    def test_file_matches_rule(self):
        """頁面上的每個例子都要真的是「上方區間＋40 均上面」，數字和 K 棒對得起來。"""
        with open(U.OUT, encoding="utf-8") as f:
            d = json.load(f)
        self.assertTrue(5 <= len(d["rows"]) <= 10)
        self.assertEqual(len({r["code"] for r in d["rows"]}), len(d["rows"]))
        for r in d["rows"]:
            sig, z = r["d"][r["i"]], [z for z in r["z"] if z[4]]
            self.assertEqual(len(z), 1)
            self.assertGreaterEqual(z[0][1], r["pc"])                            # 區間在收盤所在或昨收上方
            self.assertLess(sig[4], z[0][0] + 1e-9)                              # 收回下緣以下
            self.assertGreater((sig[4] / sig[5] - 1) / r["rng"], .10)            # 還在 40 均上面
            self.assertEqual(r["e"], r["i"] + 1)
            self.assertAlmostEqual(r["d"][r["e"]][1], r["px"], 6)
            self.assertGreaterEqual(r["chg"], .03)
            self.assertAlmostEqual((r["px"] - r["ex"]) / r["px"] - .00207, r["ret"], 3)
            self.assertEqual(r["kind"] == "stop", r["why"] == "stop")

    def test_write_index(self):
        with tempfile.TemporaryDirectory() as td, mock.patch.object(N, "PAGE", td):
            with open(f"{td}/template.html", "w", encoding="utf-8") as f:
                f.write("<script>const DATA = __DATA__;</script>")
            N.build_page({"watch": []})
            with open(f"{td}/index.html", encoding="utf-8") as f:
                self.assertNotIn("upper", f.read())                              # 沒有例子檔也能建
            with open(f"{td}/examples.json", "w", encoding="utf-8") as f:
                json.dump({"rows": [1]}, f)
            N.build_page({"watch": []})
            with open(f"{td}/index.html", encoding="utf-8") as f:
                self.assertIn('"upper": {"rows": [1]}', f.read())
            with open(f"{td}/playbook_data.json", encoding="utf-8") as f:
                self.assertNotIn("upper", json.load(f))


if __name__ == "__main__":
    unittest.main()
