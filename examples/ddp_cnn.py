"""Trusted module example: classify noisy horizontal vs vertical stripes using a CNN.

Optional --ddp-data: an NPZ with float images [N,1,12,12] and integer labels [N].
The trainer handles process groups, device placement, sharding and the optimizer.
"""

import numpy as np
import torch
from torch import nn
from torch.utils.data import TensorDataset


def build_model():
    return nn.Sequential(
        nn.Conv2d(1, 8, 3, padding=1), nn.BatchNorm2d(8), nn.ReLU(),
        nn.Conv2d(8, 16, 3, padding=1), nn.ReLU(),
        nn.AdaptiveAvgPool2d(1), nn.Flatten(), nn.Dropout(0.1), nn.Linear(16, 2),
    )


def build_datasets(data_path):
    if data_path is None:
        rng = torch.Generator().manual_seed(123)
        labels = torch.randint(0, 2, (640,), generator=rng)
        images = torch.randn(640, 1, 12, 12, generator=rng) * 0.45
        for i, pos in enumerate(torch.randint(1, 10, (640,), generator=rng)):
            if labels[i]:
                images[i, :, pos:pos + 2, :] += 1.8
            else:
                images[i, :, :, pos:pos + 2] += 1.8
    else:
        with np.load(data_path, allow_pickle=False) as data:
            images = torch.from_numpy(data["images"]).float()
            labels = torch.from_numpy(data["labels"]).long()
    cut = len(images) * 4 // 5
    return TensorDataset(images[:cut], labels[:cut]), TensorDataset(images[cut:], labels[cut:])


def loss(model, batch):
    images, labels = batch
    return nn.functional.cross_entropy(model(images), labels)
