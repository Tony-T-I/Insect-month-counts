"""Counts the records that read.go kept, by species, place and month, and packs them into one small file for the app.

  python3 pack.py FOLDER OUT

FOLDER has obs0.bin to obs2.bin, names.tsv and source.json. OUT gets insect-months.bin and latest.json.

insect-months.bin is: the length of the head (4 bytes, little-endian), the head, the tiles, the names. Head, tiles and names are
each deflated. The head and the tiles are made of varints (7 bits a byte, the lowest first, the top bit set when more follow).

  head   number of species; their numbers on iNaturalist, the most recorded first; number of tiles; for each tile the step from
         the tile before and its length in bytes
  tile   one square degree, numbered (latitude + 90) * 360 + longitude + 180. Number of species; for each the step from the one
         before, less one; for each its number of entries, less one; for each entry the step in cells (20 by 20, from the
         south-west corner) from the entry before; for each entry one byte, the month (0 to 11) plus 16 times the count less one,
         at most 15; then for each count above 15 what goes beyond 16
  names  text: the names of the species, one a line, in the order of the head

latest.json says how old the data is and how to check the download. `format` goes up when an older app could no longer read the file."""
import hashlib, json, pathlib, sys, zlib
import numpy as np

FORMAT = 1
SPECIES = 1_000_000  # more than there are species
RECORD = np.dtype([('species', '<u4'), ('lat', '<i2'), ('lon', '<i2'), ('month', 'u1')])  # hundredths of a degree


def varints(values):
    v = np.asarray(values, np.int64)
    size = np.ones(len(v), int)
    out = np.zeros((len(v), 5), np.uint8)
    for i in range(1, 5): size += v >= 1 << (7 * i)
    for i in range(5): out[:, i] = (v >> (7 * i)) & 127 | np.where(size > i + 1, 128, 0)
    return out[np.arange(5)[None, :] < size[:, None]].tobytes()


def deflate(b):
    z = zlib.compressobj(9, zlib.DEFLATED, -15, 9)
    return z.compress(b) + z.flush()


def pack(a, names):
    """The file, and where the names are in it."""
    ids, count = np.unique(a['species'], return_counts=True)
    order = np.argsort(-count, kind='stable')
    rank = np.empty(len(ids), np.int64); rank[order] = np.arange(len(ids))
    y = np.clip(a['lat'].astype(np.int64) + 9000, 0, 17999)
    x = np.clip(a['lon'].astype(np.int64) + 18000, 0, 35999)
    tile = y // 100 * 360 + x // 100
    cell = y % 100 // 5 * 20 + x % 100 // 5
    key = ((tile * SPECIES + rank[np.searchsorted(ids, a['species'])]) * 400 + cell) * 12 + a['month'] - 1
    del y, x, tile, cell
    key, n = np.unique(key, return_counts=True)
    month = key % 12; key //= 12
    cell = key % 400; key //= 400
    species = key % SPECIES
    tile = key // SPECIES

    start = np.r_[0, np.flatnonzero(np.diff(tile)) + 1]
    tiles = []
    for i, j in zip(start, np.r_[start[1:], len(tile)]):
        s, c, m, k = species[i:j], cell[i:j], month[i:j], n[i:j]
        new = np.r_[True, s[1:] != s[:-1]]
        at = np.flatnonzero(new)
        before = np.r_[0, c[:-1]]; before[new] = 0
        tiles.append((int(tile[i]), deflate(
            varints([len(at)]) + varints(np.diff(np.r_[-1, s[at]]) - 1) + varints(np.diff(np.r_[at, len(s)]) - 1) + varints(c - before)
            + (m | (np.minimum(k, 16) - 1) << 4).astype(np.uint8).tobytes() + varints(k[k >= 16] - 16))))
    steps = np.diff([0] + [t for t, _ in tiles])
    head = deflate(varints([len(ids)]) + varints(ids[order]) + varints([len(tiles)])
                   + varints(np.column_stack([steps, [len(z) for _, z in tiles]]).ravel()))
    body = len(head).to_bytes(4, 'little') + head + b''.join(z for _, z in tiles)
    text = deflate('\n'.join(names[int(i)] for i in ids[order]).encode())
    return body + text, [len(body), len(text)], len(ids)


def main(folder, out):
    folder, out = pathlib.Path(folder), pathlib.Path(out)
    a = np.concatenate([np.fromfile(folder / f'obs{i}.bin', RECORD) for i in range(3)])
    names = {}
    for line in (folder / 'names.tsv').read_text('utf-8').splitlines():
        i, name = line.split('\t')
        names[int(i)] = name
    data, where, species = pack(a, names)
    (out / 'insect-months.bin').write_bytes(data)
    latest = {'format': FORMAT, 'date': json.loads((folder / 'source.json').read_text())['date'], 'bytes': len(data),
              'md5': hashlib.md5(data).hexdigest(), 'names': where, 'species': species, 'records': len(a)}
    (out / 'latest.json').write_text(json.dumps(latest) + '\n')
    print(json.dumps(latest))


if __name__ == '__main__':
    main(*sys.argv[1:])
