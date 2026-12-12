"""Local administrator utility (no HTTP write endpoint, no model access).
Run with Python 3 on the Docker host. Only execute trusted, reviewed SQL.
"""
import argparse
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]

def read(name):return (ROOT/'scripts'/name).read_text(encoding='utf-8')

def execute(sql,transaction=True):
    command=['docker','compose','exec','-T','db','psql','-X','-U','postgres','-d','opsify_solar','-v','ON_ERROR_STOP=1','-P','pager=off']
    if transaction:command+=['--single-transaction']
    command+=['-f','-']
    subprocess.run(command,input=sql.encode('utf-8'),cwd=ROOT,check=True)

def main():
    parser=argparse.ArgumentParser(description='Import e manutenzione amministrativa Opsify')
    commands=parser.add_subparsers(dest='action',required=True)
    imp=commands.add_parser('import',help='Importa SQL fidato, valida e aggiorna le curve in una transazione')
    imp.add_argument('file',type=Path)
    imp.add_argument('--confirm',action='store_true',help='Conferma la scrittura permanente')
    commands.add_parser('refresh',help='Valida dati già importati e aggiorna le curve')
    commands.add_parser('test',help='Test SQL con dati sintetici, sempre annullato')
    args=parser.parse_args()
    if args.action=='import':
        if not args.confirm:parser.error('Per importare dati in modo permanente aggiungi --confirm. Esegui prima un backup.')
        execute(args.file.read_text(encoding='utf-8')+'\n'+read('validate_refresh.sql'))
    elif args.action=='refresh':execute(read('validate_refresh.sql'))
    else:
        # Explicit rollback and ON_ERROR_STOP ensure no synthetic rows survive, even on failure.
        execute('BEGIN;\n'+read('demo_multisite.sql')+'\n'+read('validate_refresh.sql')+'\n'+read('assert_multisite.sql')+'\nROLLBACK;\n',transaction=False)
        print('Test SQL completato; transazione annullata.')

if __name__=='__main__':main()
