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
Path('site/movies.json').write_text(json.dumps({'updated':datetime.datetime.now(datetime.timezone.utc).isoformat(),'movies':list(unique.values()),'unmatched':unmatched,'source':SOURCE},ensure_ascii=False),encoding='utf-8')
print(f'{len(unique)} filmes, {len(unmatched)} não identificados')
