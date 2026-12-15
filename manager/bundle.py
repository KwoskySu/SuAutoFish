"""Reproducible mapping for the two-host Windows installer. No local player data is read."""
from pathlib import Path
import argparse, hashlib, json, zipfile
D=Path(__file__).resolve().parent
ROOT=D.parent
VERSION='0.1.3'
def h(b):return hashlib.sha256(b).hexdigest().upper()
def write(p,text):p.write_bytes(text.encode('utf8'))
def row(names):return ', '.join(json.dumps(x,ensure_ascii=False) for x in names)
def make(portables,desktops):
    output=D/'res'
    output.mkdir(exist_ok=True,parents=True)
    (ROOT/'plugin').mkdir(exist_ok=True)
    catalogs=json.loads((D/'compatibility.json').read_text('utf8'))
    blob=output/'payload.zip'
    chunks=[]
    with zipfile.ZipFile(blob,'w') as z:
        for key,conf in catalogs.items():
            source=portables[key]
            desktop=desktops[key]
            if h(source.read_bytes())!=conf['archive_sha256']:raise ValueError(f'Incorrect archive for {key}')
            if not 5_000_000<desktop.stat().st_size<120*1024*1024:raise ValueError('Unexpected desktop size')
            root=ROOT/conf['extension_dir']
            client=desktop.read_bytes()
            if b'su_auto_fish_snapshot' not in client or b'--suautofish' not in client:raise ValueError('Wrong desktop client')
            meta={}
            parts=[]
            with zipfile.ZipFile(source) as official:
                def add(name,data):
                    z.writestr(zipfile.ZipInfo(key+'/'+name,(2026,12,15,0,0,0)),data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=6)
                for f in conf['files']:
                    if not f or f.startswith(('/','\\')) or '..' in Path(f).parts or ':' in f:raise ValueError(f)
                    base=official.read(f) if f in conf['stock'] else None
                    if base is not None:
                        if h(base)!=conf['stock'][f]:raise ValueError('Original checksum mismatch '+f)
                        add('original/'+f,base)
                    if f=='MaaPetit.exe':current=client
                    elif f==conf['lake']:current=base
                    else:current=(root/f).read_bytes()
                    add('current/'+f,current)
                    meta[f]=h(current)
                    parts.append([f,h(base) if base is not None else '',meta[f],*conf['legacy'].get(f,[])])
                checks=conf['dependencies']
                for f,v in checks.items():
                    if h(official.read(f))!=v:raise ValueError('Runtime mismatch '+f)
                marker='plugins/SuAutoFish/manifest.json'
                manifest={'id':'SuAutoFish','version':VERSION,'host':'MaaPetit','compatible':conf['version'],
                    'delivery':'managed-file-addon','strategy_source':'https://github.com/KwoskySu/SuAutoFish',
                    'upstream':'https://github.com/architect9331/MaaPetit','files':meta}
                raw=json.dumps(manifest,ensure_ascii=False,indent=2).encode('utf8')
                add('current/'+marker,raw)
                parts.append([marker,'',h(raw),*conf['legacy'].get(marker,[])])
            name=conf['version']
            chunks.append('    new Profile("'+key+'","'+name+'","'+conf['product_version']+'",new Part[]{\n'+
                ''.join('      new Part('+row(p)+'),\n' for p in parts)+'    },new string[][]{\n'+
                ''.join('      new string[]{'+row([k,v])+'},\n' for k,v in checks.items())+'    }),\n')
            print(f'{name}: {len(parts)} components, {len(checks)} dependencies; desktop SHA-256 {meta["MaaPetit.exe"]}')
    with zipfile.ZipFile(blob) as z:
        if z.testzip() is not None:raise IOError('Corrupted installer payload')
    code='''// Generated from two independent pinned hosts and verified original files.
namespace SuAutoFish {
  internal sealed class Profile {
    internal readonly string Prefix,Host,Client;
    internal readonly Part[] Parts;
    internal readonly string[][] Checks;
    internal Profile(string id,string version,string product,Part[] files,string[][] checks){
      Prefix=id+"/"; Host=version;Client=product;Parts=files;Checks=checks;
    }
  }
  internal static class Catalog {
    public const string Version="'''+VERSION+'''", PackageHash="'''+h(blob.read_bytes())+'''";
    public static readonly Profile[] Profiles={
'''+''.join(chunks)+'''    };
  }
}
'''
    write(D/'Catalog.cs',code)
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for suffix in ('6','7'):
        parser.add_argument('--stock'+suffix, type=Path,default=ROOT/f'support/MaaPetit-v0.2.6-beta.{suffix}-win-x86_64.zip')
        directory='upstream7' if suffix=='7' else 'upstream'
        parser.add_argument('--desktop'+suffix,type=Path,default=ROOT/directory/'client/src-tauri/target/release/mxu.exe')
    a=parser.parse_args()
    make({'beta6':a.stock6,'beta7':a.stock7},{'beta6':a.desktop6,'beta7':a.desktop7})
