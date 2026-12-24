"""Частная копия предметных записей для автономного экземпляра."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import frappe

DT=('Rental Client','Rental Inquiry','Rental Deal','Rental Booking Request')

def export(output):
    sites=Path('/home/frappe/frappe-bench/sites')
    os.chdir(sites)
    frappe.init('rental.localhost',sites_path=str(sites))
    frappe.connect()
    try:
        frappe.db.rollback()
        frappe.db.sql('START TRANSACTION READ ONLY')
        def read():
            return {dt:frappe.get_all(dt,fields=['*'],order_by='name',limit_page_length=0) for dt in DT}
        before=read()
        fingerprint=lambda data:hashlib.sha256(json.dumps(data,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
        digest=fingerprint(before)
        records={}
        for dt,rows in before.items():
            records[dt]=[]
            for row in rows:
                value=dict(row)
                for key in ('token_hash','confirmation_email_queue'):
                    if key in value:value[key]=None
                records[dt].append(value)
        total=sum(int(row['planned_amount']) for row in before['Rental Deal'])
        data={'format':1,'records':records,'counts':{dt:len(rows) for dt,rows in before.items()},'deal_total':total}
        if fingerprint(read())!=digest:raise ValueError('Источник изменился во время чтения')
        target=Path(output)
        target.write_text(json.dumps(data,ensure_ascii=False,sort_keys=True,default=str)+'\n')
        print(json.dumps({'counts':data['counts'],'deal_total':total,'source_unchanged':True}))
    finally:
        frappe.db.rollback();frappe.destroy()

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);a=p.parse_args();export(a.output)
