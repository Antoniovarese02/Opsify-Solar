"""Resolve catalog names, never invent identifiers. Full names beat short aliases."""
import re
import unicodedata


def normalize(text):
    return ' '.join(re.findall(r'[^\W_]+', ''.join(c for c in unicodedata.normalize('NFKD',str(text).casefold()) if not unicodedata.combining(c)),re.UNICODE))


def matches(text,names,aliases=None):
    text=normalize(text); names=sorted(set(names)); hits=[]
    for name in names:
        key=normalize(name)
        if key:
            for m in re.finditer(r'(?<!\w)'+re.escape(key)+r'(?!\w)',text):hits.append((m.start(),m.end(),name))
    # Ignore a shorter match contained in a longer official name, not a second mention elsewhere.
    full={n for a,b,n in hits if not any(c<=a and b<=d and (c<a or b<d) for c,d,_ in hits)}
    if aliases:
        for alias,ns in aliases.items():
            if not alias:continue
            for m in re.finditer(r'(?<!\w)'+re.escape(alias)+r'(?!\w)',text):
                if not any(a<=m.start() and m.end()<=b for a,b,_ in hits):full.update(ns)
    return sorted(full)



def plant_matches(text,sites):
    names={r['plant_name'] for r in sites}; aliases={}
    for n in names:
        words=normalize(n).split()
        if words and len(words[0])>=3:aliases.setdefault(words[0],set()).add(n)
    return matches(text,names,aliases)


def area_matches(text,sites,plant=None,allow_short=False):
    options=[r for r in sites if not plant or r['plant_name']==plant]
    names={r['plot_name'] for r in options}
    aggregate=re.search(r'\b(?:intero impianto|intero cantiere|totale impianto|whole site|tutto (?:il|l[’\'])\s*impianto)\b',text,re.I)
    if aggregate:
        return sorted({r['plot_name'] for r in options if r.get('aggregate')}) or (list(names) if len(names)==1 else ['intero impianto'])
    # Explicit names first; aliases like 'area B' -> 'PLOT B' only when catalog confirms.
    # A single-letter or numeric label must be an explicit area selection,
    # not an Italian article or part of a date.
    hits=matches(text,{n for n in names if len(normalize(n))>1 and not normalize(n).isdigit()})
    aliases=re.findall(r'\b(?:plot|area|zona)\s+([a-z0-9]+)\b',text,re.I)
    found=set(hits)
    for a in aliases:
        # Do not mistake ordinary Italian prose for an area identifier.
        if not (len(a)==1 or a.isdigit() or re.fullmatch(r'[a-z]+\d+',a,re.I)):continue
        matching={n for n in names if normalize(n).split()[-1:]==[normalize(a)]}
        if hits and any(normalize(n).split()[-1:]==[normalize(a)] for n in hits):continue
        found.update(matching or {'PLOT '+a.upper()})
    if allow_short:
        clean=re.sub(r'^(?:(?:e|invece|anche|in|nel|nella|per)\s+)+','',normalize(text))
        clean=re.sub(r'\s+invece$','',clean)
        if clean and len(clean.split())==1:
            found.update(n for n in names if normalize(n).split()[-1:]==[clean])
    return sorted(found)


def choices(names):
    return ', '.join(sorted(set(names))) or 'nessun cantiere disponibile'
