import json, sys

src, dst = sys.argv[1], sys.argv[2]
bundle = json.load(open(src, encoding='utf-8-sig'))
records = bundle.get('records') or []
print('records', len(records))
rec = records[0]
with open(dst, 'w', encoding='utf-8', newline='\n') as f:
    json.dump(rec, f, ensure_ascii=False, indent=2)
    f.write('\n')
print('evidence_id', rec.get('evidence_id'))
