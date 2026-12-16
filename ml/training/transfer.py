"""Cache fixed DistilBERT states and backpropagate only through the final block and head."""

import torch
from torch import nn
from transformers.masking_utils import create_bidirectional_mask


@torch.no_grad()
def prefix(model: nn.Module, ids: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
    model.eval()
    base = model.distilbert
    states = torch.empty((*ids.shape, base.config.dim))
    order = mask.sum(1).argsort()
    for step, index in enumerate(order.split(64)):
        width = int(mask[index].sum(1).max())
        h = base.embeddings(ids[index, :width])
        attention = create_bidirectional_mask(
            config=base.config, inputs_embeds=h, attention_mask=mask[index, :width]
        )
        for block in base.transformer.layer[:-1]:
            h = block(h, attention_mask=attention)
        states[index, :width] = h
        states[index, width:] = 0
        if step % 50 == 0:
            print("Frozen batches", step + 1, flush=True)
    return states


def classify(
    model: nn.Module, states: torch.Tensor, mask: torch.Tensor
) -> torch.Tensor:
    # Use the same mask and final block as Transformers' normal forward path.
    base = model.distilbert
    attention = create_bidirectional_mask(
        config=base.config, inputs_embeds=states, attention_mask=mask
    )
    pooled = base.transformer.layer[-1](states, attention_mask=attention)[:, 0]
    return model.classifier(model.dropout(model.pre_classifier(pooled).relu()))
