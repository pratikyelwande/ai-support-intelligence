"""Cache fixed DistilBERT states and backpropagate only through the final block and head."""

import torch
from torch import nn


@torch.no_grad()
def prefix(model: nn.Module, ids: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
    model.eval()
    base = model.distilbert
    states = torch.empty((*ids.shape, base.config.dim))
    order = mask.sum(1).argsort()
    for step, index in enumerate(order.split(64)):
        width = int(mask[index].sum(1).max())
        h = base.embeddings(ids[index, :width])
        for block in base.transformer.layer[:-1]:
            h = block(h, mask[index, :width])[0]
        states[index, :width] = h
        states[index, width:] = 0
        if step % 50 == 0:
            print("Frozen batches", step + 1, flush=True)
    return states


def classify(
    model: nn.Module, states: torch.Tensor, mask: torch.Tensor
) -> torch.Tensor:
    # Only CLS reaches the classifier. Other final queries cannot influence it.
    last = model.distilbert.transformer.layer[-1]
    cls = states[:, :1]
    attended = last.attention(query=cls, key=states, value=states, mask=mask)[0]
    hidden = last.sa_layer_norm(attended + cls)
    pooled = last.output_layer_norm(last.ffn(hidden) + hidden)[:, 0]
    return model.classifier(model.dropout(model.pre_classifier(pooled).relu()))
