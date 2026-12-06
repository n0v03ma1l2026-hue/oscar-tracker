import os,json,re,datetime,unicodedata
from pathlib import Path
import requests
from bs4 import BeautifulSoup
SOURCE='https://boxofficewatch.com/awards/'
key=os.environ['TMDB_API_KEY']
s=requests.Session(); s.headers['User-Agent']='OscarTracker/1.0 (personal movie tracker)'
def get(url,**params):
 r=s.get(url,params=params,timeout=40);r.raise_for_status();return r

def tmdb(path,**params): return get('https://api.themoviedb.org/3/'+path,api_key=key,**params).json()
def norm(t): return ''.join(c for c in unicodedata.normalize('NFKD',t.casefold()) if c.isalnum() and not unicodedata.combining(c))
html=BeautifulSoup(get(SOURCE).text,'html.parser')
films={}
for table in html.find_all('table'):
 headers=[x.get_text(' ',strip=True).lower() for x in table.select('thead th') or table.select('tr th')]
 if not any('rank' in x for x in headers): continue
 heading=table.find_previous(['h2','h3','h4'])
 category=heading.get_text(' ',strip=True) if heading else 'Corrida pelo Oscar'
 for i,row in enumerate(table.select('tr')):
  cells=row.find_all('td')
  if not cells: continue
  img=row.find('img',alt=True)
  match=re.search(r'^(.*?)\s*\((20\d\d)\)\s*poster',img['alt'],re.I) if img else None
  if not match: continue
  title,year=match.groups(); k=(norm(title),year)
  f=films.setdefault(k,{'source_title':title,'year':year,'categories':[],'rank':999})
  if category not in f['categories']:f['categories'].append(category)
  f['rank']=min(f['rank'],i)
if len(films)<10: raise RuntimeError('Fonte retornou poucos filmes; estrutura HTML pode ter mudado. Publicação cancelada.')
movies=[]; unmatched=[]
for f in films.values():
 results=tmdb('search/movie',query=f['source_title'],year=f['year'],language='en-US').get('results',[])
 matches=[r for r in results if norm(f['source_title']) in (norm(r.get('title','')),norm(r.get('original_title',''))) and str(r.get('release_date',''))[:4]==f['year']]
 if not matches: unmatched.append(f['source_title']); continue
 mid=matches[0]['id']; d=tmdb(f'movie/{mid}',language='pt-BR',append_to_response='credits,watch/providers')
 br=d.get('watch/providers',{}).get('results',{}).get('BR',{})
 providers={k:[x['provider_name'] for x in br.get(k,[])] for k in ['flatrate','rent','buy','free','ads']}
 movies.append(dict(f,id=mid,title=d['title'],original=d.get('original_title'),poster=d.get('poster_path'),overview=d.get('overview'),release=d.get('release_date'),director=', '.join(x['name'] for x in d.get('credits',{}).get('crew',[]) if x['job']=='Director'),providers=providers,link=br.get('link')))
if len(movies)<10: raise RuntimeError('Poucos filmes identificados no TMDB; publicação cancelada.')
unique={}
for f in movies:
 if f['id'] in unique:
  old=unique[f['id']];old['categories']=sorted(set(old['categories']+f['categories']));old['rank']=min(old['rank'],f['rank'])
 else: unique[f['id']]=f
# Letterboxd: only matched Oscar movies are published.
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
PROFILE='https://letterboxd.com/allyson_aqui/'
PUBLISHED='https://n0v03ma1l2026-hue.github.io/oscar-tracker/movies.json'
seed=json.loads(os.environ['LETTERBOXD_HISTORY'])
if not isinstance(seed,list): raise RuntimeError('LETTERBOXD_HISTORY deve conter a lista JSON fornecida.')
seed_index={}
for r in seed: seed_index.setdefault((norm(r['title']),str(r['year'])),[]).append(r)
previous={}
try:
 response=s.get(PUBLISHED,params={'_':datetime.datetime.now().timestamp()},timeout=40)
 if response.status_code!=404:
  response.raise_for_status()
  previous={int(m['id']):m['letterboxd'] for m in response.json()['movies'] if m.get('letterboxd')}
except (requests.RequestException,ValueError,KeyError) as exc:
 raise RuntimeError('Não foi possível recuperar a publicação anterior; evitando perder avaliações.') from exc
rss_status='ok'; recent=[]
def field(item,name):
 return next((c.text for c in item if c.tag.split('}')[-1]==name),None)
try:
 root=ET.fromstring(get(PROFILE+'rss/').content)
 if root.tag!='rss': raise ValueError('RSS inválido')
 for item in root.findall('./channel/item'):
  title=field(item,'filmTitle'); year=field(item,'filmYear')
  if not title or not year: continue
  try: stamp=parsedate_to_datetime(field(item,'pubDate')).timestamp()
  except (TypeError,ValueError,OverflowError): continue
  rating=field(item,'memberRating'); mid=field(item,'movieId')
  r=dict(title=title,year=year,watched=True,stamp=stamp,mid=int(mid) if mid and mid.isdigit() else None)
  if rating:
   try:
    v=float(rating)
    if 0.5<=v<=5: r['rating']=v
   except ValueError: pass
  recent.append(r)
except (requests.RequestException,ET.ParseError,ValueError):
 rss_status='unavailable'; recent=[]
 print('Aviso: RSS indisponível; preservando histórico e publicação anterior.')
# Export was taken on 2026-12-06 04:31 UTC. Older diary entries must not
# overwrite the exported rating, which may have been changed after logging.
cutoff=datetime.datetime(2026,12,6,4,31,tzinfo=datetime.timezone.utc).timestamp()
for f in unique.values():
 names={norm(f.get(k) or '') for k in ('title','original','source_title')}
 candidates=[r for n in names for r in seed_index.get((n,str(f['year'])),[])]
 state={}
 if len(candidates)==1:
  state={'watched':True,'stamp':cutoff}
  if 'rating' in candidates[0]: state['rating']=candidates[0]['rating']
 old=previous.get(f['id'],{})
 if old.get('stamp',0)>=state.get('stamp',0): state.update(old)
 for r in sorted(recent,key=lambda x:x['stamp']):
  matched=r['mid']==f['id'] if r['mid'] is not None else norm(r['title']) in names and str(r['year'])==str(f['year'])
  if matched and r['stamp']>=state.get('stamp',0):
   state.update(watched=True,stamp=r['stamp'])
   if 'rating' in r: state['rating']=r['rating']
 if state: f['letterboxd']=state
print(f"Letterboxd: {sum(bool(f.get('letterboxd')) for f in unique.values())} filmes identificados; RSS {rss_status}")
Path('site/movies.json').write_text(json.dumps({'updated':datetime.datetime.now(datetime.timezone.utc).isoformat(),'movies':list(unique.values()),'unmatched':unmatched,'source':SOURCE,'letterboxd_status':rss_status},ensure_ascii=False),encoding='utf-8')
print(f'{len(unique)} filmes, {len(unmatched)} não identificados')
