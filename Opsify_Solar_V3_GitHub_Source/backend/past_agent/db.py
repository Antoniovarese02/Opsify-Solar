"""Read-only data adapter. Only developer-authored parameterized statements."""
import os
from datetime import date, datetime
from decimal import Decimal


def json_value(x):
    if isinstance(x, (date, datetime)):
        return x.isoformat()
    if isinstance(x, Decimal):
        return float(x)
    if isinstance(x, dict):
        return {k: json_value(v) for k,v in x.items()}
    if isinstance(x, (list, tuple)):
        return [json_value(v) for v in x]
    return x


class Database:
    def query(self, sql, params=()):
        import psycopg
        from psycopg.rows import dict_row
        with psycopg.connect(host=os.getenv('DB_HOST','localhost'),
                             port=int(os.getenv('DB_PORT','5432')),
                             dbname='opsify_solar', user='opsify_reader',
                             password=os.getenv('READER_PASSWORD','local-reader-change-me'),
                             connect_timeout=5, row_factory=dict_row) as conn:
            with conn.cursor() as cur:
                cur.execute('SET TRANSACTION READ ONLY')
                cur.execute("SET LOCAL statement_timeout = '30s'")
                cur.execute(sql, params)
                return json_value(cur.fetchall())
