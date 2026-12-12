"""GRU sequence model over eligible CDMs (variable length, packed). Two heads: final-risk regression and
dangerous-event logit. The last hidden state is the learned temporal embedding used by the hybrid model."""
from __future__ import annotations

import numpy as np
import torch
from torch import nn
from torch.nn.utils.rnn import pack_padded_sequence, pad_packed_sequence, pad_sequence

HIDDEN = 32


class CdmGRU(nn.Module):
    def __init__(self, n_in: int, hidden: int = HIDDEN):
        super().__init__()
        self.gru = nn.GRU(n_in, hidden, batch_first=True)
        self.reg = nn.Linear(hidden, 1)
        self.cls = nn.Linear(hidden, 1)

    def forward(self, x, lengths, return_states=False):
        packed = pack_padded_sequence(x, lengths.cpu(), batch_first=True, enforce_sorted=False)
        out, h = self.gru(packed)
        emb = h[-1]
        res = (self.reg(emb).squeeze(-1), self.cls(emb).squeeze(-1), emb)
        if return_states:
            states, _ = pad_packed_sequence(out, batch_first=True)
            return res + (states,)
        return res


class CdmLSTM(nn.Module):
    """LSTM counterpart of CdmGRU (same packing, heads and embedding size) for the GRU-vs-LSTM comparison."""
    def __init__(self, n_in: int, hidden: int = HIDDEN):
        super().__init__()
        self.lstm = nn.LSTM(n_in, hidden, batch_first=True)
        self.reg = nn.Linear(hidden, 1)
        self.cls = nn.Linear(hidden, 1)

    def forward(self, x, lengths, return_states=False):
        packed = pack_padded_sequence(x, lengths.cpu(), batch_first=True, enforce_sorted=False)
        out, (h, _c) = self.lstm(packed)
        emb = h[-1]
        res = (self.reg(emb).squeeze(-1), self.cls(emb).squeeze(-1), emb)
        if return_states:
            states, _ = pad_packed_sequence(out, batch_first=True)
            return res + (states,)
        return res


def _batch(seqs, idx):
    xs = [torch.from_numpy(seqs[i]) for i in idx]
    return pad_sequence(xs, batch_first=True), torch.tensor([len(s) for s in xs])


def train_gru(seqs_tr, yreg_tr, ycls_tr, seqs_va, yreg_va, ycls_va, seed: int, max_epochs=80, patience=8, log=print, cell="gru"):
    """Adam + early stopping on the validation loss. Returns the best model (by validation loss). cell: gru | lstm."""
    torch.manual_seed(seed)
    np.random.seed(seed)
    model = (CdmGRU if cell == "gru" else CdmLSTM)(seqs_tr[0].shape[1])
    opt = torch.optim.Adam(model.parameters(), lr=2e-3, weight_decay=1e-5)
    pos = max(1.0, float(len(ycls_tr) - ycls_tr.sum()) / max(1.0, float(ycls_tr.sum())))
    bce = nn.BCEWithLogitsLoss(pos_weight=torch.tensor(pos))
    yr_t, yc_t = torch.tensor(yreg_tr, dtype=torch.float32), torch.tensor(ycls_tr, dtype=torch.float32)
    yr_v, yc_v = torch.tensor(yreg_va, dtype=torch.float32), torch.tensor(ycls_va, dtype=torch.float32)
    xv, lv = _batch(seqs_va, range(len(seqs_va)))
    rng = np.random.default_rng(seed)
    best, best_state, wait = float("inf"), None, 0
    for epoch in range(max_epochs):
        model.train()
        order = rng.permutation(len(seqs_tr))
        for b in range(0, len(order), 256):
            idx = order[b:b + 256]
            x, l = _batch(seqs_tr, idx)
            pr, pc, _ = model(x, l)
            loss = nn.functional.mse_loss(pr, yr_t[idx]) + bce(pc, yc_t[idx])
            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
        model.eval()
        with torch.no_grad():
            pr, pc, _ = model(xv, lv)
            vloss = float(nn.functional.mse_loss(pr, yr_v) + bce(pc, yc_v))
        if vloss < best - 1e-4:
            best, best_state, wait = vloss, {k: v.clone() for k, v in model.state_dict().items()}, 0
        else:
            wait += 1
            if wait >= patience:
                break
    model.load_state_dict(best_state)
    log(f"    {cell.upper()} stopped after {epoch + 1} epochs, best val loss {best:.4f}")
    return model, {"epochs": epoch + 1, "best_val_loss": best}


@torch.no_grad()
def predict_gru(model, seqs):
    model.eval()
    x, l = _batch(seqs, range(len(seqs)))
    pr, pc, emb = model(x, l)
    return pr.numpy(), torch.sigmoid(pc).numpy(), emb.numpy()


def xray(model, seq: np.ndarray, steps: int = 32) -> dict:
    """Hidden states per CDM and integrated-gradients attribution of the regression output to each CDM
    (baseline = all-zero standardised inputs, i.e. the training mean). Used by the ground-station X-ray scan."""
    model.eval()
    x = torch.from_numpy(seq).unsqueeze(0)
    l = torch.tensor([len(seq)])
    with torch.no_grad():
        _, _, _, states = model(x, l, return_states=True)
    alphas = torch.linspace(1.0 / steps, 1.0, steps)
    grads = torch.zeros_like(x)
    for a in alphas:
        xi = (x * a).requires_grad_(True)
        pr, _, _ = model(xi, l)
        pr.sum().backward()
        grads += xi.grad
    ig = (x * grads / steps).squeeze(0).sum(-1).numpy()  # per-CDM attribution (sum over input features)
    return {"hidden_states": states.squeeze(0).numpy().round(4).tolist(), "attribution": ig.round(5).tolist()}
