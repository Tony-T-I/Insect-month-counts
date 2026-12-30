"""Reads a finished counts file back, the way the app does, and stops the job when something looks wrong.

  python3 check.py OUT [PREVIOUS_LATEST.JSON]"""
import hashlib, json, pathlib, sys, zlib

LEAST = 40_000_000  # there were 43 million records in December 2026


class Varints:
    def __init__(self, b, at=0): self.b, self.at = b, at
    def next(self):
        v = shift = 0
        while True:
            c = self.b[self.at]; self.at += 1
            v |= (c & 127) << shift; shift += 7
            if c < 128: return v


def unpack(data, where):
    """The species, their names, and an iterator of (tile, place in the list of species, cell, month, count)."""
    length = int.from_bytes(data[:4], 'little')
    r = Varints(zlib.decompress(data[4:4 + length], -15))
    ids = [r.next() for _ in range(r.next())]
    tiles, tile, at = [], 0, 4 + length
    for _ in range(r.next()):
        tile += r.next(); size = r.next()
        tiles.append((tile, at, size)); at += size
    assert at == where[0] and at + where[1] == len(data), 'the parts do not add up to the file'
    names = zlib.decompress(data[where[0]:], -15).decode().split('\n')

    def entries():
        for tile, at, size in tiles:
            r = Varints(zlib.decompress(data[at:at + size], -15))
            n, s, species = r.next(), -1, []
            for _ in range(n): s += r.next() + 1; species.append(s)
            many = [r.next() + 1 for _ in range(n)]
            cells = []
            for k in many:
                c = 0
                for _ in range(k): c += r.next(); cells.append(c)
            marks = r.b[r.at:r.at + len(cells)]; r.at += len(cells)
            i = 0
            for s, k in zip(species, many):
                for _ in range(k):
                    few = marks[i] >> 4
                    yield tile, s, cells[i], marks[i] & 15, few + 1 if few < 15 else 16 + r.next()
                    i += 1
            assert r.at == len(r.b), f'tile {tile} has bytes left over'
    return ids, names, entries()


def main(out, previous=None):
    out = pathlib.Path(out)
    latest, data = json.loads((out / 'latest.json').read_text()), (out / 'insect-months.bin').read_bytes()
    assert len(data) == latest['bytes'] and hashlib.md5(data).hexdigest() == latest['md5'], 'latest.json is about another file'
    ids, names, entries = unpack(data, latest['names'])
    assert len(ids) == len(names) == latest['species'] == len(set(ids)) and all(names), 'species and names do not match'
    months, total = [0] * 12, 0
    for tile, s, cell, month, count in entries:
        assert s < len(ids) and cell < 400
        months[month] += count; total += count
    assert total == latest['records'], f'{total} records in the file, {latest["records"]} expected'
    assert total >= LEAST and all(months), 'far too few records'
    if previous:
        before = json.loads(pathlib.Path(previous).read_text())
        assert latest['date'] > before['date'], 'not newer than what is already published'
        assert total >= before['records'] * 0.97, f'only {total} records, after {before["records"]} last time'
    print(f'{total:,} records of {len(ids):,} species, {len(data) / 1e6:.1f} MB, data of {latest["date"]}. By month: {months}')


if __name__ == '__main__':
    main(*sys.argv[1:])
