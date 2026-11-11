"""Fetch only the CPU host executable and one Vulkan model via ZIP ranges.

The executable supports explicit CPU mode (-g -1) and Vulkan GPU mode.
Only one model is downloaded, rather than the 431 MB full collection.
"""
import hashlib
import io
import json
from pathlib import Path
import urllib.request
import zipfile

URL='https://github.com/nihui/rife-ncnn-vulkan/releases/download/20221029/rife-ncnn-vulkan-20221029-windows.zip'
SIZE=431540241
PREFIX='rife-ncnn-vulkan-20221029-windows/'
FILES=['LICENSE','rife-ncnn-vulkan.exe','vcomp140.dll','rife-v4.6/flownet.bin','rife-v4.6/flownet.param']
EXPECTED={'LICENSE': 'de18cbedb0c3b0d1eeb9ccac3988cdf69c21fa89039cd97dd8846cb68f661f81', 'rife-ncnn-vulkan.exe': '4b970319db2814c82b15fceed8193151560a676a9eb63f20d4877be77b98f44f', 'vcomp140.dll': '54fe6b087528b33c2969143d811eb62f1bd49071d37de9db0745fc079764d698', 'rife-v4.6/flownet.bin': 'f334ed2260149ce0188a6dcf049844e8b0cdd912e01cbcfb63553157d2508958', 'rife-v4.6/flownet.param': '28df14d57a225725ee5386f52eba422488450d37c9f40800ed4f62e8ba846692'}
DEST=Path(__file__).resolve().parents[1].parent/'rife-small'


class RemoteZip(io.RawIOBase):
    def __init__(self):self.pos=0;self.downloaded=0
    def seekable(self):return True
    def tell(self):return self.pos
    def seek(self,n,whence=0):
        self.pos=n if whence==0 else self.pos+n if whence==1 else SIZE+n
        if not 0<=self.pos<=SIZE:raise ValueError('ZIP seek out of bounds')
        return self.pos
    def read(self,n=-1):
        n=SIZE-self.pos if n<0 else min(n,SIZE-self.pos)
        if n<=0:return b''
        if n>12_000_000:raise ValueError('Selective request exceeds size bound')
        req=urllib.request.Request(URL,headers={'Range':f'bytes={self.pos}-{self.pos+n-1}'})
        with urllib.request.urlopen(req,timeout=60) as response:
            expected=f'bytes {self.pos}-{self.pos+n-1}/{SIZE}'
            if response.status!=206 or response.headers.get('Content-Range')!=expected:
                raise RuntimeError('Server did not honor byte range; refusing full archive')
            raw=response.read(n+1)
        if len(raw)!=n:raise RuntimeError('Incomplete ZIP range')
        self.pos+=n;self.downloaded+=n
        if self.downloaded>20_000_000:raise RuntimeError('Selective download exceeded budget')
        return raw


def main():
    DEST.mkdir(exist_ok=True);remote=RemoteZip();records=[]
    with zipfile.ZipFile(remote) as archive:
        for name in FILES:
            entry=archive.getinfo(PREFIX+name)
            if entry.file_size>12_000_000:raise ValueError('Unexpected member size')
            raw=archive.read(entry) # zipfile validates the published ZIP CRC.
            if hashlib.sha256(raw).hexdigest()!=EXPECTED[name]:raise RuntimeError("Pinned member digest changed")
            target=DEST/name;target.parent.mkdir(parents=True,exist_ok=True)
            temp=target.with_suffix(target.suffix+'.partial');temp.write_bytes(raw);temp.replace(target)
            records.append(dict(name=name,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),zip_crc32=entry.CRC))
            print('Fetched',name,len(raw),flush=True)
    (DEST/'manifest.json').write_text(json.dumps(dict(release='20221029',source=URL,files=records,
        archive_bytes=SIZE,downloaded_bytes=remote.downloaded,
        verification='HTTPS upstream release and ZIP member CRC; local SHA256 receipts, not independent published SHA256',
        inference_requires='CPU mode or supported Vulkan GPU; runtime acceptance recorded separately'),indent=2),encoding='utf-8')
    print('Downloaded bytes:',remote.downloaded,flush=True)


if __name__=='__main__':main()
