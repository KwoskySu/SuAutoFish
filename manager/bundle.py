"""Build runtime data only. Keep source, development assets and logs outside all installer resources."""
from pathlib import Path
import json,hashlib,zipfile,subprocess,tempfile,argparse,copy,sys

D=Path(__file__).resolve().parent
ROOT=D.parent
VERSION='0.1.7'
AGENT='python/Lib/site-packages/maapetit/agent/'
LAKE=AGENT+'action/inland_lake_fishing.py'
MAIN=AGENT+'main.py'
EXE='MaaPetit.exe'
STRATEGIES={'v017_praxidike':'0.1.7','v017_oizys':'0.1.7','v016_morpheus':'0.1.6','v016_hypnos':'0.1.6','v016_erebos':'0.1.6','v015_demeter':'0.1.5','v015_cronus':'0.1.5','v015':'0.1.5','v014':'0.1.4','v013':'0.1.3','v012':'0.1.2'}
FLAVORS=tuple(STRATEGIES)
def h(buf):return hashlib.sha256(buf).hexdigest().upper()
def read(p):return json.loads(p.read_text('utf-8-sig'))
def literals(parts):return ', '.join(json.dumps(x,ensure_ascii=False) for x in parts)
def data(obj):return (json.dumps(obj,ensure_ascii=False,indent=2)+'\n').encode()
def put(z,name,b):
    if not name.endswith(('.pyc','.json','.exe')) or '..' in Path(name).parts or ':' in name or name.startswith('/'):
        raise ValueError('Refusing unexpected installer member: '+name)
    if name.endswith(('.json','.pyc')) and b'webgpu' in b.lower():
        raise ValueError('Retired inference provider in payload: '+name)
    z.writestr(zipfile.ZipInfo(name,(2026,12,16,0,0,0)),b,compress_type=zipfile.ZIP_DEFLATED,compresslevel=6)

def compile_agent(interpreter,root,out):
    inp=root/AGENT
    subprocess.run([str(interpreter),'-I','-B','-X','utf8',str(D/'compile_modules.py'),str(inp),str(out)],check=True)
    names={f.relative_to(out).as_posix() for f in out.rglob('*.pyc')}
    expected={'suaf_launch.pyc','pond_plugin_stats.pyc',
              'pond_praxidike_vision.pyc','pond_praxidike_boost.pyc','action/pond_flick_praxidike.pyc',
              'pond_oizys_vision.pyc','pond_oizys_boost.pyc','action/pond_flick_oizys.pyc',
              'pond_morpheus_vision.pyc','pond_morpheus_boost.pyc','action/pond_flick_morpheus.pyc',
              'pond_hypnos_vision.pyc','pond_hypnos_boost.pyc','action/pond_flick_hypnos.pyc',
              'pond_erebos_vision.pyc','pond_erebos_boost.pyc','action/pond_flick_erebos.pyc',
              'pond_demeter_vision.pyc','pond_demeter_boost.pyc','action/pond_flick_demeter.pyc',
              'pond_plus_vision.pyc','pond_plus_boost.pyc','action/pond_flick_plus.pyc'}
    for v in ('v015','v014','v013','v012'):
        expected.update(['pond_'+v+'_boost.pyc','pond_'+v+'_vision.pyc','action/pond_flick_'+v+'.pyc'])
    if names!=expected:raise ValueError('Unexpected module set '+str(names^expected))
    return {AGENT+n:(out/n).read_bytes() for n in sorted(names)}

