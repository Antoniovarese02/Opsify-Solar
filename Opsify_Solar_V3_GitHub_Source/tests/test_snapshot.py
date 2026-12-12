"""Offline audit uses real COPY rows, not a mock. No PostgreSQL execution claimed."""
import sys
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[1]
# In Docker evaluation directory is mounted under /app/evaluation; original dump not in backend image.
if not (ROOT/'database'/'opsify_solar.dump').exists():
    pytest.skip('Offline archive only available in full repository',allow_module_level=True)
sys.path.insert(0,str(ROOT/'evaluation'))
from offline_snapshot import OfflineDB,audit
from gold import get_gold
import json
from raw_extraction import day_events

@pytest.fixture(scope='module')
def snapshot():
    db=OfflineDB();yield db;db.close()

def test_original_archive(snapshot):
    result=audit(snapshot)
    assert result['manifest_counts_match']
    assert result['ramacca_conventional_status_rows']==294
    assert result['sorbolo_first_day']=={'n':74,'zeros':73}

def test_known_tracker_gold(snapshot):
    cases=json.loads((ROOT/'evaluation'/'benchmark.json').read_text())
    c=next(c for c in cases if c['id']=='Q053')
    gold=get_gold(snapshot,c)
    assert gold['49']['total']==30 and gold['49']['recorded_days']==1

def test_raw_extraction_event_grouping():
    p={'2026-09-01':'missing','2026-09-02':'missing','2026-09-04':'missing','2026-09-05':'positive'}
    assert day_events(p)=={'missing:2026-09-01:2026-09-02','missing:2026-09-04:2026-09-04'}


def test_sorbolo_coverage_and_real_reference_interval(snapshot):
    from gold import day_gold
    rows=snapshot.query('''SELECT min(ref_date) first_day,max(ref_date) last_day FROM (
        SELECT ref_date FROM wbs_daily_quantities WHERE plant_id=2 AND plot_id=1
        UNION ALL SELECT ref_date FROM plot_daily_status WHERE plant_id=2 AND plot_id=1)''')
    assert rows==[{'first_day':'2026-10-12','last_day':'2026-10-23'}]
    result=day_gold(snapshot,2,1,'2026-10-12','2026-10-23')
    assert result['counts']=={'positive':10,'missing':2}
    assert result['events']==['missing:2026-10-17:2026-10-18']
