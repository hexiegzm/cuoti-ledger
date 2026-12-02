"""知识点归一化、疑似重复、merge-points 的测试。"""

import io
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import cuoti  # noqa: E402


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cuoti.main(argv)
    return code, out.getvalue(), err.getvalue()


class NormalizeTest(unittest.TestCase):
    def test_key_ignores_width_space_punctuation_case(self):
        self.assertEqual(cuoti.point_key("  等价无穷小 "), cuoti.point_key("等价无穷小"))
        self.assertEqual(cuoti.point_key("等价无穷小。"), cuoti.point_key("等价无穷小"))
        self.assertEqual(cuoti.point_key("ＡＢＣ"), "abc")
        self.assertEqual(cuoti.point_key("Taylor"), cuoti.point_key("taylor"))

    def test_different_points_keep_distinct_keys(self):
        self.assertNotEqual(cuoti.point_key("等价无穷小"), cuoti.point_key("等价无穷小替换"))

    def test_empty_key_is_uncategorized(self):
        self.assertEqual(cuoti.point_key("   "), "")


class StatsMergeTest(unittest.TestCase):
    def test_variants_merge_into_one_row(self):
        data = {"version": 1, "problems": []}
        cuoti.upsert(data, {"problem": "题A", "points": ["等价无穷小"]})
        cuoti.upsert(data, {"problem": "题B", "points": ["等价无穷小"]})
        st = cuoti.point_stats(data)
        self.assertEqual(len(st), 1)
        d = st["等价无穷小"]
        self.assertEqual((d["total"], d["open"]), (2, 2))
        self.assertEqual(d["label"], "等价无穷小")

    def test_add_reuses_existing_spelling(self):
        data = {"version": 1, "problems": []}
        cuoti.upsert(data, {"problem": "题A", "points": ["等价无穷小"]})
        cuoti.upsert(data, {"problem": "题B", "points": [" 等价无穷小 "]})
        labels = [p["points"][0] for p in data["problems"]]
        self.assertEqual(labels, ["等价无穷小", "等价无穷小"])   # 不新增写法

    def test_similar_detects_contains_and_typo(self):
        data = {"version": 1, "problems": []}
        cuoti.upsert(data, {"problem": "题A", "points": ["等价无穷小"]})
        cuoti.upsert(data, {"problem": "题B", "points": ["等价无穷小替换"]})
        cuoti.upsert(data, {"problem": "题C", "points": ["泰勒展开"]})
        cuoti.upsert(data, {"problem": "题D", "points": ["泰勒公式"]})
        pairs = cuoti.similar_point_pairs(data)
        found = {frozenset((a["label"], b["label"])) for a, b, _ in pairs}
        self.assertIn(frozenset(("等价无穷小", "等价无穷小替换")), found)
        self.assertIn(frozenset(("泰勒展开", "泰勒公式")), found)

    def test_dissimilar_not_reported(self):
        data = {"version": 1, "problems": []}
        cuoti.upsert(data, {"problem": "题A", "points": ["定积分换元"]})
        cuoti.upsert(data, {"problem": "题B", "points": ["拉格朗日乘数法"]})
        self.assertEqual(cuoti.similar_point_pairs(data), [])


class MergePointsCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cuoti-merge-"))
        cuoti.set_paths(self.tmp / "data", self.tmp / "reports", self.tmp / "logs")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def seed(self):
        run(["add", "题A", "--point", "等价无穷小"])
        run(["add", "题B", "--point", "等价无穷小替换"])
        run(["add", "题C", "--point", "等价无穷小替换", "--point", "泰勒展开"])

    def test_dry_run_does_not_change(self):
        self.seed()
        before = cuoti.load()
        code, out, _ = run(["merge-points", "等价无穷小替换", "等价无穷小", "--dry-run"])
        self.assertEqual(code, 0)
        self.assertIn("预演", out)
        self.assertEqual(cuoti.load()["problems"], before["problems"])

    def test_merge_rewrites_and_dedupes(self):
        self.seed()
        code, out, _ = run(["merge-points", "等价无穷小替换", "等价无穷小"])
        self.assertEqual(code, 0)
        self.assertIn("改了 2 道题", out)
        data = cuoti.load()
        st = cuoti.point_stats(data)
        self.assertEqual(len(st), 2)                      # 等价无穷小 + 泰勒展开
        self.assertEqual(st["等价无穷小"]["total"], 3)
        self.assertNotIn("等价无穷小替换", st)
        # 题C 合并后不能出现重复知识点
        c = [p for p in data["problems"] if p["problem"] == "题C"][0]
        self.assertEqual(c["points"].count("等价无穷小"), 1)

    def test_merge_is_idempotent(self):
        self.seed()
        run(["merge-points", "等价无穷小替换", "等价无穷小"])
        code, out, _ = run(["merge-points", "等价无穷小替换", "等价无穷小"])
        self.assertEqual(code, 0)
        self.assertIn("没有需要改的", out)

    def test_merge_unknown_point_fails(self):
        self.seed()
        code, _, err = run(["merge-points", "不存在的点", "另一个不存在的点"])
        self.assertEqual(code, 1)
        self.assertIn("没有找到", err)

    def test_points_lists_suspected_duplicates(self):
        self.seed()
        code, out, _ = run(["points"])
        self.assertEqual(code, 0)
        self.assertIn("疑似同一个知识点", out)
        self.assertIn("merge-points", out)

    def test_doctor_warns_duplicates(self):
        self.seed()
        code, out, _ = run(["doctor"])
        self.assertEqual(code, 0)
        self.assertIn("疑似重复知识点", out)


if __name__ == "__main__":
    unittest.main()
