"""Public weekly ranking collector for Novel IP Archive (best-effort, not an official API)."""
import json, re
from datetime import datetime, timezone, date
from pathlib import Path
from urllib.request import Request, urlopen
from html.parser import HTMLParser
from urllib.parse import urljoin

SOURCES = [
    ("웹툰","네이버시리즈","전체","https://series.naver.com/comic/top100List.series?OSType=pc&categoryCode=ALL&page=1&rankingTypeCode=WEEKLY","naver","웹툰 주간 TOP100"),
    ("웹툰","카카오페이지","드라마","https://page.kakao.com/landing/ranking/10/116/?ranking_type=weekly","kakao","드라마 주간 랭킹"),
    ("웹툰","리디","전체","https://ridibooks.com/bestsellers/webtoon?order=weekly&page=1","ridi","웹툰 주간 베스트"),
    ("웹소설","네이버시리즈","전체","https://series.naver.com/novel/top100List.series?categoryCode=ALL&rankingTypeCode=WEEKLY","naver","웹소설 주간 TOP100"),
    ("웹소설","카카오페이지","판타지","https://page.kakao.com/landing/ranking/10/115/?ranking_type=weekly","kakao","판타지 주간 랭킹"),
    ("웹소설","카카오페이지","로맨스판타지","https://page.kakao.com/landing/ranking/10/69/?ranking_type=weekly","kakao","로판 주간 랭킹"),
    ("웹소설","카카오페이지","현대판타지","https://page.kakao.com/landing/ranking/11/120/?ranking_type=weekly","kakao","현판 주간 랭킹"),
    ("웹소설","문피아","유료연재 주간 베스트","https://m.munpia.com/mobile/extra/rankNovels?page=0&section=plsa.weekly","munpia","최근 7일 누적 구매수 기준 유료연재 주간 베스트"),
]
class AParser(HTMLParser):
 def __init__(self): super().__init__(); self.links=[]; self.cur=None
 def handle_starttag(self,tag,attrs):
  d=dict(attrs)
  if tag=='a' and d.get('href'):
   self.cur={'href':d['href'],'text':'','label':d.get('title') or d.get('aria-label') or d.get('data-title') or d.get('data-name') or ''}
 def handle_data(self,data):
  if self.cur is not None: self.cur['text']+=data
 def handle_endtag(self,tag):
  if tag=='a' and self.cur is not None:
   self.cur['text']=re.sub(r'\s+',' ',self.cur['text']).strip()
   if self.cur['text']: self.links.append(self.cur)
   self.cur=None

def fetch(url, render_js=False):
 if render_js:
  from playwright.sync_api import sync_playwright
  with sync_playwright() as p:
   browser=p.chromium.launch(headless=True)
   page=browser.new_page(locale='ko-KR')
   page.goto(url,wait_until='domcontentloaded',timeout=60000)
   page.wait_for_timeout(3500)
   body=page.content(); browser.close(); return body
 req=Request(url,headers={'User-Agent':'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131 Safari/537.36','Accept-Language':'ko-KR,ko;q=0.9'})
 with urlopen(req,timeout=30) as r: return r.read().decode('utf-8','replace')

def week_key():
 y,w,_=date.today().isocalendar(); return f'{y}-W{w:02d}'
def valid_link(family,href):
 h=href.lower()
 return (('/novel/detail' in h or '/comic/detail' in h) if family=='naver' else ('/books/' in h if family=='ridi' else ('/content/' in h if family=='kakao' else ('novel.munpia.com/' in h or '/novel/detail/' in h or '/novel/' in h))))

GENRES=['현대판타지','로맨스판타지','전쟁·밀리터리','대체역사','라이트노벨','판타지','무협','로맨스','스포츠','드라마','퓨전','게임','미스터리','역사','공포','SF']
def parse_munpia_text(text):
 t=re.sub(r'\s+',' ',text).strip(); purchases=None
 m=re.match(r'^\s*\d+\s+(?:\d+\s+)?(?:\(([\d,.]+)만\)\s*)?',t)
 if m:
  if m.group(1): purchases=round(float(m.group(1).replace(',',''))*10000)
  t=t[m.end():]
 changed=True
 while changed:
  changed=False; t=t.lstrip(' ,·')
  for g in GENRES:
   if t.startswith(g): t=t[len(g):]; changed=True; break
  if not changed:
   f=re.match(r'^(?:UP|완결|공모전|신작)\b\s*',t)
   if f: t=t[f.end():]; changed=True
 chapters=views=None
 tail=re.search(r'\s+총\s*(\d+)\s*화\s+([\d,.]+)\s*만\s+(\d{4}\.\d{2}\.\d{2})$',t)
 if tail:
  chapters=int(tail.group(1)); views=round(float(tail.group(2).replace(',',''))*10000); t=t[:tail.start()].strip()
 parts=t.split(); author=parts.pop() if len(parts)>1 else ''; title=' '.join(parts).strip() if parts else t.strip()
 return title or text.strip(),author,purchases,chapters,views

