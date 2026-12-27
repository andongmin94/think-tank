"""Threshold-independent, six-byte order-statistic messages for twelve signed integer ticks."""
from math import comb

import numpy as np

from journal_values import require

LEVELS = 2001
ORIGIN = LEVELS // 2
# All modes include the endpoints. Ranks are one-based. The denser modes nest the coarse ones.
RANKS = ((1, 4, 7, 10, 12), (1, 2, 4, 5, 7, 8, 10, 12), tuple(range(1, 13)))
RADII = (2000, 73, 30)
SIZES = (comb(LEVELS+4, 5), LEVELS*comb(73+7, 7), LEVELS*comb(30+11, 11))
BASES = (0, SIZES[0], SIZES[0]+SIZES[1])


def _dictionary(width, radius):
    # Entry (j,v) counts the combinations before the largest shifted digit v+j-1.
    return tuple(np.array([comb(v+j-1, j) for v in range(radius+1)], dtype=np.int64)
                 for j in range(1, width+1))


DICTS = tuple(_dictionary(len(ranks)-int(i != 0), RADII[i]) for i, ranks in enumerate(RANKS))
SCALE = _dictionary(10, 22)


def messages(length, alphabet, separation, *, endpoints):
    """Exact minimum message count for worst-case error (separation - 1) / 2."""
    require(all(type(x) is int and x > 0 for x in (length, alphabet, separation))
            and type(endpoints) is bool and (length >= 2 or not endpoints), "Invalid rank problem")
    fixed = 2*int(endpoints)
    k = fixed+(length-fixed)//separation
    return comb(alphabet+k-1, k)


def pack(words):
    payload = np.asarray(words, dtype="<u8")
    require(payload.ndim == 1 and not (payload >= (1 << 48)).any(), "Six-byte word overflow")
    return payload.view("u1").reshape(-1, 8)[:, :6].tobytes()


def unpack(data):
    raw = np.frombuffer(data, dtype="u1").reshape(-1, 6)
    return np.pad(raw, ((0, 0), (0, 2))).view("<i8").ravel()


