"""Explicit export/import of text-only character cards; no chats or executable tools."""
import json
from contextlib import closing
from pathlib import Path

MAX_CARD_BYTES = 512_000

def export_card(store, pid, path):
    row = next((r for r in store.profiles() if r[0] == pid), None)
    if row is None: raise ValueError('Character not found')
    data = dict(format='clover-character-v1', name=row[1], prompt=row[2], memory=row[3])
    raw = json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8')
    if len(raw)>MAX_CARD_BYTES: raise ValueError('Card too large')
    with Path(path).open('wb') as f: f.write(raw)

def import_card(store, path):
    with Path(path).open('rb') as f: raw=f.read(MAX_CARD_BYTES+1)
    if len(raw)>MAX_CARD_BYTES: raise ValueError('Card too large')
    data=json.loads(raw)
    if not isinstance(data,dict) or data.get('format')!='clover-character-v1': raise ValueError('Not a Clover character card')
    name,prompt,memory=(data.get(k) for k in ('name','prompt','memory'))
    if not all(isinstance(x,str) for x in (name,prompt,memory)) or not name.strip() or len(name)>200:
        raise ValueError('Invalid character card fields')
    with closing(store.connect()) as db, db:
        existing={r[0] for r in db.execute('SELECT name FROM profiles')}
        base=name.strip(); name=base; i=2
        while name in existing:
            name=f'{base} ({i})'; i+=1
        return db.execute('INSERT INTO profiles(name,prompt,memory) VALUES(?,?,?)',(name,prompt,memory)).lastrowid
