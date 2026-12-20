"""Synthetic mini-batch example. Pass --device cuda --training-hours 1 [--gpu-ids 0,1]."""

import torch
from torch import nn


def experiment(data_path, device):
    training = globals()["TRAINING"]
    batch_size = 32 * len(training.devices)
    model = training.parallelize(nn.Sequential(nn.Linear(16, 64), nn.ReLU(), nn.Dropout(0.1), nn.Linear(64, 2)))
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.005)
    schedule = torch.optim.lr_scheduler.StepLR(optimizer, 40, gamma=0.7)
    test = torch.randn(512, 16, device=device)
    start = training.restore(model, optimizer, scheduler=schedule)
    for step in range(start + 1, 121):
        x = torch.randn(batch_size, 16, device=device)
        y = (x[:, 0] > x[:, 1]).long()
        optimizer.zero_grad(set_to_none=True)
        nn.functional.cross_entropy(model(x), y).backward()
        optimizer.step()
        schedule.step()
        if step % 40 == 0 and step < 120:
            training.save(step, model, optimizer, scheduler=schedule)
    model.eval()
    with torch.no_grad():
        correct = model(test).argmax(1) == (test[:, 0] > test[:, 1]).long()
    return {"accuracy": correct.float().mean().item()}, model
