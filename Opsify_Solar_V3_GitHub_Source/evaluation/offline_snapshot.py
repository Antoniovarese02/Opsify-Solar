"""Offline audit of the EXACT provided PostgreSQL custom archive.
NOT a replacement for pg_restore. For this frozen archive only, extract zlib COPY blocks
at verified offsets and load raw tables into SQLite to compute independent gold answers.
No reporting views or production queries are claimed tested here.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import struct
import zlib
from gold import get_gold

ROOT=Path(__file__).resolve().parents[1]
# Offset of first compressed byte of each COPY data block, from the exact v1.15 archive.
TABLES=[
 ('curve_type_catalog',73991,'curve_type_id:int curve_name description'),
 ('opsify_assets',74146,'plant_id:int plot_id:int opsify_asset_id:int'),
 ('plant_plots',74200,'plant_id:int plot_id:int plot_name'),
 ('plants',74268,'plant_id:int plant_name latitude:real longitude:real is_active'),
 ('plot_daily_status',74364,'plant_id:int plot_id:int ref_date site_status_id:int reason_id:int notes'),
 ('site_status_catalog',76588,'site_status_id:int status_name description'),
 ('site_status_reason_catalog',76701,'reason_id:int reason_name description'),
 ('task_catalog',77287,'task_catalog_id:int task_name description'),
 ('unit_catalog',78406,'unit_id:int unit_code unit_name description'),
 ('wbs_curve_node_dates',78587,'plant_id:int plot_id:int node_id:int curve_type_id:int start_date end_date pace:real updated_at'),
 ('wbs_curves',81394,'plant_id:int plot_id:int node_id:int curve_type_id:int ref_date progress:real calculation_ref_date'),
 ('wbs_daily_quantities',885006,'plant_id:int plot_id:int node_id:int ref_date value:real'),
 ('wbs_nodes',954805,'node_id:int parent_node_id:int task_catalog_id:int level:int'),
 ('wbs_registry',955285,'plant_id:int plot_id:int node_id:int target:real weight:real is_leaf:int display_order:int unit_id:int')]


def unescape(x):
    if x==r'\N':return None
    # PostgreSQL text COPY backslash escapes. This archive contains ordinary UTF-8 fields.
    return re.sub(r'\\([\\btnrfv])',lambda m:{'\\':'\\','b':'\b','t':'\t','n':'\n','r':'\r','f':'\f','v':'\v'}[m[1]],x)


def extract(data,offset):
    pos=offset-5;parts=[]
    while True:
        sign=data[pos];n=struct.unpack_from('<I',data,pos+1)[0];pos+=5
        if sign!=0 or n>4096:raise ValueError('Unexpected archive chunk')
        if n==0:break
        parts.append(data[pos:pos+n]);pos+=n
    raw=zlib.decompress(b''.join(parts)).decode('utf-8')
    if not raw.endswith('\\.\n\n\n'):raise ValueError('Unexpected COPY terminator')
    return raw[:-5].split('\n')


class OfflineDB:
    def __init__(self,dump=None):
        path=Path(dump or ROOT/'database'/'opsify_solar.dump');data=path.read_bytes()
        checksum_file=path.parent/'SHA256SUMS'
        expected=next(line.split()[0] for line in checksum_file.read_text().splitlines() if line.split()[-1]=='opsify_solar.dump')
        # Additionally require the expected SHA from original archive, not merely a modified checksum file.
        original='7a3f3744d92c4e09e20ce6951afb98d9867fa5525046c6dc5f09e0056a284a36'
        if hashlib.sha256(data).hexdigest()!=expected or expected!=original:raise ValueError('This audit only accepts the original frozen dump')
        self.sha=expected
        self.conn=sqlite3.connect(':memory:');self.conn.row_factory=sqlite3.Row;self.counts={}
        for table,offset,columns in TABLES:
            specs=[x.split(':') for x in columns.split()];names=[x[0] for x in specs]
            self.conn.execute('CREATE TABLE '+table+' ('+','.join(f'{x[0]} {x[1] if len(x)>1 else "text"}' for x in specs)+')')
            rows=[]
            for line in extract(data,offset):
                if not line:continue
                fields=line.split('\t')
                if len(fields)!=len(specs):raise ValueError('COPY field count: '+table)
                vals=[]
                for x,spec in zip(fields,specs):
                    v=unescape(x)
                    if v is not None and len(spec)>1:
                        if spec[1]=='int':v=1 if v=='t' else 0 if v=='f' else int(v)
                        elif spec[1]=='real':v=float(v)
                    vals.append(v)
                rows.append(vals)
            self.conn.executemany('INSERT INTO '+table+' VALUES('+','.join('?' for _ in names)+')',rows);self.counts[table]=len(rows)
        self.conn.executescript('''CREATE INDEX idx_q ON wbs_daily_quantities(plant_id,plot_id,ref_date,node_id);
        CREATE INDEX idx_c ON wbs_curves(plant_id,plot_id,ref_date,node_id,curve_type_id);
        CREATE INDEX idx_s ON plot_daily_status(plant_id,plot_id,ref_date);
        CREATE INDEX idx_r ON wbs_registry(plant_id,plot_id,node_id);
        CREATE INDEX idx_d ON wbs_curve_node_dates(plant_id,plot_id,node_id);
        ''')
        self.conn.commit()
    def query(self,sql,params=()):
        if not sql.lstrip().upper().startswith('SELECT'):raise ValueError('Offline gold queries only')
        sql=sql.replace('public.','').replace('%s::int','?').replace('%s','?')
        return [dict(r) for r in self.conn.execute(sql,params)]
    def close(self):self.conn.close()


def audit(db):
    manifest=json.loads((ROOT/'database'/'manifest.json').read_text())
    expected={k.removeprefix('public.'):v['rows'] for k,v in manifest['restore_verification']['tables_and_materialized_views'].items() if k.startswith('public.')}
    if expected!=db.counts:raise AssertionError((expected,db.counts))
    conventional=db.query("SELECT count(*) n FROM public.plot_daily_status WHERE plant_id=1 AND lower(notes) LIKE '%chiusura convenzionale%'")[0]['n']
    quantities=db.query("""SELECT count(*) n,sum(CASE WHEN q.value=0 THEN 1 ELSE 0 END) zero_count FROM public.wbs_daily_quantities q JOIN public.plot_daily_status s USING(plant_id,plot_id,ref_date) WHERE q.plant_id=1 AND lower(s.notes) LIKE '%chiusura convenzionale%'""")[0]
    tracker=db.query("SELECT plot_id,value FROM public.wbs_daily_quantities WHERE plant_id=1 AND node_id=49 AND ref_date='2026-09-04' ORDER BY plot_id")
    first=db.query("SELECT count(*) n,sum(CASE WHEN value=0 THEN 1 ELSE 0 END) zeros FROM public.wbs_daily_quantities WHERE plant_id=2 AND ref_date='2026-10-12'")[0]
    assert conventional==294 and quantities=={'n':11956,'zero_count':11956}
    assert tracker==[{'plot_id':1,'value':0.0},{'plot_id':2,'value':30.0},{'plot_id':3,'value':0.0}]
    assert first=={'n':74,'zeros':73}
    return {'dump_sha256':db.sha,'method':'Decoded raw COPY blocks from exact PostgreSQL archive; SQLite independent reference queries, not pg_restore','manifest_counts_match':True,'raw_table_counts':db.counts,'ramacca_conventional_status_rows':conventional,'associated_quantities':quantities,'tracker_49_ramacca_2026_09_04':tracker,'sorbolo_first_day':first}


def main():
    p=argparse.ArgumentParser();p.add_argument('--output-dir',default=str(ROOT/'evaluation'));args=p.parse_args();out=Path(args.output_dir);out.mkdir(parents=True,exist_ok=True)
    db=OfflineDB();report=audit(db);cases=json.loads((ROOT/'evaluation'/'benchmark.json').read_text());gold=[]
    for c in cases:gold.append({'id':c['id'],'gold':get_gold(db,c)})
    report['gold_cases']=len(gold);report['numeric_gold_cases']=sum(x['gold'] is not None for x in gold)
    (out/'gold_snapshot.json').write_text(json.dumps({'source_sha256':db.sha,'method':report['method'],'gold':gold},ensure_ascii=False,indent=2)+'\n')
    (out/'offline_audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');print(json.dumps(report,ensure_ascii=False,indent=2));db.close()

if __name__=='__main__':main()
