"""Parse temporal fragments independently of their year, for multi-turn slot filling."""
import calendar
import re
from datetime import date
from .scope import MONTHS, EN_MONTHS, ScopeError, explicit_dates

MONTH_PATTERN = '|'.join(MONTHS + EN_MONTHS)
MONTH = r'(?P<m>' + MONTH_PATTERN + r')'
# Ranges can share month and year, or explicitly name both endpoints.
RANGE = re.compile(r'\b(?:dal\s+|da\s+|from\s+)?(?P<d1>\d{1,2})(?:\s+(?P<m1>'+MONTH_PATTERN+r'))?(?:\s+(?P<y1>\d{4}))?\s*(?:al|a|to|[-–])\s*(?P<d2>\d{1,2})\s+(?P<m2>'+MONTH_PATTERN+r')(?:\s+(?P<y2>\d{4}))?\b', re.I)
DAY = re.compile(r'\b(?:(?P<edge>dal|da|dalla|al|fino al|fino a|sino al|sino a|from|until|to)\s+)?(?P<d>\d{1,2})\s+'+MONTH+r'(?:\s+(?P<y>\d{4}))?\b', re.I)
MONTH_ONLY = re.compile(r'\b'+MONTH+r'(?:\s+(?P<y>\d{4}))?\b', re.I)
YEAR_ONLY = re.compile(r'^\s*(?:(?:ho detto|intendevo|intendo|nel|del|anno|l[’\']anno|si[, ]+|sì[, ]+)\s*)?(\d{4})\s*[.!?]?\s*$', re.I)

# Preserve both day endpoints even when the month/year are supplied in later turns.
BARE_RANGE = re.compile(r'(?:\b(?:dal|da|from)\s+|^\s*)(?P<d1>\d{1,2})\s*(?:al|a|to|[-–])\s*(?P<d2>\d{1,2})\b(?:\s+(?:del|di|dell[’\']anno))?(?:\s+(?P<y>(?:19|20)\d{2})\b)?(?:\s+(?P<m>'+MONTH_PATTERN+r')\b)?(?:\s+(?P<y_after>(?:19|20)\d{2})\b)?', re.I)
REVERSED_MONTH = re.compile(r'\b(?P<y>(?:19|20)\d{2})\s+(?P<m>'+MONTH_PATTERN+r')\b',re.I)
REVERSED_DAY = re.compile(r'\b(?:(?P<edge>dal|da|dalla|al|fino al|fino a)\s+)?(?P<d>\d{1,2})\s+(?:(?:del|di)\s+)?(?P<y>(?:19|20)\d{2})\s+(?P<m>'+MONTH_PATTERN+r')\b',re.I)


def month_number(s):
    s=s.lower()
    return (MONTHS.index(s) if s in MONTHS else EN_MONTHS.index(s))+1


def fragment(text):
    """Return a JSON-serializable fragment, including unresolved year/endpoint."""
    # Accept a month followed by an explicit year with a natural-language connector.
    text=re.sub(r"\b("+MONTH_PATTERN+r")\s*(?:,\s*)?(?:del|dell[’']anno|anno)\s+((?:19|20)\d{2})\b",r"\1 \2",text,flags=re.I)
    # ISO and slash dates retain support for all existing benchmark cases.
    if re.search(r'\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/.]\d{1,2}[/.]\d{4})\b',text):
        dates=explicit_dates(text)
        if len(dates)==1:
            match=re.search(r'\b(dal|da|al|fino al|fino a)\s+(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/.]\d{1,2}[/.]\d{4})\b',text,re.I)
            if match:return {'kind':'start' if match[1].lower() in ('dal','da') else 'end','date':dates[0],'edge':match[1].lower()}
        return {'kind':'dates','dates':dates}
    ranges=list(RANGE.finditer(text))
    if ranges:
        parts=[]
        for r in ranges:
            a,b=r['y1'],r['y2']
            parts.append([{'day':int(r['d1']),'month':month_number(r['m1'] or r['m2']),'year':int(a or b) if a or b else None},{'day':int(r['d2']),'month':month_number(r['m2']),'year':int(b or a) if a or b else None}])
        return {'kind':'range','parts':[p for pair in parts for p in pair]}
    bare=list(BARE_RANGE.finditer(text))
    if bare:
        return {'kind':'range','parts':[{'day':int(r[key]),'month':month_number(r['m']) if r['m'] else None,'year':int(r['y'] or r['y_after']) if r['y'] or r['y_after'] else None} for r in bare for key in ('d1','d2')]}
    reversed_day=REVERSED_DAY.search(text)
    if reversed_day:
        r=reversed_day; edge=r['edge'].lower() if r['edge'] else None
        kind='start' if edge in ('dal','da','dalla') else 'end' if edge else 'day'
        return {'kind':kind,'parts':[{'day':int(r['d']),'month':month_number(r['m']),'year':int(r['y'])}],'edge':edge}
    days=list(DAY.finditer(text))
    if days:
        parts=[{'day':int(m['d']),'month':month_number(m['m']),'year':int(m['y']) if m['y'] else None} for m in days]
        edge=days[0]['edge']
        kind='day' if len(days)==1 else 'range'
        if edge and len(days)==1:kind='start' if edge.lower() in ('dal','da','dalla','from') else 'end'
        return {'kind':kind,'parts':parts,'edge':edge.lower() if edge else None}
    m=REVERSED_MONTH.search(text) or MONTH_ONLY.search(text)
    if m:return {'kind':'month','parts':[{'month':month_number(m['m']),'year':int(m['y']) if m['y'] else None}]}
    m=re.fullmatch(r'\s*(?:(?:e|invece|anche|ma)\s+)*(?P<edge>dal|da|al|fino al|fino a)\s+(?P<d>\d{1,2})(?:\s+invece)?[?.!\s]*',text,re.I)
    if m:return {'kind':'start' if m['edge'].lower() in ('dal','da') else 'end','parts':[{'day':int(m['d']),'month':None,'year':None}],'edge':m['edge'].lower()}
    m=YEAR_ONLY.fullmatch(text)
    if m:return {'kind':'year','year':int(m[1])}
    return None


def missing_month(f):
    return any(p.get('month') is None for p in f.get('parts',[]))

def with_month(f,month):
    return {**f,'parts':[{**p,'month':p.get('month') or month} for p in f.get('parts',[])]}

def missing_year(f):
    return any(p.get('year') is None for p in f.get('parts',[]))


def with_year(f,year):
    return {**f,'parts':[{**p,'year':p.get('year') or year} for p in f.get('parts',[])]}


def dates_for(f):
    if f.get('date'):return [f['date']]
    if f['kind']=='dates':return f['dates']
    if missing_year(f) or missing_month(f) or f['kind']=='year':return []
    try:
        if f['kind']=='month':
            p=f['parts'][0];y,m=p['year'],p['month']
            return [date(y,m,1).isoformat(),date(y,m,calendar.monthrange(y,m)[1]).isoformat()]
        return [date(p['year'],p['month'],p['day']).isoformat() for p in f['parts']]
    except (ValueError,TypeError,OverflowError):raise ScopeError('La data indicata non è valida.')