def make(portables,desktops,python,pure):
    confs=read(D/'compatibility.json')
    target=(ROOT/'strategy-only') if pure else D
    res=target/'res'
    res.mkdir(exist_ok=True,parents=True)
    (ROOT/'plugin').mkdir(exist_ok=True)
    out=res/'payload.zip'
    blocks=[];repairs={}
    with tempfile.TemporaryDirectory(dir=res) as td,zipfile.ZipFile(out,'w') as stream:
        for key in ('beta8',):
            conf=confs[key]
            origin=portables[key]
            if h(origin.read_bytes())!=conf['archive_sha256']:raise ValueError('Unexpected portable ZIP for '+key)
            folder=ROOT/conf['extension_dir']
            mods=compile_agent(python,folder,Path(td)/key)
            with zipfile.ZipFile(origin) as ref:
                for group in ['stock','dependencies','runtime']:
                    for name,h0 in conf[group].items():
                        if h(ref.read(name))!=h0:raise ValueError('Unverified stock component: '+name)
                host=conf['version']
                original={name:ref.read(name) for name in ['interface.json','tasks/Fishing.json']}
                task=json.loads(original['tasks/Fishing.json'])
                settings=json.loads(original['interface.json'])
                if settings['name']!='MaaPetit' or settings['version']!=host or settings['agent']['child_args']!=['-u','-m','maapetit.agent']:
                    raise ValueError('Unsupported original host')
                settings['agent']['child_args'][-1]='maapetit.agent.suaf_launch'
                common={**mods,'interface.json':data(settings)}
                checks={**conf['dependencies'],**conf['runtime']}
                if pure:
                    checks[EXE]=conf['stock'][EXE]
                else:
                    desktop=desktops[key].read_bytes()
                    if len(desktop)>110*1024*1024 or any(token not in desktop for token in (b'--suautofish',b'__SUAF_PAUSE_UPDATES__',b'su_auto_fish_snapshot')):
                        raise ValueError('Invalid desktop client')
                    for name in ('tasks/Presets.json','resource/i18n/zh_cn.json','resource/i18n/en_us.json'):
                        original[name]=ref.read(name)
                        common[name]=(folder/name).read_bytes()
                    original[EXE]=ref.read(EXE)
                    common[EXE]=desktop
            # Never ship stock .py files. Old registered import lines are undone
            # against verified local files using a hash-bound list of byte ranges.
            retired={**{n:'' for n in conf['files'] if n.endswith('.py')},MAIN:conf['stock'][MAIN],LAKE:conf['stock'][LAKE]}
            for v in ('praxidike','oizys','morpheus','hypnos','erebos','demeter','plus','v015','v014','v013','v012'):
                retired.update({AGENT+'pond_'+v+'_vision.py':'',AGENT+'pond_'+v+'_boost.py':'',AGENT+'action/pond_flick_'+v+'.py':''})
            retired[AGENT+'suaf_launch.py']=''
            retired[AGENT+'pond_plugin_stats.py']=''
            old=conf['commands']['strategy' if pure else 'full']
            # Old files appear only in the hash-bound retirement list, never in the ZIP.
            if not pure:
                for path in old:
                    if path.startswith('plugins/SuAutoFish/WebGPU/') or path in (AGENT+'pond_webgpu.pyc',AGENT+'pond_reticle.pyc'):
                        retired[path]=''
                if sum(n.startswith('plugins/SuAutoFish/WebGPU/') for n in retired)!=11:
                    raise ValueError('Incomplete cleanup list')
            for f,sections in conf['fixups'].items():repairs[f]=sections
            marker='plugins/'+('SuAutoFishStrategy' if pure else 'SuAutoFish')+'/manifest.json'
            variants={}
            for flavor in (FLAVORS if pure else ['full']):
                items=common.copy()
                if pure:
                    spec=copy.deepcopy(task)
                    selector=spec['option']['InlandLakeFishing_CastStrategy']
                    case=next(c for c in selector['cases'] if c['name']=='flick_cast')
                    entry=case['pipeline_override']['MaaPetit_InlandLakeFishing']
                    action_map={'v017_praxidike':'praxidike','v017_oizys':'oizys','v016_morpheus':'morpheus','v016_hypnos':'hypnos','v016_erebos':'erebos','v015_demeter':'demeter','v015_cronus':'plus'}
                    entry['custom_action']='maapetit.pond_flick_'+action_map.get(flavor,flavor)
                    entry['custom_action_param'].update(cast_strategy='independent_reticle' if flavor in ('v017_praxidike','v017_oizys') else ('center_recheck' if flavor=='v016_morpheus' else 'flick_cast'),pond_boost=True,pond_gpu_optimized=flavor!='v012')
                    items['tasks/Fishing.json']=data(spec)
                else:
                    items['tasks/Fishing.json']=(folder/'tasks/Fishing.json').read_bytes()
                current={n:h(buf) for n,buf in items.items()}
                ed_map={'v017_praxidike':'Praxidike','v017_oizys':'Oizys','v016_morpheus':'Morpheus','v016_hypnos':'Hypnos','v016_erebos':'Erebos','v015_demeter':'Demeter','v015_cronus':'Cronus','v015':'Aphrodite'}
                contents={'id':'SuAutoFish','version':VERSION,'codename':'Praxidike' if not pure else ed_map.get(flavor,'Praxidike'),'channel':'release','host':'MaaPetit','compatible':host,
                          'delivery':'strategy' if pure else 'managed-file-addon',
                          'strategy':STRATEGIES[flavor] if pure else 'selectable', 'strategy_id':flavor, 'edition':(ed_map.get(flavor) if pure else 'selectable'),
                          'strategy_source':'https://github.com/KwoskySu/SuAutoFish','files':current}
                if not pure:
                    contents['editions']={'aphrodite':'1.2.5','cronus':'1.2.6','demeter':'1.2.8','erebos':'1.3.0','hypnos':'1.3.1','morpheus':'1.3.2','oizys':'1.4.0','praxidike':'1.4.1'}
                    contents['providers']=['DirectML','CPU']
                items[marker]=data(contents)
                variants[flavor]=items
            for n,b in original.items():put(stream,key+'/original/'+n,b)
            # Share invariant files between the three console choices.
            for n,b in common.items():put(stream,key+'/current/'+n,b)
            for flavor,items in variants.items():
                parts=[]
                for n,final in retired.items():
                    parts.append([n,final,final,*old.get(n,[])])
                for n,b in items.items():
                    legacy=set(old.get(n,[]))|{h(other[n]) for other in variants.values() if other is not items}
                    before=h(original[n]) if n in original else ''
                    if n not in common:put(stream,key+'/'+flavor+'/'+n,b)
                    parts.append([n,before,h(b),*sorted(legacy-{before,h(b)})])
                rows=''.join('      new Part('+literals(r)+'),\n' for r in parts)
                deps=''.join('      new string[]{'+literals([n,val])+'},\n' for n,val in checks.items())
                blocks.append('    new Profile('+literals([key,host,conf['product_version'],flavor,conf['archive_sha256']])+',new Part[]{\n'+rows+'    },new string[][]{\n'+deps+'    }),\n')
            print(host,len(mods),'bytecode modules,',len(variants),'option sets')
    with zipfile.ZipFile(out) as z:
        if z.testzip() or len(set(z.namelist()))!=len(z.namelist()):raise ValueError('Payload verification failed')
    code='''// Generated package manifest, checksums and migration offsets.
namespace SuAutoFish {
  internal sealed class Profile {
    internal readonly string Prefix,Host,Client,Flavor,Archive;
    internal readonly Part[] Parts;
    internal readonly string[][] Checks;
    internal Profile(string id,string host,string product,string flavor,string archive,Part[] files,string[][] checks){
      Prefix=id+"/";Host=host;Client=product;Flavor=flavor;Archive=archive;Parts=files;Checks=checks;
    }
  }
  internal static class Catalog {
    public static readonly bool Pure='''+('true' if pure else 'false')+''';
    public static string Selected=Pure?"v017_praxidike":"full";
    public const string Version="'''+VERSION+'''", PackageHash="'''+h(out.read_bytes())+'''";
    public static readonly System.Collections.Generic.Dictionary<string,int[]> Legacy=new System.Collections.Generic.Dictionary<string,int[]>{
'''+''.join('      {"'+k+'",new int[]{'+','.join(map(str,value))+'}},\n' for k,value in repairs.items())+'''    };
    public static readonly Profile[] Profiles={
'''+''.join(blocks)+'''    };
  }
}
'''
    (target/'Catalog.cs').write_bytes(code.encode())
    print('Output',out.name,out.stat().st_size,h(out.read_bytes()))
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for n in ('6','7','8'):
        parser.add_argument('--stock'+n,type=Path,default=ROOT/f'support/MaaPetit-v0.2.6-beta.{n}-win-x86_64.zip')
        source='upstream' if n=='6' else 'upstream'+n
        parser.add_argument('--desktop'+n,type=Path,default=ROOT/source/'client/src-tauri/target/release/mxu.exe')
    parser.add_argument('--python312',type=Path,required=True)
    parser.add_argument('--pure',action='store_true')
    a=parser.parse_args()
    make({'beta8':a.stock8},{'beta8':a.desktop8},a.python312,a.pure)
