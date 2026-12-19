#!/usr/bin/env python3
"""Embed Instrument Serif, Hanken Grotesk and JetBrains Mono (all SIL Open Font License) in prototype/index.html as base64 @font-face rules,
so the page makes no outside request. Latin subset only (English only). Files are kept in prototype/assets/fonts.
First run needs the network to download them from Google Fonts; later runs use the saved files.
Usage: python3 -I prototype/tools/build_fonts.py"""
import base64, pathlib, re, urllib.request
root = pathlib.Path(__file__).resolve().parent.parent
fdir = root / 'assets' / 'fonts'; fdir.mkdir(parents=True, exist_ok=True)
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
API = 'https://fonts.googleapis.com/css2?family=Hanken+Grotesk:wght@400;500;600;700&family=Instrument+Serif:ital@0;1&family=JetBrains+Mono:wght@400;500&display=swap'
cssf = fdir / 'google-fonts.css'
if not cssf.exists():
    cssf.write_text(urllib.request.urlopen(urllib.request.Request(API, headers={'User-Agent': UA})).read().decode())
css = cssf.read_text()
faces = {}
for blk in re.findall(r'@font-face\s*\{([^}]*)\}', css):
    g = lambda k: (re.search(k + r':\s*([^;]+);', blk) or [None, ''])[1].strip().strip("'")
    rng = g('unicode-range')
    if not rng.startswith('U+0000-00FF'): continue                      # latin subset
    url = re.search(r'url\(([^)]+)\)', blk).group(1)
    key = (g('font-family'), g('font-style'), url)
    faces.setdefault(key, []).append(int(g('font-weight')))
out = []
for (fam, style, url), ws in faces.items():
    name = re.sub(r'[^a-z0-9]+', '-', (fam + '-' + style).lower()) + '-' + url.rsplit('/', 1)[1]
    f = fdir / name
    if not f.exists(): f.write_bytes(urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA})).read())
    w = '%d %d' % (min(ws), max(ws)) if len(ws) > 1 else str(ws[0])
    out.append("@font-face{font-family:'%s';font-style:%s;font-weight:%s;font-display:swap;src:url(data:font/woff2;base64,%s) format('woff2')}" % (fam, style, w, base64.b64encode(f.read_bytes()).decode()))
block = '/*FONTS:BEGIN*/\n' + '\n'.join(out) + '\n/*FONTS:END*/'
p = root / 'index.html'; s = p.read_text(encoding='utf-8')
a, b = s.index('/*FONTS:BEGIN*/'), s.index('/*FONTS:END*/') + len('/*FONTS:END*/')
p.write_text(s[:a] + block + s[b:], encoding='utf-8')
print('embedded', len(out), 'font files,', sum(len(x) for x in out) // 1024, 'KB of CSS')
