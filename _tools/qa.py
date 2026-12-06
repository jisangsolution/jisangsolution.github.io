"""GG 준법·QA 게이트 (A3) v0.2 — v2.1: go/ 경유 페이지 mailto 검사, Cloudflare 비콘만 외부 요청 허용 — push 전 1회 실행.
사용: python3 _tools/qa.py [index.html 경로] [스크린샷 출력 폴더]
종료 코드 0 = 통과, 1 = 실패. '_' 로 시작하는 폴더라 GitHub Pages(Jekyll)에 게시되지 않는다.
"""
import json, re, sys, os, urllib.parse
from playwright.sync_api import sync_playwright

SRC = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else 'index.html')
OUT = sys.argv[2] if len(sys.argv) > 2 else '/tmp/gg_qa'
os.makedirs(OUT, exist_ok=True)
html = open(SRC, encoding='utf-8').read()
fails, notes = [], []

# 1) 표현표(코덱스 H2) — 공백·특수문자 정규화 후 대조. 고객 조직 명칭과 E10 고지문은 허용 문맥.
FORBID = ['자문', '감정평가사', '감정평가법인', 'AI감정', '시세감정', '적정가', '가액산정', '공인중개사',
          '부동산중개', '중개해', '매물', '수익률', '확실한수익', '최고', '유일', '1위', '혁신', '보장']
ALLOW_CTX = ['자산관리·감정평가·중개·세무']  # U-GG-8: 고객 조직 명칭
text = re.sub(r'<script.*?</script>|<style.*?</style>|<[^>]+>', ' ', html, flags=re.S)
norm = re.sub(r'[\s·,.\-()]', '', text)
for a in ALLOW_CTX:
    norm = norm.replace(re.sub(r'[\s·,.\-()]', '', a), '')
for w in FORBID:
    if w in norm:
        fails.append(f'표현표: "{w}"')
if '투자' in norm and norm.count('투자') != norm.count('가격투자거래판단'):
    fails.append('표현표: "투자"가 E10 고지문 밖에 있음')

# 2) 구조화 데이터
for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
    try: json.loads(m)
    except Exception as e: fails.append(f'JSON-LD 파싱 실패: {e}')

# 3) 링크 — 앵커 대상 존재, mailto 수신자·[GG-WEB] 태그
ids = set(re.findall(r'id="([^"]+)"', html))
for h in re.findall(r'href="#([^"]+)"', html):
    if h not in ids: fails.append(f'앵커 없음: #{h}')
GO = os.path.join(os.path.dirname(SRC), 'go')
pages = [('index', html)] + [(f, open(os.path.join(GO, f), encoding='utf-8').read()) for f in sorted(os.listdir(GO))] if os.path.isdir(GO) else [('index', html)]
for name, src in pages:
    for h in re.findall(r'href="(mailto:[^"]+)"', src):
        d = urllib.parse.unquote(h.replace('&amp;', '&'))
        if not d.startswith('mailto:contact@jisangsolution.com?subject=[GG-WEB]'):
            fails.append(f'{name} mailto 형식: {d[:60]}')
    if name != 'index':
        if 'noindex' not in src: fails.append(f'{name}: noindex 없음')
        if name != 'copy.html' and 'href="mailto:' not in src: fails.append(f'{name}: mailto 없음')
for h in re.findall(r'href="(go/[^"#]+)"', html):
    if not os.path.isfile(os.path.join(os.path.dirname(SRC), h)): fails.append(f'go 링크 대상 없음: {h}')
if 'TOKEN_PLACEHOLDER' in ''.join(s for _, s in pages): fails.append('Cloudflare 비콘 토큰 자리표시자 남음')
ALLOW_EXT = ('https://static.cloudflareinsights.com/', 'https://cloudflareinsights.com/')

# 4) 렌더 — 2시점(0.3초·3초), 390·1280폭, 가로 넘침·콘솔 오류·외부 요청·용량
with sync_playwright() as p:
    b = p.chromium.launch()
    for w, h in ((390, 844), (1280, 800)):
        errs, ext, size = [], [], [0]
        pg = b.new_page(viewport={'width': w, 'height': h})
        pg.route(re.compile(r'https://(static\.)?cloudflareinsights\.com/.*'), lambda r: r.fulfill(status=200, body='', content_type='application/javascript'))  # 비콘은 실서버 검증(U-GG-13)
        pg.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
        pg.on('request', lambda r: ext.append(r.url) if r.url.startswith('http') and not r.url.startswith(ALLOW_EXT) else None)
        pg.on('response', lambda r: size.__setitem__(0, size[0] + len(r.body() or b'')) if r.url.startswith('file:') else None)
        pg.goto('file://' + SRC)
        pg.wait_for_timeout(300); pg.screenshot(path=f'{OUT}/{w}_0.3s.png')
        pg.wait_for_timeout(2700); pg.screenshot(path=f'{OUT}/{w}_3s_full.png', full_page=True)
        if pg.evaluate('document.documentElement.scrollWidth > innerWidth'): fails.append(f'{w}폭 가로 넘침')
        if errs: fails.append(f'{w}폭 콘솔 오류: {errs[:2]}')
        if ext: fails.append(f'{w}폭 외부 요청: {ext[:2]}')
        notes.append(f'{w}폭 로컬 전송량 {size[0]//1024}KB')
        if size[0] > 1.5 * 1024 * 1024: fails.append(f'{w}폭 용량 예산 1.5MB 초과')
    b.close()

print('\n'.join(notes))
print('PASS' if not fails else 'FAIL\n- ' + '\n- '.join(fails))
sys.exit(1 if fails else 0)
