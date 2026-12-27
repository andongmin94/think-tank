"""Python 3.11 support for seeded binomial draws used in analysis and independent replay."""
import math
import random


class Random(random.Random):
    def binomialvariate(self, n, p):
        """Match CPython's draw order, including reflection and rejection, for grouped counts."""
        if n < 0 or not 0 <= p <= 1:
            raise ValueError("Invalid binomial count or probability")
        if p == 0 or p == 1:
            return n if p else 0
        if n == 1:
            return int(self.random() < p)
        if p > 0.5:
            return n - self.binomialvariate(n, 1 - p)

        mean = n * p
        if mean < 10:
            # Devroye's geometric waiting times between successive successes.
            log_failure = math.log2(1 - p)
            if not log_failure:
                return 0
            successes = position = 0
            while position <= n:
                u = self.random()
                if u:
                    position += 1 + math.floor(math.log2(u) / log_failure)
                    successes += position <= n
            return successes

        # Hörmann's BTRS sampler avoids iterating over every unit in a large cohort.
        sigma = math.sqrt(mean * (1 - p))
        width = 1.15 + 2.53 * sigma
        tail = 0.0248 * width - 0.0873 + 0.01 * p
        center = mean + 0.5
        while True:
            u = self.random() - 0.5
            distance = 0.5 - abs(u)
            if not distance:
                continue
            k = math.floor(center + u * (width + 2 * tail / distance))
            if not 0 <= k <= n:
                continue
            v = self.random()
            if distance >= 0.07 and v <= 0.92 - 4.2 / width:
                return k
            mode = math.floor((n + 1) * p)
            ratio = (math.lgamma(mode + 1) + math.lgamma(n - mode + 1)
                     - math.lgamma(k + 1) - math.lgamma(n - k + 1)
                     + (k - mode) * math.log(p / (1 - p)))
            scale = (2.83 + 5.1 / width) * sigma / (tail / (distance * distance) + width)
            if not v or math.log(v * scale) <= ratio:
                return k
