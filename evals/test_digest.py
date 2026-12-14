"""python -X utf8 evals/test_digest.py。仅使用合成材料及临时目录。"""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import digest


class CardTests(unittest.TestCase):
    def test_cards(self):
        cases = json.loads((HERE / "出处样本.json").read_text(encoding="utf-8"))
        self.assertEqual(sum(len(case["variants"]) for case in cases), 11)
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            args = SimpleNamespace(work=tmp, file=None)
            path = work / "关键信息卡.md"

            def verify(card, expected):
                path.write_text(card, encoding="utf-8")
                with contextlib.redirect_stdout(io.StringIO()) as log:
                    digest.cmd_verify(args)
                self.assertIn("NEXT=" + expected, log.getvalue(), log.getvalue())

            for i, case in enumerate(cases, 1):
                (work / "材料.txt").write_text(case["material"], encoding="utf-8")
                (work / "draft.json").write_text("{}", encoding="utf-8")
                with contextlib.redirect_stdout(io.StringIO()):
                    digest.cmd_prep(args)
                if i == 3:
                    numbered = (work / "材料-编号.md").read_text(encoding="utf-8")
                    for value in ("503 elapsed=800ms", "429 elapsed=1500ms", "200 elapsed=31ms"):
                        self.assertIn(value, numbered)
                card = case["card"]
                with self.subTest(positive=i):
                    verify(card, "OK")
                    draft = digest.st.read_json(work / "draft.json")
                    self.assertEqual(digest.verified_card(work, draft), card)
                    path.write_text(card + "\n- 已经发布到 999 个城市〔P999〕", encoding="utf-8")
                    with self.assertRaises(ValueError):
                        digest.verified_card(work, draft)
                for name, change in case["variants"].items():
                    with self.subTest(negative=name):
                        bad = change["card"] if "card" in change else card.replace(change["before"], change["after"])
                        self.assertNotEqual(card, bad)
                        verify(bad, "FIX")


if __name__ == "__main__":
    unittest.main()
