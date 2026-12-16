"""Génération avec le mini-LLM, en numpy seulement (pas de PyTorch dans l'image Docker).

Même calcul que le modèle PyTorch de train.py ; train.py vérifie à la fin que les deux
donnent les mêmes sorties. Décodage glouton (le caractère le plus probable à chaque pas,
l'équivalent de temperature = 0) avec un cache des clés/valeurs pour aller vite.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from sql_agent.llm.maison.format import END, STOI, decode, encode

WEIGHTS_DIR = Path(__file__).resolve().parent / "poids"
MAX_ANSWER = 320  # nombre maximal de caractères écrits


def _layer_norm(x: np.ndarray, w: np.ndarray, b: np.ndarray) -> np.ndarray:
    mu = x.mean(-1, keepdims=True)
    var = ((x - mu) ** 2).mean(-1, keepdims=True)
    return np.asarray((x - mu) / np.sqrt(var + 1e-5) * w + b)


def _gelu(x: np.ndarray) -> np.ndarray:
    return np.asarray(0.5 * x * (1 + np.tanh(0.7978845608028654 * (x + 0.044715 * x**3))))


class MiniLLM:
    def __init__(self, path: Path) -> None:
        data = np.load(path)
        self.cfg = json.loads(str(data["config"]))
        self.w = {k: data[k] for k in data.files if k != "config"}

    def _lin(self, x: np.ndarray, name: str) -> np.ndarray:
        y = x @ self.w[f"{name}.weight"].T
        bias = self.w.get(f"{name}.bias")
        return np.asarray(y + bias if bias is not None else y)

    def _forward(self, ids: list[int], start: int, cache: list[list[np.ndarray]]) -> np.ndarray:
        """Calcule les positions start..start+len(ids)-1 ; complète le cache k/v."""
        d, h = self.cfg["dim"], self.cfg["heads"]
        hd = d // h
        x = self.w["tok.weight"][ids] + self.w["pos.weight"][start : start + len(ids)]
        for i in range(self.cfg["layers"]):
            p = f"blocks.{i}"
            qkv = self._lin(
                _layer_norm(x, self.w[f"{p}.ln1.weight"], self.w[f"{p}.ln1.bias"]), f"{p}.qkv"
            )
            q, k, v = (z.reshape(len(ids), h, hd).transpose(1, 0, 2) for z in np.split(qkv, 3, -1))
            if cache[i]:
                k = np.concatenate([cache[i][0], k], axis=1)
                v = np.concatenate([cache[i][1], v], axis=1)
            cache[i] = [k, v]
            att = q @ k.transpose(0, 2, 1) / np.sqrt(hd)
            total = k.shape[1]
            mask = np.arange(total)[None, :] > (np.arange(len(ids)) + start)[:, None]
            att = np.where(mask, -1e9, att)
            att = np.exp(att - att.max(-1, keepdims=True))
            att /= att.sum(-1, keepdims=True)
            y = (att @ v).transpose(1, 0, 2).reshape(len(ids), d)
            x = x + self._lin(y, f"{p}.proj")
            hid = _gelu(
                self._lin(
                    _layer_norm(x, self.w[f"{p}.ln2.weight"], self.w[f"{p}.ln2.bias"]), f"{p}.fc"
                )
            )
            x = x + self._lin(hid, f"{p}.out")
        x = _layer_norm(x, self.w["ln_f.weight"], self.w["ln_f.bias"])
        return np.asarray(x @ self.w["head.weight"].T)

    def last_logits(self, ids: list[int]) -> np.ndarray:
        cache: list[list[np.ndarray]] = [[] for _ in range(self.cfg["layers"])]
        return np.asarray(self._forward(ids, 0, cache)[-1])

    def generate(self, prompt: str) -> str:
        """Écrit la réponse au texte d'entrée (décodage glouton)."""
        ids = encode(prompt)
        room = self.cfg["block"] - len(ids)
        cache: list[list[np.ndarray]] = [[] for _ in range(self.cfg["layers"])]
        logits = self._forward(ids, 0, cache)[-1]
        out: list[int] = []
        for _ in range(min(MAX_ANSWER, room)):
            nxt = int(np.argmax(logits))
            if nxt == STOI[END]:
                break
            out.append(nxt)
            logits = self._forward([nxt], len(ids) + len(out) - 1, cache)[-1]
        return decode(out)


@lru_cache(maxsize=2)
def load(name: str) -> MiniLLM:
    """Charge (une seule fois) mini_llm.npz ou mini_llm_non_entraine.npz."""
    return MiniLLM(WEIGHTS_DIR / f"{name}.npz")
