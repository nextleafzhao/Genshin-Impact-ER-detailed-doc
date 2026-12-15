"""全程在独立临时仓库中模拟修订。不会修改真实项目或访问外网。"""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "工具"))
from maint.book import MAIN, codes, current, dump, read, write


class Maintenance(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.v = current(ROOT)
        major, minor = self.v.split(".")
        self.new = major + "." + str(int(minor) + 1)
        shutil.copytree(ROOT / "工具", self.root/"工具", ignore=shutil.ignore_patterns("__pycache__", "tests"))
        (self.root/"调研").mkdir()
        names = ["README.md", ".gitignore", "调研/" + self.v + "-索引.json", f"调研/05-{self.v}来源.md"]
        for p in [*ROOT.glob("*.tex"), *(ROOT/f for f in names)]:
            shutil.copyfile(p, self.root/p.relative_to(ROOT))
        self.git("init", "-q", "-b", "test")
        self.git("add", "-A")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "-c", "commit.gpgSign=false", "commit", "-qm", "fixture")
        self.bump = ["prepare", self.new, "--title", "模拟标题", "--date", "2026-12-15"]
        self.source = ["source", self.new, "A", "--task", "T01", "--title", self.new+" 测试公告",
                       "--note", "临时测试 25%", "--label", "测试", "--url", "https://example.invalid/?a=1&b=2"]

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root).decode().strip()

    def cli(self, *args, code=0):
        p = subprocess.run([sys.executable, "工具/维护.py", "--json", *args], cwd=self.root,
                           text=True, encoding="utf8", capture_output=True)
        self.assertEqual(code, p.returncode, p.stdout+p.stderr)
        return json.loads(p.stdout)

    def test_find(self):
        self.assertTrue(self.cli("check")["主题数"] > 10)
        for term in ["B5", "星扩散", "薇斯纳"]:
            self.assertIn("ss", {t["页签"] for t in self.cli("find", term)["涉及主题"]})
        self.assertEqual(list(codes("B1–B3、A1")), ["B1", "B2", "B3", "A1"])
        with self.assertRaises(ValueError):
            list(codes("A1–B8"))

    def test_bad_manuscript(self):
        p = self.root/"part7.tex"
        old = read(p)
        for change in (old + r"\pg{nosuchkey}", old + r"\cites{A1–A98}",
                       old + r"\cites{D1}", old.replace("6519", "6500"),
                       old + "\n" + r"\topic{map}{10.7}{重复}"):
            write(p, change)
            self.assertIn("错误", self.cli("check", code=2))
        write(p, old)
        write(self.root/"refs-ab.tex", "stale")
        self.assertIn("未同步", self.cli("check", code=2)["错误"])

    def test_plan(self):
        self.cli("plan", "../7.3", code=2)
        note = self.root/"note.txt"
        write(note, "星扩散发生变化\n\n测试用第二条\n")
        p = self.cli("plan", self.new, "--notes", str(note), "--character", "例甲", "--mechanic", "例乙")
        self.assertEqual(p["任务数"], 7)
        self.assertIn("figures.tex", read(Path(p["影响清单"])))
        self.assertIn("starcase", read(Path(p["任务文件"])))
        self.cli("plan", self.new, code=2)
        self.cli(*self.bump)
        self.assertEqual(self.git("diff"), "")
        with (self.root/"part2.tex").open("a", encoding="utf8") as f:
            f.write("\n% 人工改动\n")
        self.cli(*self.bump, "--write", code=2)
        self.assertIn("人工改动", read(self.root/"part2.tex"))
        self.assertTrue((self.root/MAIN.format(self.v)).exists())

    def test_upgrade(self):
        self.cli("plan", self.new)
        old = read(self.root/"part5.tex")
        self.cli(*self.bump, "--write")
        self.assertEqual(read(self.root/"part5.tex"), old)
        self.assertTrue((self.root/f"调研/05-{self.v}来源.md").exists())
        self.assertEqual(self.cli("check")["版本"], self.new)
        self.cli(*self.bump, "--write", code=2)
        self.cli(*self.source[:-1], "http://example.invalid/", "--write", code=2)
        self.assertFalse(self.cli(*self.source)["已写入"])
        key = self.cli(*self.source, "--write")["编号"]
        self.cli(*self.source, "--write", code=2)
        self.assertIn(r"25\%", read(self.root/"refs-ab.tex"))
        self.cli("check")
        self.git("add", "-A")
        result = self.cli("review", self.new, code=1)
        self.assertTrue(result["待处理"])
        self.assertIn("版本公告", str(result["待处理"]))
        self.assertIn(key, read(self.root/"维护"/self.new/"任务.json"))

    def test_topic_coverage(self):
        item = self.cli("plan", self.v)
        path = Path(item["任务文件"])
        tasks = json.loads(read(path))
        for task in tasks["任务"]:
            task.update({"状态": "无影响", "依据": ["A1"], "结论": "测试"})
        tasks["任务"][0].update({"状态": "已修订", "页签": ["ss"], "依据": ["B5"]})
        path.write_bytes(dump(tasks).replace("\n", "\r\n").encode())
        p = self.root/"part5.tex"
        old = read(p)
        write(p, old.replace("月感电与雷暴云", "模拟变更"))
        self.git("add", "-A")
        self.assertIn("所列主题均未变动", str(self.cli("review", self.v, code=1)))
        write(p, old.replace("星扩散的风伤与风旋冰伤", "星扩散的风与冰"))
        self.git("add", "-A")
        self.assertEqual(self.cli("review", self.v)["待处理"], [])

    def test_decisions(self):
        # 此处仅模拟 JSON 接口，测试数据不能用于实际审阅。
        plan = self.cli("plan", self.v, "--character", "</script><script>invalid()</script>")
        path = Path(plan["任务文件"])
        data = json.loads(read(path))
        for t in data["任务"]:
            t.update({"状态":"无影响", "依据":["B5"], "结论":"仅用于接口测试"})
        write(path, dump(data))
        self.git("add", "-A")
        report = read(Path(self.cli("review", self.v)["审阅页"]))
        self.assertNotIn("<script>invalid()", report)
        doc = json.loads(re.search(r'id="data">(.*?)</script>', report, re.S)[1])
        decisions = {f["name"]: {"state": "需修改", "comment": "待改"} for f in doc["files"]}
        note = dict(format=1, mode="review", base=doc["base"], tree=doc["tree"],
                    version=self.v, files=decisions, reviewer="TEST ONLY")
        record = self.root/".维护"/"test.json"
        write(record, dump(note))
        self.cli("verify", self.v, str(record), code=1)
        for r in decisions.values():
            r.update(state="通过")
        write(record, dump(note))
        self.assertTrue(self.cli("verify", self.v, str(record))["通过"])
        write(self.root/"README.md", "changed")
        self.cli("verify", self.v, str(record), code=2)
        self.git("add", "README.md")
        self.assertIn("不符", self.cli("verify", self.v, str(record), code=2)["错误"])

    def test_compare(self):
        p = self.root/"part1.tex"
        write(p, read(p)+"\n% test\n")
        self.git("add", "part1.tex")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "-c", "commit.gpgSign=false", "commit", "-qm", "test")
        before = self.git("status", "--short")
        self.assertEqual(self.cli("compare", "HEAD^", "HEAD")["文件数"], 1)
        self.assertEqual(self.git("status", "--short"), before)


if __name__ == "__main__":
    unittest.main()
