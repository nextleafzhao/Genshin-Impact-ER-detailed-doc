"""本项目的 LaTeX 约定、来源索引与排版检查。无网络访问。"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import quote, urlsplit

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / ".维护"
VER = r"(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)"
MAIN = "元素反应机制详解-{}版.tex"
HEADS = dict(A="版本公告与更新专题", B="基本规则与计算模型", C="角色天赋及队伍条件", D="实测、装备与资料对照")
TOPIC = re.compile(r"(?m)^\\topic\{([\w-]+)\}\{([\d.]+)\}\{([^{}]+)\}")
REF = re.compile(r"\\(cites|clinks)\{([^}]+)\}")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(p):
    return p.read_text(encoding="utf-8-sig")


def dump(data):
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def write(p, text):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


def run(args, cwd=ROOT):
    result = subprocess.run(args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    msg = result.stdout.decode("utf-8", "replace").strip()
    require(result.returncode == 0, f"{args[0]} 执行失败\n{msg[-1800:]}")
    return msg


def version(v):
    require(re.fullmatch(VER, v, re.ASCII), "版本号应为 主版本.次版本，如 7.3")
    return v


def current(root=ROOT):
    found = [p for p in root.glob("元素反应机制详解-*版.tex")
             if re.fullmatch(r"元素反应机制详解-" + VER + r"版\.tex", p.name)]
    require(len(found) == 1, "根目录须有唯一的 元素反应机制详解-X.Y版.tex")
    return found[0].stem.split("-")[-1][:-1]


def parts(root=ROOT):
    master = read(root / MAIN.format(current(root)))
    names = re.findall(r"(?m)^\\input\{(part\d+)(?:\.tex)?\}", master)
    require(names and len(set(names)) == len(names), "主文件缺少正文或有重复的 part")
    require(set(names) == {p.stem for p in root.glob("part*.tex") if re.fullmatch("part[0-9]+", p.stem)},
            "主文件与 part*.tex 不一致，请检查新增、遗漏的章节")
    return [root / (n + ".tex") for n in names]


def codes(group):
    """索引中的 A1–A8 要逐个核对，不能只核对首尾。"""
    for bit in re.split(r"[、，,]", group):
        m = re.fullmatch(r"([A-D])([1-9]\d*)(?:[–—-]([A-D])([1-9]\d*))?", bit.strip())
        require(m, f"不认识的资料编号 {bit}")
        a, i, b, j = m.groups()
        start, end = int(i), int(j or i)
        require((not b or a == b) and start <= end < start + 1000, f"无效引用区间 {bit}")
        for n in range(start, end + 1):
            yield f"{a}{n}"


@dataclass
class Topic:
    key: str
    num: str
    title: str
    file: str
    line: int
    text: str

    @property
    def sources(self):
        return list(dict.fromkeys(c for _, group in REF.findall(self.text) for c in codes(group)))


def topics(root=ROOT):
    result = {}
    numbers = set()
    for p in parts(root):
        text = re.sub(r"(?m)(?<!\\)%.*$", "", read(p))
        hits = list(TOPIC.finditer(text))
        require(len(hits) == len(re.findall(r"(?m)^\\topic\b", text)), f"{p.name} 有无法解析的主题")
        for i, match in enumerate(hits):
            key, number, title = match.groups()
            require(key not in result and key != "home", f"重复的页签 {key}")
            require(number not in numbers, f"重复的小节编号 {number}")
            numbers.add(number)
            end = hits[i+1].start() if i+1 < len(hits) else len(text)
            result[key] = Topic(key, number, title, p.name, text.count("\n", 0, match.start())+1,
                                text[match.start():end])
    return result


def sources(root=ROOT):
    path = root / "调研" / f"{current(root)}-索引.json"
    return validate_sources(json.loads(read(path)))


def validate_sources(rows):
    result = {}
    require(isinstance(rows, list) and rows, "来源索引应是非空列表")
    for row in rows:
        require(isinstance(row, list) and len(row) >= 4, f"缺少标题、说明或来源链接 {row!r}")
        code, title, note, *links = row
        require(isinstance(code, str) and re.fullmatch(r"[A-D][1-9]\d*", code), f"非法编号 {code}")
        require(code not in result, f"重复的资料编号 {code}")
        require(all(isinstance(v, str) and v.strip() for v in (title, note)), f"{code} 标题或说明为空")
        for link in links:
            require(isinstance(link, list) and len(link) == 2 and
                    all(isinstance(v, str) and v.strip() for v in link), f"{code} 链接格式错误")
            url = link[1]
            loc = urlsplit(url)
            require(url.startswith("https://") and loc.hostname and loc.username is None and
                    not re.search(r'[\s<>"\\\x00-\x1f]', url), f"{code} 须为无凭据的 HTTPS 链接")
        result[code] = row
    return result


def escape(text):
    special = {"\\": r"\textbackslash{}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}
    return "".join(special.get(ch, "\\" + ch if ch in "#%&_{}$" else ch) for ch in text)


def texlink(name, url):
    encoded = quote(url, safe=":/?&=.-_%#").replace("%", r"\%").replace("&", r"\&")
    encoded = encoded.replace("_", r"\_").replace("#", r"\#")
    return r"\external{" + encoded + "}{" + escape(name) + "}"


def render_index(v, records):
    md = [f"# {v} 版来源索引", "",
          "与 PDF 中的编号共用同一份数据。每个编号可能包含多个页面，转载和对照页面不能视作独立验证。", ""]
    result = {}
    for pair in ("AB", "CD"):
        tex = ["% 本文件由工具/索引.py生成，请在调研目录修改条目。"]
        for letter in pair:
            tex.append(r"\subt{" + letter + r"\quad " + HEADS[letter] + "}")
            md.extend([f"## {letter}　{HEADS[letter]}", ""])
            for code, title, note, *links in records.values():
                if code[0] != letter:
                    continue
                refs = r"\enspace ".join(texlink(*link) for link in links)
                tex.append(r"\entry{" + "}{".join([code, escape(title), refs, escape(note)]) + "}")
                md.extend([f"### {code}　{title}", "", note, ""])
                md.extend(f"- [{name}]({url})" for name, url in links)
                md.append("")
        result[f"refs-{pair.lower()}.tex"] = "\n".join(tex) + "\n"
    result[f"调研/05-{v}来源.md"] = "\n".join(md)
    return result


def sync(root=ROOT):
    for name, text in render_index(current(root), sources(root)).items():
        p = root / name
        if not p.exists() or read(p) != text:
            write(p, text)


def check(root=ROOT):
    v = current(root)
    pages, refs = topics(root), sources(root)
    expected = render_index(v, refs)
    for name, data in expected.items():
        require((root/name).exists() and read(root/name) == data, f"{name} 未同步，请运行 python 工具/索引.py")
    text = "\n".join(read(f) for f in parts(root))
    text = re.sub(r"(?m)(?<!\\)%.*$", "", text)
    for command, group in REF.findall(text):
        for c in codes(group):
            require(c in refs, f"缺少来源 {c}")
            require(c[0] in ("AB" if command == "cites" else "CD"), f"{c} 使用了错误的索引页")
    for key in re.findall(r"\\(?:pg|tocrow|jump)\{([^}]+)\}", text):
        require(key in pages, f"无法跳转到 {key}")
    for page in pages.values():
        require(page.key in {"sources", "links"} or page.sources, f"{page.key} 缺少资料编号")
    head = read(root / "preamble.tex")
    for required, body in [(r"\hfill " + v + r"\quad ", text), ("版本截止《原神》"+v+"，", text),
                           (r"原神 \textbf{" + v + "}", head), ("详解 · 原神 " + v + "}", head)]:
        require(required in body, f"版本与主文件不符，未找到 {required}")
    require(not re.search(r"TODO|待填写|待填入|FIXME", text), "正文仍有占位符")
    counts = run([sys.executable, "-X", "utf8", "工具/验算.py"], root)
    urls = [link[1] for row in refs.values() for link in row[3:]]
    return {"版本": v, "主题数": len(pages), "来源组": len(refs), "不同网址": len(set(urls)), "验算": counts}


def build(root=ROOT):
    """只在临时目录编译可信的本地源码，拒绝错页或溢出。"""
    report = check(root)
    v = current(root)
    master = MAIN.format(v)
    pages = ["home", *topics(root)]
    require(shutil.which("xelatex"), "未找到 XeLaTeX，请安装 TeX Live 并检查 PATH")
    out = root / ".维护" / v / "预览.pdf"
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        for p in root.glob("*.tex"):
            shutil.copyfile(p, temp/p.name)
        shutil.copytree(root/"icons", temp/"icons")
        for _ in range(2):
            run(["xelatex", "-no-shell-escape", "-halt-on-error", "-interaction=nonstopmode",
                 "-file-line-error", "-jobname=preview", master], temp)
        log = (temp/"preview.log").read_text(encoding="utf8", errors="replace")
        warnings = re.findall(r"(?im)^.*(?:overfull|missing character:|undefined references|"
                              r"multiply defined|rerun to get|LaTeX Warning:|font warning:).*$", log)
        require(not warnings, "排版检查未过\n" + "\n".join(warnings[:12]))
        labels = dict(re.findall(r"\\newlabel\{([^}]+)\}\{\{[^}]*\}\{(\d+)\}", read(temp/"preview.aux")))
        for i, key in enumerate(pages, 1):
            require(labels.get(key) == str(i), f"{key} 预计第 {i} 页，实际为 {labels.get(key)}，检查上页是否溢出")
        require(re.search(r"Output written on preview\.pdf \(" + str(len(pages)) + r" pages?", log),
                f"实际页数异常，预期 {len(pages)} 页，检查末页")
        shutil.copyfile(temp/"preview.pdf", out)
    report.update({"页数": len(pages), "预览": str(out)})
    return report
