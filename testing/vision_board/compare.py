"""Compare what two machines found in the same video: python compare.py A.jsonl B.jsonl"""

import json
import sys

import numpy as np


def overlap(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    shared = max(w, 0) * max(h, 0)
    area = sum((x[2] - x[0]) * (x[3] - x[1]) for x in (a, b))
    return shared / (area - shared) if area > shared else 0.0


first, second = ([json.loads(line) for line in open(name)] for name in sys.argv[1:3])
assert [x["t"] for x in first] == [x["t"] for x in second], "different pictures"
pairs, alone = [], [[], []]
for x, y in zip(first, second, strict=True):
    rest = list(y["found"])
    for p in x["found"]:
        best = max((q for q in rest if q[0] == p[0]), key=lambda q: overlap(p[2], q[2]),
                   default=None)
        if best and overlap(p[2], best[2]) >= 0.5:
            rest.remove(best)
            pairs.append((abs(p[1] - best[1]), overlap(p[2], best[2])))
        else:
            alone[0].append(p[1])
    alone[1] += [q[1] for q in rest]
score = np.array(pairs)[:, 0]
print(f"{len(first)} pictures; found by both {len(pairs)}, only first {len(alone[0])}, "
      f"only second {len(alone[1])}")
print(f"score difference: median {np.median(score):.3f}, P95 {np.percentile(score, 95):.3f}")
print("scores found by one only:", sorted(alone[0] + alone[1], reverse=True))
