"""python3 -m unittest test_pack: packs made-up records, reads them back and compares."""
import unittest
from collections import Counter
import numpy as np
from check import unpack
from pack import RECORD, pack


class Pack(unittest.TestCase):
    def test_everything_comes_back(self):
        r = np.random.default_rng(1)
        a = np.zeros(20_000, RECORD)
        a['species'] = r.choice([7, 47219, 1_700_000, 52747], len(a), p=[.6, .3, .05, .05])
        a['lat'] = r.choice([-9000, -1, 0, 4307, 4312, 9000], len(a))
        a['lon'] = r.choice([-18000, -8943, -1, 0, 18000], len(a))
        a['month'] = r.integers(1, 13, len(a))
        a = np.concatenate([a, np.repeat(a[:1], 40_000)])  # a count that needs three bytes
        names = {7: 'Aus bus', 47219: 'Apis mellifera', 1_700_000: 'Cus dus', 52747: 'Éus fus'}
        data, where, species = pack(a, names)
        ids, got, entries = unpack(data, where)
        self.assertEqual(ids[0], 7)
        self.assertEqual(got, [names[i] for i in ids])
        want = Counter()
        for s, la, lo, m in a.tolist():
            y, x = min(la + 9000, 17999), min(lo + 18000, 35999)
            want[y // 100 * 360 + x // 100, s, y % 100 // 5 * 20 + x % 100 // 5, m - 1] += 1
        self.assertEqual({(t, ids[s], c, m): n for t, s, c, m, n in entries}, dict(want))


if __name__ == '__main__':
    unittest.main()
