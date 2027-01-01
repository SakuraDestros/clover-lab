"""Bounded GGUF v2/v3 header reader. Never reads tensor weights."""
import struct
from pathlib import Path

_LIMIT = 64 * 1024 * 1024
_FIXED = {0:1,1:1,2:2,3:2,4:4,5:4,6:4,7:1,10:8,11:8,12:8}

def read_metadata(path: Path) -> dict:
    result = {}
    try:
        with path.open('rb') as f:
            end = min(path.stat().st_size, _LIMIT)
            def read(n):
                if n < 0 or f.tell() + n > end: raise ValueError('metadata limit')
                b = f.read(n)
                if len(b) != n: raise ValueError('truncated')
                return b
            def number(fmt): return struct.unpack('<'+fmt, read(struct.calcsize('<'+fmt)))[0]
            def skip(n):
                if n < 0 or f.tell()+n > end: raise ValueError('metadata limit')
                f.seek(n,1)
            def string(keep=False):
                n=number('Q')
                if keep and n <= 16384: return read(n).decode('utf-8','replace')
                skip(n)
            def value(t, keep=False):
                if t==8: return string(keep)
                if t==9:
                    et,n=number('I'),number('Q')
                    if et in _FIXED: skip(n*_FIXED[et]); return
                    if et!=8 or n>1000000: raise ValueError('unsupported array')
                    for _ in range(n): string()
                    return
                if t not in _FIXED: raise ValueError('unsupported type')
                if keep and t in (0,2,4,10): return number({0:'B',2:'H',4:'I',10:'Q'}[t])
                skip(_FIXED[t])
            if read(4)!=b'GGUF' or number('I') not in (2,3): return result
            number('Q'); n=number('Q')
            if n>100000: return result
            for _ in range(n):
                k=string(True); t=number('I')
                keep=bool(k and (k=='general.architecture' or k.endswith('.context_length')))
                v=value(t,keep)
                if keep and v is not None: result[k]=v
                arch=result.get('general.architecture')
                if arch and f'{arch}.context_length' in result: break
    except (OSError, ValueError, struct.error, OverflowError): pass
    return result
