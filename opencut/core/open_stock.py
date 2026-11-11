"""Keyless CC0 cutaway search via Wikimedia Commons' public API."""
import html
import json
from pathlib import Path
import re
import urllib.parse
import urllib.request

from opencut.core.editing_toolkit import artifact

API='https://commons.wikimedia.org/w/api.php'
AGENT='OpenCutEditingTools/1.0 (local editing; https://github.com/SysAdminDoc/OpenCut)'


def _json(params):
    url=API+'?'+urllib.parse.urlencode(dict(action='query',format='json',**params))
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':AGENT}),timeout=30) as response:
        raw=response.read(5_000_001)
    if len(raw)>5_000_000: raise RuntimeError('Stock search response exceeded its limit')
    data=json.loads(raw)
    if 'error' in data: raise RuntimeError('Stock search provider rejected the query')
    return data.get('query',{}).get('pages',{}).values()


def _clean(value):
    return html.unescape(re.sub('<[^>]+>','',str(value)))[:500]


def _item(page):
    infos=page.get('imageinfo',[])
    if not infos: return None
    info=infos[0];meta=info.get('extmetadata',{})
    if meta.get('LicenseShortName',{}).get('value')!='CC0': return None
    mime=info.get('mime','')
    if mime not in {'image/jpeg','image/png','image/webp','video/webm','video/ogg','video/mp4'}: return None
    return dict(title=page['title'],url=info['url'],preview_url=info.get('thumburl',info['url']),
                page_url=info['descriptionurl'],license='CC0',license_url=meta.get('LicenseUrl',{}).get('value','https://creativecommons.org/publicdomain/zero/1.0/'),
                author=_clean(meta.get('Artist',{}).get('value','Unknown')),mime=mime,bytes=info.get('size',0),
                width=info.get('width'),height=info.get('height'))


def search_stock(query,kind='image',limit=12):
    if not isinstance(query,str) or not query.strip() or len(query)>180: raise ValueError('Enter a stock search phrase of at most 180 characters')
    if kind not in {'image','video'}: raise ValueError('Choose images or videos')
    if isinstance(limit,bool) or not isinstance(limit,int) or not 1<=limit<=20: raise ValueError('Search limit must be 1–20')
    phrase='incategory:CC-Zero '+query.strip()+(' filetype:video' if kind=='video' else ' filetype:bitmap')
    pages=_json(dict(generator='search',gsrsearch=phrase,gsrnamespace=6,gsrlimit=limit,
                     prop='imageinfo',iiprop='url|size|mime|extmetadata',iiurlwidth=240))
    items=[item for page in pages if (item:=_item(page)) and item['mime'].startswith(kind+'/')]
    return dict(items=items,provider='Wikimedia Commons',license_filter='CC0 only',api_key_required=False,
                query=query,kind=kind,files_downloaded=False)


def _asset_url(url):
    parsed=urllib.parse.urlsplit(url)
    if parsed.scheme!='https' or parsed.hostname!='upload.wikimedia.org' or parsed.username or parsed.password:
        raise ValueError('Stock download must come from Wikimedia upload HTTPS')
    return url


class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,request,fp,code,msg,headers,newurl):
        return super().redirect_request(request,fp,code,msg,headers,_asset_url(newurl))


def download_stock(title,output_dir):
    if not isinstance(title,str) or not title.startswith('File:') or len(title)>300 or any(ord(c)<32 for c in title):
        raise ValueError('Choose a returned Wikimedia file title')
    pages=_json(dict(titles=title,prop='imageinfo',iiprop='url|size|mime|extmetadata',iiurlwidth=240))
    item=next((_item(page) for page in pages),None)
    if not item: raise ValueError('This asset is not a supported CC0 image or video')
    if item['bytes']>50_000_000: raise ValueError('Choose a stock asset under 50 MB')
    extension={'image/jpeg':'jpg','image/png':'png','image/webp':'webp','video/webm':'webm','video/ogg':'ogv','video/mp4':'mp4'}[item['mime']]
    output=Path(artifact(output_dir,'cc0_stock',extension)).resolve()
    temp=output.with_suffix(output.suffix+'.partial')
    try:
        request=urllib.request.Request(_asset_url(item['url']),headers={'User-Agent':AGENT})
        opener=urllib.request.build_opener(_Redirect())
        count=0
        with opener.open(request,timeout=60) as response,temp.open('wb') as target:
            _asset_url(response.geturl())
            if response.headers.get_content_type()!=item['mime']: raise ValueError('Stock MIME type changed')
            while chunk:=response.read(1024*1024):
                count+=len(chunk)
                if count>50_000_000: raise ValueError('Stock download exceeded 50 MB')
                target.write(chunk)
        from opencut.utils.media import probe
        if not probe(str(temp)).has_real_video: raise ValueError('Downloaded stock did not decode as an image or video')
        temp.rename(output)
        sidecar=output.with_suffix(output.suffix+'.license.json')
        sidecar.write_text(json.dumps(item,ensure_ascii=False,indent=2),encoding='utf-8')
        return dict(output_path=str(output),license_path=str(sidecar),asset=item,requires_host_review=True)
    finally: temp.unlink(missing_ok=True)
