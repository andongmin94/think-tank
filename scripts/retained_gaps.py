"""An optional fixed-width competitor for blocks with a few unusually large gaps.

The ordinary mode and the fallback are those of BlockCodec. A second tag uses
a shorter gap alphabet plus ordered extensions. No encoding uses a threshold.
"""

from dataclasses import dataclass
from itertools import pairwise

import numpy as np

from retained_series import BlockCodec


@dataclass(frozen=True)
class EscapeCodec(BlockCodec):
    extension_bits: int

    @property
    def tag_bit(self):
        return 8 * self.width - 2

    @property
    def short_bits(self):
        return self.gap_bits - 1

    @property
    def extra_start(self):
        return self.bits + (self.size - 1) * self.short_bits

    def __post_init__(self):
        super().__post_init__()
        if (
            self.gap_bits < 2
            or type(self.extension_bits) is not int
            or self.extension_bits <= self.short_bits
            or max(
                self.bits + (self.size - 1) * self.gap_bits,
                2 * self.bits + self.sum_bits,
                self.extra_start + self.extension_bits,
            )
            > self.tag_bit
        ):
            raise ValueError("No room for both tags and a gap extension")

    def encode(self, samples):
        data = np.frombuffer(super().encode(samples), np.uint8).reshape(-1, self.width).copy()
        candidates = np.flatnonzero(data[:, -1] & 128)
        z = np.sort(np.asarray(samples).reshape(-1, self.size)[candidates].astype(np.int64), axis=1)
        marker = (1 << self.short_bits) - 1
        slots = (self.tag_bit - self.extra_start) // self.extension_bits
        for idx, obs in zip(candidates, z.tolist(), strict=True):
            gaps = [b - a for a, b in pairwise(obs)]
            extra = [gap - marker for gap in gaps if gap >= marker]
            if len(extra) > slots or max(extra) >= 1 << self.extension_bits:
                continue
            word = (1 << self.tag_bit) | (obs[0] + self.bound)
            for i, gap in enumerate(gaps):
                word |= min(marker, gap) << (self.bits + i * self.short_bits)
            for i, n in enumerate(extra):
                word |= n << (self.extra_start + i * self.extension_bits)
            data[idx] = list(word.to_bytes(self.width, "little"))
        return data.tobytes()

    def decode(self, payload):
        data = np.frombuffer(payload, np.uint8).reshape(-1, self.width)
        if (data[:, -1] >= 192).any():
            raise ValueError("Unknown block mode")
        extended = (data[:, -1] & 64) != 0
        ordinary = data.copy()
        ordinary[extended] = 0
        tag, ordered, low, high, total = super().decode(ordinary.tobytes())
        marker = (1 << self.short_bits) - 1
        exact = data[~tag]
        for idx in np.flatnonzero(extended[~tag]):
            word = int.from_bytes(exact[idx], "little")
            v = (word & ((1 << self.bits) - 1)) - self.bound
            cursor = self.extra_start
            row = [v]
            for i in range(self.size - 1):
                gap = (word >> (self.bits + i * self.short_bits)) & marker
                if gap == marker:
                    if cursor + self.extension_bits > self.tag_bit:
                        raise ValueError("Too many extensions in the block")
                    gap += (word >> cursor) & ((1 << self.extension_bits) - 1)
                    cursor += self.extension_bits
                row.append(row[-1] + gap)
            if row[-1] > self.bound:
                raise ValueError("Gap outside the declared grid")
            ordered[idx] = row
        return tag, ordered, low, high, total