def scaled(values):
    """A challenge beyond the two predeclared comparisons. Keep extrema and 23 levels per block."""
    z = np.sort(np.asarray(values, dtype=np.int64).reshape(-1,12), axis=1)
    lo, hi = z[:,0], z[:,-1]
    require(np.all(lo >= -ORIGIN) and np.all(hi <= ORIGIN), "Tick outside declared alphabet")
    span = (hi-lo)[:,None]
    levels = ((z[:,1:-1]-lo[:,None])*44 + span)//(2*np.maximum(1,span))
    index = sum(t[d] for t,d in zip(SCALE, levels.T, strict=True))
    payload = pack((lo+ORIGIN) | ((hi+ORIGIN) << 11) | (index << 22))
    words = unpack(payload)
    a, b = (words & 2047)-ORIGIN, ((words >> 11) & 2047)-ORIGIN
    rest = words >> 22
    decoded = np.empty_like(z)
    decoded[:,0], decoded[:,-1] = a, b
    for j in reversed(range(len(SCALE))):
        t = SCALE[j]
        digit = np.searchsorted(t, rest, side="right")-1
        rest -= t[digit]
        decoded[:,j+1] = a+(digit*(b-a)+11)//22
        require(np.array_equal(digit,levels[:,j]), "Quantizer index mismatch")
    require(not rest.any() and np.array_equal(a,lo) and np.array_equal(b,hi), "Extrema mismatch")
    # The integer cells belonging to each level are consecutive, with exact extrema.
    lower, upper = decoded.copy(), decoded.copy()
    lower[:,1:-1] = a[:,None]+np.maximum(0, ((2*levels-1)*span+43)//44)
    upper[:,1:-1] = a[:,None]+np.minimum(span, np.maximum(0, ((2*levels+1)*span-1)//44))
    require(((lower<=z)&(z<=upper)&(lower<=decoded)&(decoded<=upper)).all(), "Quantizer interval mismatch")
    return tuple(x.reshape(values.shape) for x in (decoded, lower, upper))


def encode(values, *, fixed=False):
    x = np.asarray(values)
    require(x.ndim >= 1 and x.shape[-1] == 12 and x.dtype.kind in "iu" and x.size
            and int(x.min()) >= -ORIGIN and int(x.max()) <= ORIGIN, "Expected 12 ticks between -1000 and 1000")
    z = np.sort(x.astype(np.int64).reshape(-1, 12), axis=1) + ORIGIN
    span = z[:, -1] - z[:, 0]
    modes = np.zeros(len(z), dtype=np.int8)
    if not fixed:
        modes = (span <= RADII[1]).astype(np.int8) + (span <= RADII[2])
    words = np.empty(len(z), dtype="<u8")
    for i, ranks in enumerate(RANKS):
        take = modes == i
        keep = z[take][:, np.array(ranks)-1]
        digits = keep if i == 0 else keep[:, 1:] - keep[:, :1]
        index = sum(t[d] for t, d in zip(DICTS[i], digits.T, strict=True))
        if i:
            index = index*LEVELS + keep[:, 0]
        require(np.all((index >= 0) & (index < SIZES[i])), "Index exceeds mode capacity")
        words[take] = BASES[i]+index
    return pack(words)


def decode(payload):
    words = unpack(payload)
    require(len(words) and int(words.max()) < sum(SIZES), "Unused codeword")
    modes = np.searchsorted(BASES, words, side="right") - 1
    groups = []
    for i, ranks in enumerate(RANKS):
        ix = np.flatnonzero(modes == i)
        residual = words[ix] - BASES[i]
        ordered = np.empty((len(ix), len(ranks)), dtype=np.int64)
        if i:
            residual, ordered[:, 0] = np.divmod(residual, LEVELS)
        first = int(i > 0)
        for j in reversed(range(len(DICTS[i]))):
            counts = DICTS[i][j]
            v = np.searchsorted(counts, residual, side="right") - 1
            residual -= counts[v]
            ordered[:, j+first] = v if i == 0 else ordered[:, 0]+v
        require(not residual.any() and np.all(np.diff(ordered, axis=1) >= 0)
                and np.all(ordered[:, -1] < LEVELS), "Invalid ordered digits")
        groups.append((ix, ordered-ORIGIN))
    return modes, groups


def bounds(decoded, cutoff):
    """Inclusive, attainable extreme numbers of readings strictly below an integer boundary."""
    require(type(cutoff) is int, "Use an integer threshold")
    modes, groups = decoded
    low, high = np.empty_like(modes), np.empty_like(modes)
    for (ix, values), ranks in zip(groups, RANKS, strict=True):
        n = (values < cutoff).sum(1)
        low[ix] = np.array((0, *ranks))[n]
        high[ix] = np.array((*ranks, 13))[n] - 1
    return low, high


def audit(values, decoded):
    """Check every retained digit and integrate absolute error exactly over all tick boundaries."""
    ordered = np.sort(values.astype(np.int64).reshape(-1, 12), axis=1)
    modes, groups = decoded
    require(len(modes) == len(ordered), "Wrong number of decoded blocks")
    twice_loss = np.zeros(len(ordered), dtype=np.int64)
    for (ix, kept), ranks in zip(groups, RANKS, strict=True):
        require(np.array_equal(kept, ordered[ix][:, np.array(ranks)-1]), "Round trip changed a retained rank")
        # For v_j < q <= v_(j+1) the true count is j. Ties give no cutoffs.
        j = np.arange(1, 12)
        r = np.array(ranks)
        k = np.searchsorted(r, j, side="right")
        twice_error = np.abs(r[k-1]+r[k]-1-2*j)
        twice_loss[ix] = np.diff(ordered[ix], axis=1) @ twice_error
    return twice_loss
