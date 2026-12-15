"""由调研/7.2-索引.json 一次生成两个索引分文件。仅改正文时无需运行。"""
from pathlib import Path
from urllib.parse import quote
import json
root = Path(__file__).resolve().parents[1]
records = json.loads((root/'调研/7.2-索引.json').read_text(encoding='utf-8'))
heads = dict(A='版本公告与更新专题',B='基本规则与计算模型',C='角色天赋及队伍条件',D='实测、装备与资料对照')
def texlink(name,url):
    url = quote(url, safe=':/?&=.-_').replace('%',r'\%').replace('&',r'\&').replace('_',r'\_')
    return r'\external{'+url+'}{'+name+'}'
for pair in ['AB','CD']:
    out=['% 本文件由工具/索引.py生成，请在调研目录修改条目。']
    for letter in pair:
        out.append(r'\subt{'+letter+r'\quad '+heads[letter]+'}')
        for id,title,comment,*links in records:
            if not id.startswith(letter): continue
            refs=r'\enspace '.join(texlink(*x) for x in links)
            out.append(r'\entry{'+id+'}{'+title+'}{'+refs+'}{'+comment+'}')
    (root/('refs-'+pair.lower()+'.tex')).write_text('\n'.join(out)+'\n',encoding='utf-8')

md = ['# 7.2 版来源索引', '',
      '与 PDF 中的编号共用同一份数据。每个编号可能包含多个页面，转载和对照页面不能视作独立验证。', '']
for letter, heading in heads.items():
    md.extend([f'## {letter}　{heading}', ''])
    for code, title, note, *links in records:
        if not code.startswith(letter):
            continue
        md.extend([f'### {code}　{title}', '', note, ''])
        md.extend(f'- [{name}]({url})' for name, url in links)
        md.append('')
(root/'调研/05-7.2来源.md').write_text('\n'.join(md),encoding='utf-8')

