"""Single-device scale check. The 3.75 GiB matrix has 1,006,632,960 trainable parameters."""
import torch
from torch import nn


def experiment(data_path, device):
    training = globals()["TRAINING"]
    model = training.parallelize(nn.Linear(32768, 30720, bias=False, device=device))
    opt = torch.optim.SGD(model.parameters(), lr=0.05, momentum=0.9, foreach=False)
    x = torch.randn(16, 32768, device=device)
    with torch.no_grad():
        initial = model(x).square().mean().item()
    for step in range(training.restore(model, opt) + 1, 4):
        opt.zero_grad(set_to_none=True)
        model(x).square().mean().backward()
        opt.step()
        if step == 2:
            training.save(step, model, opt)
    with torch.no_grad():
        loss = model(x).square().mean().item()
    allocated = torch.cuda.max_memory_allocated()
    total = torch.cuda.get_device_properties(0).total_memory
    assert loss < initial
    return {"loss": loss, "initial_loss": initial, "peak_bytes": allocated, "device_bytes": total}, model