def fetch_detail_title(detail_url):
 """Try authoritative title metadata on the work detail page; never guess a split."""
 try:
  page=fetch(detail_url)
  patterns=[
   r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)',
   r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:title["\']',
   r'<meta[^>]+name=["\']twitter:title["\'][^>]+content=["\']([^"\']+)',
   r'<title[^>]*>(.*?)</title>'
  ]
  for pat in patterns:
   m=re.search(pat,page,re.I|re.S)
   if m:
    value=re.sub(r'<[^>]+>','',m.group(1)).replace('&amp;','&').replace('&#39;',"'").replace('&quot;','"').strip()
    value=re.sub(r'\s*[|｜-]\s*(네이버 시리즈|네이버 시리즈온|카카오페이지|리디|문피아).*$', '', value).strip()
    if 1<len(value)<=90: return value
 except Exception:
  pass
 return ''

def looks_like_card_text(text):
 t=text.strip()
 return bool(re.search(r'(?:연재무료|무료연재|완결|총\s*\d+화|\d{1,4}화|\d{1,4}다몽)$',t) or re.search(r'[가-힣]\d{1,4}[가-힣]{1,8}$',t))

def parse_links(medium,platform,category,url,family,basis,content):
 parser=AParser(); parser.feed(content); out=[]; seen=set()
 for a in parser.links:
  href=urljoin(url,a['href'])
  if not valid_link(family,href): continue
  raw=a['text'].strip()
  if len(raw)<2: continue
  if family=='munpia': title,author,purchases,chapters,views=parse_munpia_text(raw)
  else:
   # Prefer a dedicated title/ARIA label over the full card's concatenated visible text.
   label=re.sub(r'\s+',' ',a.get('label','')).strip()
   title=label if label and len(label)<=90 else raw
   title=re.sub(r'^\s*(?:\d{1,3}\s*)?(?:UP|신작|완결|연재무료)\s*','',title).strip()
   # If the link text appears to contain chapter/status/author fragments, ask the detail page metadata.
   if (not label or title==raw) and looks_like_card_text(title):
    canonical=fetch_detail_title(href)
    if canonical: title=canonical
   author=''; purchases=chapters=views=None
  if len(title)>90 or title in {'상세보기','더보기','전체보기','웹소설','웹툰','랭킹'}: continue
  identity=(href.rstrip('/').lower(),title.lower())
  if identity in seen: continue
  seen.add(identity)
  out.append({'medium':medium,'platform':platform,'week':week_key(),'category':category,'rank':len(out)+1,'title':title,'author':author,'publisher':'','views':views,'totalViews':views,'totalMetricLabel':'누적 조회수' if views is not None else '','weeklyPurchases':purchases,'chapters':chapters,'basis':basis,'checked':date.today().isoformat(),'link':href,'source':url,'note':basis+' · 공개 페이지에서 식별 가능한 수치만 기록.','capturedAt':datetime.now(timezone.utc).isoformat()})
  if len(out)>=100: break
 return out

def main():
 now=datetime.now(timezone.utc).isoformat(); records=[]; status={}
 for medium,platform,category,url,family,basis in SOURCES:
  key=f'{medium}|{platform}|{category}'
  try:
   content=fetch(url,render_js=(family=='kakao'))
   rows=parse_links(medium,platform,category,url,family,basis,content)
   if not rows: raise RuntimeError('페이지 렌더링 후에도 작품 링크를 식별하지 못함. 구조 변경 또는 접근 제한 가능')
   records.extend(rows); status[key]={'ok':True,'count':len(rows),'source':url,'basis':basis}
  except Exception as e: status[key]={'ok':False,'error':str(e),'source':url,'basis':basis}
 status['웹소설|리디|전체']={'ok':False,'skipped':True,'reason':'동일 기준의 공식 공개 웹소설 주간 랭킹을 확인하지 못해 자동 수집하지 않음.'}
 feed={'generatedAt':now,'week':week_key(),'source':'공식 공개 랭킹 페이지 수집기','records':records,'status':status,'notes':['공식 제휴 API가 아닌 공개 랭킹 페이지 기반의 최선 노력 수집기입니다.','플랫폼별 순위 집계 기준은 서로 다를 수 있습니다.','문피아 괄호 수치는 주간 구매 지표, 총 회차 뒤 만 단위 수치는 누적 조회수로 분리합니다.','공개되지 않은 조회수·다운로드 수는 임의로 추정하지 않습니다.','카카오페이지는 Playwright 브라우저 렌더링으로 공개 페이지 수집을 시도합니다. 구조 변경이나 접근 제한 시 실패할 수 있습니다.','리디 웹소설은 동일 기준의 공개 주간 랭킹을 확인하지 못해 제외합니다.']}
 Path('data').mkdir(exist_ok=True); path=Path('data/feed.json'); old={'records':[]}
 if path.exists():
  try: old=json.loads(path.read_text(encoding='utf-8'))
  except Exception: pass
 merged={}
 for r in old.get('records',[]):
  key=((r.get('medium') or '웹툰'),r.get('week'),r.get('platform'),r.get('category'),(r.get('link') or r.get('title') or '').rstrip('/').lower())
  merged[key]=r
 for r in records:
  key=(r['medium'],r['week'],r['platform'],r['category'],(r.get('link') or r.get('title') or '').rstrip('/').lower())
  merged[key]=r
 feed['records']=list(merged.values()); path.write_text(json.dumps(feed,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps(status,ensure_ascii=False,indent=2))
if __name__=='__main__': main()
