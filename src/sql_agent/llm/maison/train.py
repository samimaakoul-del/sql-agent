"""Entraînement du mini-LLM (petit GPT caractère par caractère) avec PyTorch, sur processeur.

Architecture : décodeur Transformer (comme GPT), 4 couches, 4 têtes d'attention,
dimension 128, contexte de 512 caractères, environ 0,8 million de paramètres.
La perte n'est calculée que sur la réponse (index + explication), pas sur la question.

Le script écrit aussi les poids AVANT entraînement (« non entraîné ») : c'est le point de
départ, qui sert de témoin dans la comparaison.

Lancer (PyTorch requis : pip install -r requirements-train.txt) :
    python -m sql_agent.llm.maison.data
    python -m sql_agent.llm.maison.train --steps 3000
"""

from __future__ import annotations

import argparse
import json
import math
import random
import time
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from sql_agent.llm.maison.format import VOCAB, encode
from sql_agent.llm.maison.inference import WEIGHTS_DIR, MiniLLM

CONFIG = {"vocab": len(VOCAB), "block": 512, "layers": 4, "heads": 4, "dim": 128}


class Block(nn.Module):
    def __init__(self, dim: int, heads: int) -> None:
        super().__init__()
        self.ln1 = nn.LayerNorm(dim)
        self.qkv = nn.Linear(dim, 3 * dim)
        self.proj = nn.Linear(dim, dim)
        self.ln2 = nn.LayerNorm(dim)
        self.fc = nn.Linear(dim, 4 * dim)
        self.out = nn.Linear(4 * dim, dim)
        self.heads = heads

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        b, t, d = x.shape
        q, k, v = self.qkv(self.ln1(x)).split(d, dim=2)
        q, k, v = (z.view(b, t, self.heads, d // self.heads).transpose(1, 2) for z in (q, k, v))
        y = F.scaled_dot_product_attention(q, k, v, is_causal=True)
        x = x + self.proj(y.transpose(1, 2).reshape(b, t, d))
        return x + self.out(F.gelu(self.fc(self.ln2(x)), approximate="tanh"))


class GPT(nn.Module):
    def __init__(self, vocab: int, block: int, layers: int, heads: int, dim: int) -> None:
        super().__init__()
        self.tok = nn.Embedding(vocab, dim)
        self.pos = nn.Embedding(block, dim)
        self.blocks = nn.ModuleList(Block(dim, heads) for _ in range(layers))
        self.ln_f = nn.LayerNorm(dim)
        self.head = nn.Linear(dim, vocab, bias=False)
        self.apply(self._init)

    @staticmethod
    def _init(m: nn.Module) -> None:
        if isinstance(m, nn.Linear | nn.Embedding):
            nn.init.normal_(m.weight, std=0.02)
        if isinstance(m, nn.Linear) and m.bias is not None:
            nn.init.zeros_(m.bias)

    def forward(self, idx: torch.Tensor) -> torch.Tensor:
        x = self.tok(idx) + self.pos(torch.arange(idx.shape[1]))
        for blk in self.blocks:
            x = blk(x)
        return self.head(self.ln_f(x))


def export(model: GPT, path: Path) -> None:
    """Enregistre les poids au format numpy (lu par inference.py, sans PyTorch)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    arrays = {k: v.detach().numpy().astype(np.float32) for k, v in model.state_dict().items()}
    np.savez_compressed(path, config=json.dumps(CONFIG), **arrays)


def load_examples(path: Path) -> list[tuple[list[int], int]]:
    """(caractères, longueur de la question) ; les exemples trop longs sont écartés."""
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        ex = json.loads(line)
        ids = encode(ex["input"] + ex["output"])
        if len(ids) <= CONFIG["block"] + 1:
            out.append((ids, len(ex["input"])))
    return out


def batch(examples: list[tuple[list[int], int]], size: int, r: random.Random):
    chosen = r.sample(examples, size)
    t = max(len(ids) for ids, _ in chosen) - 1
    x = torch.zeros(size, t, dtype=torch.long)
    y = torch.full((size, t), -100, dtype=torch.long)  # -100 : ignoré par la perte
    for i, (ids, n_in) in enumerate(chosen):
        seq = torch.tensor(ids)
        x[i, : len(ids) - 1] = seq[:-1]
        y[i, n_in - 1 : len(ids) - 1] = seq[n_in:]  # on n'apprend que la réponse
    return x, y


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Entraîne le mini-LLM maison.")
    p.add_argument("--data", default="data/mini_llm/train.jsonl")
    p.add_argument("--steps", type=int, default=3000)
    p.add_argument("--batch", type=int, default=24)
    p.add_argument("--lr", type=float, default=2e-3)
    p.add_argument("--seed", type=int, default=0)
    args = p.parse_args(argv)

    torch.manual_seed(args.seed)
    r = random.Random(args.seed)
    examples = load_examples(Path(args.data))
    r.shuffle(examples)
    val, train = examples[:500], examples[500:]
    model = GPT(**{k: CONFIG[k] for k in ("vocab", "block", "layers", "heads", "dim")})
    n_params = sum(p.numel() for p in model.parameters())
    print(
        f"{len(train)} exemples d'entraînement, {len(val)} de validation ; "
        f"{n_params / 1e6:.2f} M paramètres"
    )
    export(model, WEIGHTS_DIR / "mini_llm_non_entraine.npz")  # témoin : poids aléatoires

    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    log = []
    start = time.perf_counter()
    for step in range(1, args.steps + 1):
        warm = min(1.0, step / 100)
        lr = args.lr * warm * 0.5 * (1 + math.cos(math.pi * step / args.steps))
        for g in opt.param_groups:
            g["lr"] = lr
        x, y = batch(train, args.batch, r)
        loss = F.cross_entropy(model(x).flatten(0, 1), y.flatten())
        opt.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        if step % 100 == 0 or step == 1:
            model.eval()
            with torch.no_grad():
                vx, vy = batch(val, min(64, len(val)), random.Random(1))
                vloss = F.cross_entropy(model(vx).flatten(0, 1), vy.flatten()).item()
            model.train()
            elapsed = time.perf_counter() - start
            log.append(
                {
                    "step": step,
                    "loss": round(loss.item(), 4),
                    "val_loss": round(vloss, 4),
                    "minutes": round(elapsed / 60, 1),
                }
            )
            print(
                f"pas {step:5d}  perte {loss.item():.3f}  validation {vloss:.3f}  "
                f"{elapsed / 60:.1f} min",
                flush=True,
            )
            export(model, WEIGHTS_DIR / "mini_llm.npz")  # sauvegarde régulière

    export(model, WEIGHTS_DIR / "mini_llm.npz")
    info = {
        "parametres": n_params,
        "exemples": len(train),
        "pas": args.steps,
        "batch": args.batch,
        "minutes": round((time.perf_counter() - start) / 60, 1),
        "courbe": log,
    }
    (WEIGHTS_DIR / "entrainement.json").write_text(json.dumps(info, indent=1), encoding="utf-8")

    # Contrôle : la version numpy (utilisée par l'API) calcule la même chose que PyTorch.
    model.eval()
    ids = encode(json.loads(Path(args.data).read_text(encoding="utf-8").splitlines()[0])["input"])
    with torch.no_grad():
        ref = model(torch.tensor([ids]))[0, -1].numpy()
    got = MiniLLM(WEIGHTS_DIR / "mini_llm.npz").last_logits(ids)
    print(f"écart PyTorch / numpy : {float(np.abs(ref - got).max()):.2e}")


if __name__ == "__main__":
    main()
