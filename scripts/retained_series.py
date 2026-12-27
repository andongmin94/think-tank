"""Threshold counts on quantized series. The codec sees no query threshold.

The last axis holds samples in each block. Use integers on a declared grid.
Saving an unordered multiset supports threshold queries but discards timestamps.
NumPy is needed only when using these kernels.
"""

from dataclasses import dataclass

import numpy as np


def count_bounds(low, high, least, most, *, size, cutoff=0, attained=True):
    """Inclusive feasible counts below cutoff for a sum in [least, most].

    If attained, both endpoints occur in the block. Otherwise they constrain
    the observations from outside. This distinction matters for summaries
    computed on a different time grid. Only use entries where valid is true.
    """
    if type(size) is not int or size < 2 or type(cutoff) is not int or type(attained) is not bool:
        raise ValueError("Specify a block size, integer cutoff and endpoint convention")
    arrays = np.broadcast_arrays(low, high, least, most)
    if any(v.dtype.kind not in "iu" for v in arrays):
        raise ValueError("Use integer ticks for all bounds")
    limit = np.iinfo(np.int64).max // (4 * size)
    if abs(cutoff) >= limit or any(v.size and (int(v.max()) >= limit or int(v.min()) <= -limit) for v in arrays):
        raise ValueError("Range exceeds exact integer arithmetic")
    m, M, a, b = [x.astype(np.int64, copy=False) for x in arrays]
    span = M - m if attained else 0
    valid = (m <= M) & (a <= b) & (a <= size * M - span) & (b >= size * m + span)
    lower = np.where(M < cutoff, size, 0)
    upper = lower.copy()
    cross = (m < cutoff) & (M >= cutoff)
    # For k values below q, the smallest sum is k*m + (size-k)*q
    # plus M-q if the maximum must occur. The largest uses q-1 and M,
    # with the corresponding adjustment for a required minimum.
    x, y = m[cross], M[cross]
    left = size * cutoff + (y - cutoff if attained else 0) - b[cross]
    right = size * y + (x - cutoff + 1 if attained else 0) - a[cross]
    lower[cross] = np.maximum(int(attained), -((-left) // (cutoff - x)))
    upper[cross] = np.minimum(size - int(attained), right // (y - cutoff + 1))
    return lower, upper, valid & (lower <= upper)


def rounded_bounds(low, high, mean, *, size, cutoff=0, attained=True):
    """Rounding to the nearest tick with ties toward positive infinity."""
    mean = np.asarray(mean)
    if (
        type(size) is not int
        or size < 2
        or mean.dtype.kind not in "iu"
        or (mean.size and max(abs(int(mean.min())), abs(int(mean.max()))) >= 2**61 // size)
    ):
        raise ValueError("Use representable integer means and a block size of at least two")
    floor = mean.astype(np.int64) * size - size // 2
    return count_bounds(low, high, floor, floor + size - 1, size=size, cutoff=cutoff, attained=attained)


def interpolate(samples, step, phase):
    """Return integer numerators on the original grid. Denominator is step."""
    samples = np.asarray(samples)
    if (
        samples.ndim != 2
        or not samples.shape[1]
        or samples.dtype.kind not in "iu"
        or type(step) is not int
        or type(phase) is not int
        or not 0 <= phase < step
    ):
        raise ValueError("Supply a case by sample matrix and a valid sampling phase")
    if samples.size and max(abs(int(samples.min())), abs(int(samples.max()))) >= (1 << 62) // step:
        raise ValueError("Interpolation exceeds integer precision")
    slots, r = np.divmod(np.arange(samples.shape[1] * step) - phase, step)
    x = samples.astype(np.int64, copy=False)
    return (step - r) * x.take(slots, axis=1, mode="clip") + r * x.take(slots + 1, axis=1, mode="clip")


@dataclass(frozen=True)
class BlockCodec:
    """One fixed-width word per block, with a tagged min/max/sum alternative."""

    size: int
    bound: int
    gap_bits: int
    width: int

    @property
    def bits(self):
        return (2 * self.bound).bit_length()

    @property
    def sum_bits(self):
        return (2 * self.bound * self.size).bit_length()

    def __post_init__(self):
        if (
            not all(type(v) is int and v > 0 for v in (self.size, self.bound, self.gap_bits, self.width))
            or self.size < 2
            or self.width > 8
            or max(self.bits + (self.size - 1) * self.gap_bits, 2 * self.bits + self.sum_bits) >= 8 * self.width
        ):
            raise ValueError("Both representations and their tag must fit in the block budget")

    def encode(self, samples):
        z = np.asarray(samples)
        if (
            z.ndim < 1
            or z.shape[-1] != self.size
            or z.dtype.kind not in "iu"
            or (z.size and (int(z.min()) < -self.bound or int(z.max()) > self.bound))
        ):
            raise ValueError("Samples exceed the declared range or block size")
        z = np.sort(z.astype(np.int64), axis=-1)
        gaps = np.diff(z, axis=-1)
        tag = (gaps >= 1 << self.gap_bits).any(-1)
        word = np.asarray(z[..., 0] + self.bound, dtype=np.uint64)
        backup = (
            word
            | (np.asarray(z[..., -1] + self.bound, dtype=np.uint64) << self.bits)
            | (np.asarray(z.sum(-1) + self.bound * self.size, dtype=np.uint64) << (2 * self.bits))
            | (1 << (8 * self.width - 1))
        )
        for i in range(self.size - 1):
            word |= (gaps[..., i].astype(np.uint64) & ((1 << self.gap_bits) - 1)) << (self.bits + self.gap_bits * i)
        return (
            np.where(tag, backup, word).astype("<u8").reshape(-1).view("u1").reshape(-1, 8)[:, : self.width].tobytes()
        )

    def decode(self, payload):
        data = np.frombuffer(payload, dtype=np.uint8).reshape(-1, self.width)
        words = np.pad(data, ((0, 0), (0, 8 - self.width))).view("<u8").ravel()
        tag = (words >> (8 * self.width - 1)).astype(bool)
        mask = (1 << self.bits) - 1
        low = (words & mask).astype(np.int64) - self.bound
        high = ((words[tag] >> self.bits) & mask).astype(np.int64) - self.bound
        totals = ((words[tag] >> (2 * self.bits)) & ((1 << self.sum_bits) - 1)).astype(
            np.int64
        ) - self.bound * self.size
        ordered = np.empty((np.count_nonzero(~tag), self.size), dtype=np.int64)
        ordered[:, 0] = low[~tag]
        exact = words[~tag]
        for i in range(self.size - 1):
            gap = (exact >> (self.bits + i * self.gap_bits)) & ((1 << self.gap_bits) - 1)
            ordered[:, i + 1] = ordered[:, i] + gap.astype(np.int64)
        m = low[tag]
        if (
            (ordered > self.bound).any()
            or (m > high).any()
            or (high > self.bound).any()
            or (totals < m * (self.size - 1) + high).any()
            or (totals > high * (self.size - 1) + m).any()
        ):
            raise ValueError("Decoded values are outside the declared grid")
        return tag, ordered, m, high, totals

    def counts(self, payload, cutoff):
        tag, ordered, low, high, total = self.decode(payload)
        a, b, ok = count_bounds(low, high, total, total, size=self.size, cutoff=cutoff)
        if not ok.all():
            raise ValueError("Invalid stored summary")
        result = np.empty(len(tag))
        result[tag] = (a + b) / 2
        result[~tag] = (ordered < cutoff).sum(1)
        return result
