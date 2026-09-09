import re, csv, collections, unicodedata
s=open('data/obs_audit/karnataka_trg_locations.kml',encoding='utf-8',errors='replace').read()
pm=re.findall(r"<Placemark>(.*?)</Placemark>", s, re.S)
def fld(b,n):
    m=re.search(rf'<SimpleData name="{n}">(.*?)</SimpleData>', b, re.S)
    return m.group(1).strip() if m else None
def norm(x):
    x=unicodedata.normalize("NFKD",x or "").upper()
    x=re.sub(r"\(GP\)|\(HOBLI\)|\(TALUK\)","",x)
    return re.sub(r"[^A-Z0-9]","",x)
kml=[]
for b in pm:
    c=re.search(r"<coordinates>\s*([-\d.]+),([-\d.]+)", b)
    kml.append(dict(name=fld(b,"TM_RainGauge_LocationName"), kgis=fld(b,"KGISCode"),
                    vid=fld(b,"KGISVillageID"), lon=float(c.group(1)), lat=float(c.group(2))))
print(f"KML placemarks {len(kml)}, with name {sum(1 for k in kml if k['name'])}, with KGISCode {sum(1 for k in kml if k['kgis'])}")
byname=collections.defaultdict(list)
for k in kml: byname[norm(k["name"])].append(k)
print(f"distinct normalised KML names: {len(byname)}   names occurring >1x: {sum(1 for v in byname.values() if len(v)>1)}")

rows=list(csv.DictReader(open('data/ksndmc/raw/ka_all_stations_2023.csv',encoding='utf-8',errors='replace')))
print(f"\nCSV stations {len(rows)}   districts {len({r['DISTRICT'] for r in rows})}   taluks {len({(r['DISTRICT'],r['TALUK']) for r in rows})}")
uniq=amb=miss=0; matched=[]
for r in rows:
    n=norm(r["STATION"]); c=byname.get(n)
    if not c: miss+=1
    elif len(c)==1: uniq+=1; matched.append((r,c[0]))
    else: amb+=1
print(f"join on normalised name:  unique {uniq} ({100*uniq/len(rows):.1f}%)   ambiguous {amb} ({100*amb/len(rows):.1f}%)   unmatched {miss} ({100*miss/len(rows):.1f}%)")
