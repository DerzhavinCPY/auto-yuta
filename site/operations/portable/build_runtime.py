"""Сборка Linux-образа Auto-YUTA из проверенной локальной среды."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import tarfile

BENCH=Path('/home/frappe/frappe-bench')

def build(project, output):
    project=Path(project).resolve(strict=True)
    output=Path(output).resolve()
    output.parent.mkdir(parents=True,exist_ok=True)
    app=project/'site/rental_welcome'
    records=[json.loads(p.read_text()) for p in (app/'rental_welcome/rental_fleet/data/vehicles').glob('*/*.json')]
    if len(records)!=92:raise ValueError('Ожидались 92 карточки')
    skip={'.git','__pycache__','.pytest_cache','.mypy_cache','.ruff_cache','.venv','.ssh','AGENTS.md'}
    def clean(info):
        parts=Path(info.name).parts
        if any(part in skip for part in parts):return None
        name=Path(info.name)
        folders=('home/frappe/frappe-bench/apps/frappe/ui','home/frappe/frappe-bench/apps/frappe/studio','home/frappe/frappe-bench/apps/frappe/frappe/studio')
        if name.parent.as_posix() in folders and name.suffix=='.md' and name.stem.isupper() and name.stem not in ('README','LICENSE','COPYING','NOTICE','COPYRIGHT','AUTHORS'):
            return None
        if info.name.startswith('usr/lib/wsl/') or info.name=='usr/lib/wsl':return None
        if info.name.endswith(('.pyc','.pyo')):return None
        if info.name.startswith('home/frappe/frappe-bench/apps/rental_welcome/'):
            info.uid=info.gid=1000;info.uname=info.gname='frappe'
        return info
    part=output.with_suffix(output.suffix+'.part')
    with tarfile.open(part,'w:gz',compresslevel=1,format=tarfile.PAX_FORMAT) as tar:
        def add(source,target):
            source=Path(source)
            if not source.exists() and not source.is_symlink():raise FileNotFoundError(source)
            tar.add(source,arcname=target,filter=clean)
        def content(name,data,mode=0o644,uid=0,gid=0):
            data=data.encode() if isinstance(data,str) else data
            info=tarfile.TarInfo(name);info.size=len(data);info.mode=mode;info.uid=uid;info.gid=gid
            tar.addfile(info,io.BytesIO(data))
        def directory(name,uid=0,gid=0,mode=0o755):
            info=tarfile.TarInfo(name);info.type=tarfile.DIRTYPE;info.mode=mode;info.uid=uid;info.gid=gid;tar.addfile(info)
        for path in ('usr','bin','sbin','lib','lib64'):
            print('Компонент',path,flush=True);add('/'+path,path)
        for path in ('os-release','lsb-release','debian_version','login.defs','nsswitch.conf','protocols','services','pam.d','security','ssl/certs','ld.so.cache','ld.so.conf','ld.so.conf.d','localtime','timezone'):
            if Path('/etc',path).exists():add(Path('/etc',path),'etc/'+path)
        content('etc/passwd','root:x:0:0:root:/root:/bin/bash\nfrappe:x:1000:1000::/home/frappe:/bin/bash\nmysql:x:106:108::/var/lib/mysql:/bin/false\nnobody:x:65534:65534::/nonexistent:/usr/sbin/nologin\n')
        content('etc/group','root:x:0:\nfrappe:x:1000:\nmysql:x:108:\nnogroup:x:65534:\n')
        content('etc/shadow','root:!:19000:0:99999:7:::\nfrappe:!:19000:0:99999:7:::\nmysql:!:19000:0:99999:7:::\nnobody:!:19000:0:99999:7:::\n',0o640)
        content('etc/hosts','127.0.0.1 localhost auto-yuta.localhost\n::1 localhost\n')
        content('etc/hostname','auto-yuta\n')
        content('etc/wsl.conf','[boot]\nsystemd=false\n[user]\ndefault=frappe\n[network]\ngenerateHosts=true\ngenerateResolvConf=true\n')
        for path in ('dev','proc','sys','run','run/lock','var','var/log','var/log/auto-yuta','var/lib','var/lib/mysql','root','opt','tmp','mnt','home','home/frappe','home/frappe/frappe-bench','home/frappe/frappe-bench/logs','home/frappe/frappe-bench/sites','home/frappe/frappe-bench/sites/auto-yuta.localhost'):
            if path.endswith('/auto-yuta.localhost'):continue
            directory(path,1000 if path.startswith('home/frappe') else 0,1000 if path.startswith('home/frappe') else 0,0o1777 if path=='tmp' else 0o755)
        add('/opt/node-v24.22.3-linux-x64','opt/node-v24.22.3-linux-x64')
        print('Python и библиотеки',flush=True)
        add('/home/frappe/.local/share/uv/python/cpython-3.14.10-linux-x86_64-gnu','home/frappe/.local/share/uv/python/cpython-3.14.10-linux-x86_64-gnu')
        alias=tarfile.TarInfo('home/frappe/.local/share/uv/python/cpython-3.14-linux-x86_64-gnu')
        alias.type=tarfile.SYMTYPE;alias.linkname='cpython-3.14.10-linux-x86_64-gnu';alias.mode=0o755
        tar.addfile(alias)
        add(BENCH/'env','home/frappe/frappe-bench/env')
        print('Frappe',flush=True)
        add(BENCH/'apps/frappe','home/frappe/frappe-bench/apps/frappe')
        print('Приложение и ресурсы',flush=True)
        add(app/'pyproject.toml','home/frappe/frappe-bench/apps/rental_welcome/pyproject.toml')
        add(app/'THIRD_PARTY_NOTICES.txt','home/frappe/frappe-bench/apps/rental_welcome/THIRD_PARTY_NOTICES.txt')
        add(app/'rental_welcome','home/frappe/frappe-bench/apps/rental_welcome/rental_welcome')
        add(BENCH/'sites/assets','home/frappe/frappe-bench/sites/assets')
        content('home/frappe/frappe-bench/sites/apps.txt','frappe\nrental_welcome\n',uid=1000,gid=1000)
        content('home/frappe/frappe-bench/sites/common_site_config.json',json.dumps({'redis_cache':'redis://127.0.0.1:13000','redis_queue':'redis://127.0.0.1:11000','redis_socketio':'redis://127.0.0.1:11000','socketio_port':9000,'developer_mode':0}),uid=1000,gid=1000)
        content('home/frappe/frappe-bench/sites/currentsite.txt','auto-yuta.localhost\n',uid=1000,gid=1000)
        add(project/'site/operations/portable/runtime.py','opt/auto-yuta/runtime.py')
        for record in records:
            for photo in record['photos']:
                relative=photo['working_source_path']
                file=(project/relative).resolve(strict=True)
                if not file.is_relative_to(project):raise ValueError('Фото выходит за проект')
                add(file,'opt/auto-yuta/sources/'+relative)
    part.replace(output)
    with output.open('rb') as stream:sha=hashlib.file_digest(stream,'sha256').hexdigest()
    manifest={'format':1,'application':'Auto-YUTA','frappe':'16.61.0','python':'3.14.10','node':'24.22.3','vehicles':92,'photos':184,'bytes':output.stat().st_size,'sha256':sha,'download_url':'https://github.com/DerzhavinCPY/auto-yuta/releases/download/windows-wsl-1/rootfs.tar.gz'}
    (output.parent.parent/'runtime.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(manifest,ensure_ascii=False),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--project',required=True);p.add_argument('--output',required=True)
    a=p.parse_args();build(a.project,a.output)
