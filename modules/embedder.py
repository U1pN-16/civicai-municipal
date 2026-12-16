"""bge-m3 embeddings using transformers directly (no sentence-transformers needed).

bge-m3 dense embedding = last hidden state of the first token ([CLS]),
L2-normalised. This gives the same vectors that sentence-transformers produced,
so an index built earlier stays valid.
"""
import numpy as np
import torch
from transformers import AutoModel, AutoTokenizer


class Embedder:
    def __init__(self, name="BAAI/bge-m3", max_length=1024):
        self.tokenizer = AutoTokenizer.from_pretrained(name)
        self.model = AutoModel.from_pretrained(name).eval()
        self.max_length = max_length

    @torch.no_grad()
    def encode(self, texts, batch_size=8, normalize_embeddings=True, show_progress_bar=False):
        if isinstance(texts, str):
            texts = [texts]
        out = []
        for i in range(0, len(texts), batch_size):
            batch = texts[i:i + batch_size]
            enc = self.tokenizer(batch, padding=True, truncation=True,
                                 max_length=self.max_length, return_tensors="pt")
            cls = self.model(**enc).last_hidden_state[:, 0]
            if normalize_embeddings:
                cls = torch.nn.functional.normalize(cls, p=2, dim=1)
            out.append(cls.cpu().numpy())
            if show_progress_bar:
                print(f"  encoded {min(i + batch_size, len(texts))}/{len(texts)}", flush=True)
        return np.vstack(out).astype("float32")
