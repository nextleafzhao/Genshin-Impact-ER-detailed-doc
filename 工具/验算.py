"""用标准库重算复核稿中的参数表和典型算例，再与对应小节中的印刷值比对。"""
import json
import math
import re
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
BODY = '\n'.join((ROOT / f'part{i}.tex').read_text(encoding='utf8') for i in range(1, 8))
PAGES = {p.partition('}')[0]: p.partition('}')[2] for p in BODY.split(r'\topic{')[1:]}
checked = 0


def require(ok, message):
    if not ok:
        raise ValueError(message)


def printed(key, value, decimals=0, suffix=''):
    global checked
    token = f'{value:.{decimals}f}' + suffix
    require(re.search(r'(?<![0-9.])' + re.escape(token) + r'(?![0-9])', PAGES[key]),
            f'未在 {key} 页找到预期结果 {token}')
    checked += 1


def resist(x):
    if x < 0:
        return 1 - x / 2
    return 1 - x if x < .75 else 1 / (4*x + 1)


def em(m, numerator, denominator):
    return numerator * m / (m + denominator)


def mix(*hits):
    weights = (.60, .30, .05, .05)
    return sum(w*d for w, d in zip(weights, sorted(hits, reverse=True)))


def direct(x, k, b=.14, m=400, bonus=0, flat=0, res=.10):
    return (x*k*(1+b)*(1+em(m, 6, 2000)+bonus)+flat)*resist(res)


# 微粒、满辉增益、附着衰减及抗性
for base in (3, 1.8):
    printed('party', base*1.5, 1)
for unit, rate in ((100, .9), (1000, .6), (100, 1), (100, 2.25)):
    printed('moonteam', 36*unit/rate)
printed('au', 9.5/.8, 3)
printed('au', 9.5/.8*1.6)
printed('base', 1+.60*1.20, 2)
printed('base', (resist(.1-.4)/resist(.1)-1)*100, 1, r'\%')
require(math.isclose(resist(.75), .25), '抗性函数的分界点错误')

for a, b in ((2.78, 1400), (16, 2000), (5, 1200), (6, 2000), (4.44, 1400)):
    for m in (400, 800):
        printed('em', 100*em(m, a, b), 2, r'\%')
L = 1446.85
printed('em', (L/1077.44-1)*100, 1, r'\%')

# 常规反应。先保留中间精度，显示时再舍入。
normal = 3000*1.5*.5*resist(.1)
added = 1.15*L*(1+em(400, 5, 1200))
aggravated = (3000+added)*1.5*.5*resist(.1)
for v in (normal, normal*1.5*(1+em(400, 2.78, 1400)), added, aggravated, aggravated+2*normal):
    printed('amp', v)
printed('trans', L*2.75*(1+em(400, 16, 2000))*resist(.1))
printed('freeze', 2*math.sqrt(5*2*min(.8, 1)+4)-4, 2)
printed('amp', 6+5*min(.8, 1))
shield = 1851.06*(1+em(400, 4.44, 1400))*1.15
printed('freeze', shield, 2)
printed('freeze', shield*2.5)
printed('freeze', 1851.06*(1+em(400, 40/9, 1400))*1.15*2.5)
for n in (1, 2):
    printed('cores', n*L*3*(1+em(800, 16, 2000))*resist(.1))

# 每种暴击组合都要先排序。
printed('weight', mix(4000, 10000, 6000))
combos = [(100,80), (200,80), (100,160), (200,160)]
results = [mix(*values) for values in combos]
for (x, y), d in zip(combos, results):
    require(f'&{x}&{y}&' in PAGES['weight'] and
            re.search(fr'&{x}&{y}&[^&\n]+&{d:.0f}\\rw', PAGES['weight']), '暴击表数值不匹配')
    checked += 1
printed('weight', sum(results)/4, 1)
printed('weight', mix(150,120))
printed('weight', 10000*1.15)
cloud = direct(L, 3)
printed('lc', cloud, 2)
printed('lc', mix(cloud, 5000))
printed('lc', direct(2000*.65, 3), 1)
printed('lb', 800*3*2.736, 1)
printed('crys', mix(5000,3000)*resist(.10-.20))

# 逐格比对冻存层数表，特别检查从 0 次到 1 次的跳变。
for i, values in enumerate((
    [str(n) for n in range(13)],
    ['1.00'] + [f'{1.40+.05*n:.2f}' for n in range(1,13)],
    ['20'] + [str(28+n) for n in range(1,13)]
)):
    require('&' + '&'.join(values) + r'\rw' in PAGES['sc'], f'冻存表第 {i+1} 行有差异')
    checked += len(values)

for base, step in ((131.33, .9), (43.78, .3)):
    pct = base+40*step
    printed('mitya', pct, 2, r'\%')
    printed('mitya', pct*2000/100)
printed('vesna', direct(2000*2.016*1.2, 1))
flat = min((55000-40000)/1000*260, 6500)
printed('vesna', flat)
printed('vesna', direct(2000*2.016*1.2, 1, flat=flat, res=.10-.35))

printed('sc', 50+28+8, 0, r'\%')
# 两个完整算例。不在中间环节取整，前后手顺序与每段贡献排序分开验算。
hydro_first, pyro_first = 300+900*1.5, 900+300*2
for answer in (hydro_first, pyro_first, hydro_first-pyro_first):
    printed('vapcase', answer)
require(math.isclose(.8-.5*1, .3) and .8 <= 2*.5 and 1.6 <= 1*2, '蒸发余量错误')
w = direct(L, .75, m=0)
ice = direct(L, 2, m=0, res=.30)
wd, cd = mix(2*w, w), mix(2*ice, 2.5*ice)
for factor in (w, ice):
    printed('starcase', factor, 2)
for damage in (wd, cd, wd+cd):
    printed('starcase', damage)

records = json.loads((ROOT/'调研/7.2-索引.json').read_text(encoding='utf8'))
ids = [record[0] for record in records]
urls = [url for _, _, _, *links in records for label, url in links]
require(len(ids) == len(set(ids)), '有重复的资料编号')
require(all(urlparse(url).scheme == 'https' and urlparse(url).netloc for url in urls), '资料 URL 格式错误')
for group in re.findall(r'\\(?:cites|clinks)\{([^}]+)\}', BODY):
    for code in re.findall('[A-D][0-9]+', group):
        require(code in ids, f'未找到资料编号 {code}')
for ref in re.findall(r'\\(?:pg|tocrow)\{([^}]+)\}', BODY):
    require(ref in PAGES, f'未找到页签 {ref}')
print(f'已比对 {checked} 个数值、{len(PAGES)} 个主题页及 {len(ids)} 组资料编号。索引含 {len(urls)} 个外部链接。')

