#!/usr/bin/env python3
"""Inline the YaaraLabs logo files and the signal motif, unchanged, into prototype/index.html.
Run: python3 -I prototype/tools/build_assets.py   (reads prototype/assets/*.svg)"""
import base64, json, pathlib
root = pathlib.Path(__file__).resolve().parent.parent
rd = lambda n: (root / 'assets' / n).read_text(encoding='utf-8').strip()
svg = {'lockup': rd('yaaralabs-lockup.svg'), 'wordmark': rd('yaaralabs-wordmark.svg'), 'mark': rd('yaaralabs-mark.svg'), 'motif': rd('signal-motif.svg'), 'lineEnd': rd('signal-line-end.svg')}
block = '/*ASSETS:BEGIN*/\n// Inline SVG files, byte for byte as supplied (prototype/assets). Never redraw or recolour them.\nconst SVG=' + json.dumps(svg, ensure_ascii=False) + ';\n/*ASSETS:END*/'
fav = '<link rel="icon" type="image/svg+xml" href="data:image/svg+xml;base64,' + base64.b64encode(rd('yaaralabs-mark-small.svg').encode()).decode() + '">'
p = root / 'index.html'
s = p.read_text(encoding='utf-8')
a, b = s.index('/*ASSETS:BEGIN*/'), s.index('/*ASSETS:END*/') + len('/*ASSETS:END*/')
s = s[:a] + block + s[b:]
import re
s = re.sub(r'(<!--FAVICON-->)(<link rel="icon"[^>]*>)?', lambda m: '<!--FAVICON-->' + fav, s, count=1)
p.write_text(s, encoding='utf-8')
print('assets inlined', {k: len(v) for k, v in svg.items()})
