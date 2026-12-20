"""Layer partitioning example. Pass --device cuda --training-hours 1 --gpu-ids 0,1."""

import torch
from torch import nn


class Pipeline(nn.Module):
    def __init__(self, devices):
        super().__init__()
        self.devices = devices
        self.blocks = nn.ModuleList(nn.Linear(128, 128).to(d) for d in devices)

    def forward(self, x):
        for layer, device in zip(self.blocks, self.devices, strict=True):
            x = torch.tanh(layer(x.to(device)))
        return x


def experiment(data_path, device):
    training = globals()["TRAINING"]
    model = Pipeline(training.devices)
    optimizer = torch.optim.SGD(model.parameters(), lr=0.1, momentum=0.9)
    x = torch.randn(64, 128, device=device)
    target = x.sin().to(training.devices[-1])
    start = training.restore(model, optimizer)
    for step in range(start + 1, 101):
        optimizer.zero_grad(set_to_none=True)
        nn.functional.mse_loss(model(x), target).backward()
        optimizer.step()
        if step in (25, 50, 75):
            training.save(step, model, optimizer)
    with torch.no_grad():
        return {"mse": nn.functional.mse_loss(model(x), target).item()}, model
