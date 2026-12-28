"""Collect public weekly ranking snapshots for webtoons and web novels.

This is a best-effort public-page parser, not an official partner API client.
It deliberately records source/basis and never fabricates undisclosed metrics.
"""
import json, re
from datetime import datetime, timezone, date
from pathlib import Path
from urllib.request import Request, urlopen
from html.parser import HTMLParser
from urllib.parse import urljoin

# type, platform, category, URL, parser family, basis label
SOURCES = [
    ("웹툰", "네이버시리즈", "전체", "https://series.naver.com/comic/top100List.series?OSType=pc&categoryCode=ALL&page=1&rankingTypeCode=WEEKLY", "naver", "웹툰 주간 TOP100"),
    ("웹툰", "카카오페이지", "전체", "https://page.kakao.com/landing/ranking/10/115/?ranking_type=weekly", "kakao", "웹툰 주간 랭킹"),
    ("웹툰", "리디", "전체", "https://ridibooks.com/bestsellers/webtoon?order=weekly&page=1", "ridi", "웹툰 주간 베스트"),
    ("웹소설", "네이버시리즈", "전체", "https://series.naver.com/novel/top100List.series?categoryCode=ALL&rankingTypeCode=WEEKLY", "naver", "웹소설 주간 TOP100"),
    ("웹소설", "카카오페이지", "판타지", "https://page.kakao.com/landing/ranking/10/115/?ranking_type=weekly", "kakao", "판타지 주간 랭킹"),
    ("웹소설", "카카오페이지", "로맨스판타지", "https://page.kakao.com/landing/ranking/10/69/?ranking_type=weekly", "kakao", "로판 주간 랭킹"),
    ("웹소설", "카카오페이지", "현대판타지", "https://page.kakao.com/landing/ranking/11/120/?ranking_type=weekly", "kakao", "현판 주간 랭킹"),
    ("웹소설", "문피아", "유료연재 주간 베스트", "https://m.munpia.com/mobile/extra/rankNovels?page=0&section=plsa.weekly", "munpia", "최근 7일 누적 구매수 기준 유료연재 주간 베스트"),
]

class AParser(HTMLParser):
    def __init__(self):
        super().__init__(); self.links=[]; self.cur=None
    def handle_starttag(self, tag, attrs):
        attrs=dict(attrs)
        if tag=='a' and attrs.get('href'):
            self.cur={'href':attrs['href'],'text':''}
    def handle_data(self, data):
        if self.cur is not None: self.cur['text'] += data
    def handle_endtag(self, tag):
        if tag=='a' and self.cur is not None:
            self.cur['text']=re.sub(r'\s+',' ',self.cur['text']).strip()
            if self.cur['text']: self.links.append(self.cur)
            self.cur=None

def fetch(url):
    req=Request(url,headers={'User-Agent':'Mozilla/5.0 (compatible; NovelIPArchive/1.1)','Accept-Language':'ko-KR,ko;q=0.9'})
    with urlopen(req,timeout=30) as r: return r.read().decode('utf-8','replace')

def week_key():
    y,w,_=date.today().isocalendar(); return f'{y}-W{w:02d}'

def valid_link(family, href):
    h=href.lower()
    if family=='naver': return '/novel/detail' in h or '/comic/detail' in h
    if family=='ridi': return '/books/' in h
    if family=='kakao': return '/content/' in h
    if family=='munpia': return 'novel.munpia.com/' in h or '/novel/' in h or '/book/' in h
    return False

def parse_links(medium, platform, category, url, family, basis, html):
    parser=AParser(); parser.feed(html); out=[]; seen=set()
    for a in parser.links:
        title=a['text'].strip(); href=urljoin(url,a['href'])
        if not valid_link(family, href) or len(title)<2 or title in seen: continue
        if title in {'상세보기','더보기','전체보기','웹소설','웹툰','랭킹'}: continue
        # Avoid common navigation/genre labels and obvious button text.
        if len(title)>90: continue
        seen.add(title)
        out.append({
            'medium':medium,'platform':platform,'week':week_key(),'category':category,
            'rank':len(out)+1,'title':title,'publisher':'','views':None,
            'metricLabel':'','basis':basis,'checked':date.today().isoformat(),
            'link':href,'source':url,'note':basis+' · 공개 페이지에서 작품 링크 수집. 별도 지표는 페이지 공개 시에만 기록.',
            'capturedAt':datetime.now(timezone.utc).isoformat()
        })
        if len(out)>=100: break
    return out

def main():
    now=datetime.now(timezone.utc).isoformat(); records=[]; status={}
    for medium,platform,category,url,family,basis in SOURCES:
        key=f'{medium}|{platform}|{category}'
        try:
            html=fetch(url)
            rows=parse_links(medium,platform,category,url,family,basis,html)
            if not rows: raise RuntimeError('페이지는 열렸지만 작품 링크를 식별하지 못함(페이지 구조 변경 또는 JS 렌더링 가능)')
            records.extend(rows); status[key]={'ok':True,'count':len(rows),'source':url,'basis':basis}
        except Exception as e:
            status[key]={'ok':False,'error':str(e),'source':url,'basis':basis}
    # Ridibooks web-novel weekly source could not be verified as a public, same-basis weekly ranking.
    status['웹소설|리디|전체']={'ok':False,'skipped':True,'reason':'동일 기준의 공식 공개 웹소설 주간 랭킹 페이지를 확인하지 못해 자동 수집하지 않음.'}
    feed={'generatedAt':now,'week':week_key(),'source':'공식 공개 랭킹 페이지 수집기','records':records,'status':status,'notes':[
        '공식 제휴 API가 아니라 각 플랫폼의 공개 랭킹 페이지를 읽는 최선 노력(best-effort) 수집기입니다.',
        '웹툰과 웹소설은 medium 필드로 분리되며, 주차별 기록은 과거 스냅샷을 보존합니다.',
        '플랫폼별 순위 산식과 집계기간은 다를 수 있어 플랫폼 간 순위를 직접 비교하지 마세요.',
        '문피아 유료연재 주간 베스트는 최근 7일 누적 구매수 기준이며, 타 플랫폼의 주간 TOP100과 동일 지표가 아닙니다.',
        '조회수/다운로드 수가 공개되지 않으면 임의 수치를 넣지 않습니다.',
        '리디 웹소설은 동일 기준의 공식 공개 주간 랭킹을 확인하지 못해 자동 수집에서 제외했습니다.',
        '페이지 접근 제한, JS 렌더링, CORS, 구조 변경에 따라 일부 수집이 실패할 수 있습니다.'
    ]}
    Path('data').mkdir(exist_ok=True); path=Path('data/feed.json'); old={'records':[]}
    if path.exists():
        try: old=json.loads(path.read_text(encoding='utf-8'))
        except Exception: pass
    # Preserve old snapshots. Same week/type/platform/category/title is refreshed in place.
    merged={((r.get('medium') or '웹툰'),r.get('week'),r.get('platform'),r.get('category'),r.get('title')):r for r in old.get('records',[])}
    for r in records:
        merged[(r['medium'],r['week'],r['platform'],r['category'],r['title'])]=r
    feed['records']=list(merged.values())
    path.write_text(json.dumps(feed,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(status,ensure_ascii=False,indent=2))

if __name__=='__main__': main()
