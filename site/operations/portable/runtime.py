"""Подготовка и запуск изолированного окружения Auto-YUTA."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import secrets
import signal
import socket
import subprocess
import sys
import time
import urllib.request

ROOT=Path('/opt/auto-yuta')
BENCH=Path('/home/frappe/frappe-bench')
PY=BENCH/'env/bin/python'
SITE='auto-yuta.localhost'
LOG=Path('/var/log/auto-yuta')
PATH='/opt/node-v24.22.3-linux-x64/bin:/usr/local/bin:/usr/bin:/bin:/home/frappe/.local/bin'
ENV={**os.environ,'PATH':PATH,'HOME':'/home/frappe','USER':'frappe','LANG':'C.UTF-8'}

def wait(test, seconds=120):
    until=time.monotonic()+seconds
    while time.monotonic()<until:
        try:
            if test():return
        except Exception:pass
        time.sleep(1)
    raise RuntimeError('Истекло время ожидания готовности компонента')

def port_open(port):
    try:
        with socket.create_connection(('127.0.0.1',port),timeout=1):return True
    except OSError:return False

def run_as_frappe(arguments,**kw):
    subprocess.run(['/usr/sbin/runuser','-u','frappe','--',str(PY),*arguments],cwd=BENCH,env=ENV,check=True,**kw)

def configure_site(frappe):
    from frappe.desk.page.setup_wizard.setup_wizard import enable_setup_wizard_complete, fill_required_system_settings
    fill_required_system_settings(language='ru')
    frappe.db.set_single_value('System Settings', {'language':'ru','time_zone':'Europe/Samara','currency_precision':'0','enable_telemetry':0,'setup_complete':1})
    enable_setup_wizard_complete('frappe')
    frappe.db.set_value('User','Administrator','language','ru',update_modified=False)
    frappe.defaults.set_global_default('currency','RUB')
    frappe.clear_cache()


def prepare():
    import frappe
    from frappe.installer import _new_site
    import pymysql
    os.chdir(BENCH/'sites')
    config=ROOT/'credentials.json'
    credentials=json.loads(config.read_text())
    site_dir=Path(SITE)
    marker=BENCH/'sites'/SITE/'private/portable-initialized'
    if marker.exists():return
    if not site_dir.exists():
        frappe.init(SITE,new_site=True)
        _new_site('auto_yuta',SITE,db_root_username='root',db_root_password=credentials['database'],
                  admin_password=credentials['admin'],db_type='mariadb',db_host='localhost',db_socket='/run/mysqld/mysqld.sock',
                  install_apps=['rental_welcome'],verbose=False)
    frappe.init(SITE,sites_path=str(BENCH/'sites'))
    frappe.connect()
    try:
        frappe.set_user('Administrator')
        configure_site(frappe)
        cfg=site_dir/'site_config.json'
        values=json.loads(cfg.read_text())
        values.update(auto_yuta_portable=1,mute_emails=1,pause_scheduler=1,disable_scheduler=1,developer_mode=0,
                      host_name='http://auto-yuta.localhost',encryption_key=values.get('encryption_key'))
        values.pop('encryption_key',None) if not values['encryption_key'] else None
        cfg.write_text(json.dumps(values,indent=2))
        frappe.conf.update(values)
        from rental_welcome.rental_fleet.services.importer import import_fleet
        if not frappe.db.count('Rental Vehicle'):
            result=import_fleet(dry_run=False,publish=True,source_root=str(ROOT/'sources'))
            print('Импорт автопарка завершён',flush=True)
        snapshot=ROOT/'private-records.json'
        if snapshot.exists():
            data=json.loads(snapshot.read_text())
            for dt in ('Rental Client','Rental Inquiry','Rental Deal','Rental Booking Request'):
                for record in data['records'][dt]:
                    if frappe.db.exists(dt,record['name']):continue
                    clean=dict(record,doctype=dt,owner='Administrator',modified_by='Administrator')
                    for key in ('token_hash','confirmation_email_queue','confirmation_pdf','confirmation_file','receipt_file'):
                        if key in clean:clean[key]=None
                    frappe.get_doc(clean).db_insert()
            rows=frappe.db.sql('SELECT COUNT(*), COALESCE(SUM(planned_amount),0) FROM `tabRental Deal`')[0]
            if int(rows[0])!=data['counts']['Rental Deal'] or int(rows[1])!=data['deal_total']:
                raise RuntimeError('Перенесённый реестр не совпал с исходными итогами')
        frappe.db.commit()
        marker.write_text('1\n')
    finally:frappe.destroy()

def web(port):
    import frappe.app
    from werkzeug.serving import run_simple
    os.chdir(BENCH/'sites')
    frappe.app._site=SITE
    frappe.app._sites_path='.'
    run_simple('0.0.0.0',port,frappe.app.application_with_statics(),threaded=True,use_debugger=False,use_reloader=False)

def start():
    ROOT.mkdir(exist_ok=True)
    alias=Path('/home/frappe/.local/share/uv/python/cpython-3.14-linux-x86_64-gnu')
    if not alias.exists() and not alias.is_symlink():
        alias.symlink_to('cpython-3.14.10-linux-x86_64-gnu')
    LOG.mkdir(parents=True,exist_ok=True)
    lock=(ROOT/'process.lock').open('w')
    fcntl.flock(lock,fcntl.LOCK_EX)
    state_file=ROOT/'processes.json'
    if state_file.exists():
        state=json.loads(state_file.read_text())
        try:
            for saved in state['processes']:
                proc=Path(f"/proc/{saved['pid']}/stat").read_text().split()
                if proc[21]!=saved['start'] or proc[2]=='Z':raise RuntimeError('Сервис остановлен')
            with urllib.request.urlopen(state['url']+'/api/method/ping',timeout=3) as response:
                if json.load(response).get('message')=='pong':
                    print('Auto-YUTA уже работает',flush=True);return
        except Exception:pass
        stop()
    for directory in ('/run/mysqld','/var/lib/mysql','/home/frappe/frappe-bench/logs'):
        Path(directory).mkdir(parents=True,exist_ok=True)
    subprocess.run(['chown','mysql:mysql','/run/mysqld','/var/lib/mysql'],check=True)
    subprocess.run(['chown','-R','frappe:frappe',str(BENCH/'sites'),str(BENCH/'logs')],check=True)
    if not (ROOT/'credentials.json').exists():
        (ROOT/'credentials.json').write_text(json.dumps({'admin':secrets.token_urlsafe(18),'database':secrets.token_urlsafe(26)}))
        os.chmod(ROOT/'credentials.json',0o640)
        subprocess.run(['chown','root:frappe',str(ROOT/'credentials.json')],check=True)
    credentials=json.loads((ROOT/'credentials.json').read_text())
    new_database=not Path('/var/lib/mysql/mysql').exists()
    if new_database:
        subprocess.run(['/usr/bin/mariadb-install-db','--user=mysql','--datadir=/var/lib/mysql','--auth-root-authentication-method=normal','--skip-test-db'],check=True,stdout=(LOG/'database-init.log').open('a'),stderr=subprocess.STDOUT)
    processes=[]
    def launch(args,name,as_frappe=False,cwd=BENCH):
        log=(LOG/(name+'.log')).open('a')
        command=['/usr/sbin/runuser','-u','frappe','--',*map(str,args)] if as_frappe else list(map(str,args))
        p=subprocess.Popen(command,cwd=cwd,env=ENV,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        processes.append({'pid':p.pid,'start':Path(f'/proc/{p.pid}/stat').read_text().split()[21]})
        return p
    try:
        launch(['/usr/sbin/mariadbd','--no-defaults','--user=mysql','--datadir=/var/lib/mysql','--socket=/run/mysqld/mysqld.sock','--skip-networking','--character-set-server=utf8mb4','--collation-server=utf8mb4_unicode_ci'],'database')
        wait(lambda:Path('/run/mysqld/mysqld.sock').exists())
        # Подготовка пароля выполняется из Python окружения, где доступен драйвер MariaDB.
        run_as_frappe([str(ROOT/'runtime.py'),'secure-database'])
        redis_ports={}
        for label in ('cache','queue'):
            with socket.socket() as test:
                test.bind(('127.0.0.1',0));port=test.getsockname()[1]
            redis_ports[label]=port
            launch(['/usr/bin/redis-server','--bind','127.0.0.1','--port',str(port),'--save','','--appendonly','no'],'redis-'+label)
            wait(lambda:port_open(port))
        with socket.socket() as test:
            test.bind(('0.0.0.0',0));socketio=test.getsockname()[1]
        common=BENCH/'sites/common_site_config.json'
        values=json.loads(common.read_text());values['socketio_port']=socketio
        values.update(redis_cache=f"redis://127.0.0.1:{redis_ports['cache']}",redis_queue=f"redis://127.0.0.1:{redis_ports['queue']}",redis_socketio=f"redis://127.0.0.1:{redis_ports['queue']}")
        common.write_text(json.dumps(values))
        print('Первое создание сайта может занять несколько минут.',flush=True)
        run_as_frappe([str(ROOT/'runtime.py'),'prepare'])
        with socket.socket() as test:
            test.bind(('0.0.0.0',0));port=test.getsockname()[1]
        # Порт выбирается внутри WSL и не меняет системные настройки Windows.
        url=f'http://127.0.0.1:{port}'
        cfg=BENCH/'sites'/SITE/'site_config.json'
        values=json.loads(cfg.read_text());values['host_name']=url
        cfg.write_text(json.dumps(values))
        launch([PY,ROOT/'runtime.py','web','--port',str(port)],'web',True)
        launch([PY,'-m','frappe.utils.bench_helper','frappe','--site',SITE,'worker','--queue','short,default,long'],'worker',True,cwd=BENCH/'sites')
        launch(['/usr/local/bin/node',BENCH/'apps/frappe/socketio.js'],'websocket',True)
        wait(lambda:port_open(port) and port_open(socketio))
        access={'url':url,'password':credentials['admin']}
        (ROOT/'access.json').write_text(json.dumps(access))
        os.chmod(ROOT/'access.json',0o600)
        state_file.write_text(json.dumps({'url':url,'processes':processes}))
        print('Сервисы Auto-YUTA запущены',flush=True)
    except BaseException:
        for p in reversed(processes):
            try:os.killpg(p['pid'],signal.SIGTERM)
            except ProcessLookupError:pass
        raise

def stop():
    path=ROOT/'processes.json'
    if not path.exists():return
    state=json.loads(path.read_text())
    for p in reversed(state['processes']):
        try:
            stat=Path(f"/proc/{p['pid']}/stat").read_text().split()[21]
            if stat==p['start']:os.killpg(p['pid'],signal.SIGTERM)
        except (FileNotFoundError,ProcessLookupError):pass
    until=time.monotonic()+30
    while time.monotonic()<until:
        live=[]
        for p in state['processes']:
            try:
                stat=Path(f"/proc/{p['pid']}/stat").read_text().split()
                if stat[21]==p['start'] and stat[2]!='Z':live.append(p['pid'])
            except FileNotFoundError:pass
        if not live:break
        time.sleep(0.2)
    if live:raise RuntimeError('Не все процессы завершились. Повторите остановку позже.')
    path.unlink()

def secure_database():
    import pymysql
    credentials=json.loads((ROOT/'credentials.json').read_text())
    wait(lambda:Path('/run/mysqld/mysqld.sock').exists())
    try:
        connection=pymysql.connect(unix_socket='/run/mysqld/mysqld.sock',user='root',password=credentials['database'])
    except pymysql.err.OperationalError as error:
        if error.args[0]!=1045:raise
        connection=pymysql.connect(unix_socket='/run/mysqld/mysqld.sock',user='root',password='')
    with connection as c:
        with c.cursor() as q:
            q.execute("ALTER USER 'root'@'localhost' IDENTIFIED BY %s",(credentials['database'],))
            q.execute("DELETE FROM mysql.user WHERE User='' OR (User='root' AND Host NOT IN ('localhost','127.0.0.1','::1'))")
            q.execute('FLUSH PRIVILEGES')
        c.commit()

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['start','stop','prepare','web','secure-database'])
    parser.add_argument('--port',type=int)
    args=parser.parse_args()
    if args.action=='web':web(args.port)
    else:globals()[args.action.replace('-','_')]()
