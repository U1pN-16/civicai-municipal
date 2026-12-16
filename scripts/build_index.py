"""Build the embedding index for the business-license assistant.

Run once, and again whenever data/ycdc_obls_rag.csv changes:
    python scripts/build_index.py

Creates:
    data/business_embeddings.npy   (one vector per chunk)
    data/business_chunks.json      (chunk texts + which embedding model was used)
"""
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from modules.embedder import Embedder  # noqa: E402
CSV = ROOT / "data" / "ycdc_obls_rag.csv"
EMB_OUT = ROOT / "data" / "business_embeddings.npy"
META_OUT = ROOT / "data" / "business_chunks.json"

MODEL_NAME = os.environ.get("EMBED_MODEL", "BAAI/bge-m3")


def clean(text) -> str:
    text = unicodedata.normalize("NFC", str(text))
    text = re.sub(r"[\u200b\u200c\u200d\ufeff]", "", text)  # zero-width chars
    return re.sub(r"\s+", " ", text).strip()


def passage_prefix(model_name: str) -> str:
    # e5 models need "passage: " / "query: " prefixes; bge-m3 does not.
    return "passage: " if "e5" in model_name.lower() else ""


def main():
    df = pd.read_csv(CSV).fillna("")
    n0 = len(df)

    # fix the one mistyped URL
    df["source_url"] = df["source_url"].str.replace(
        "obls.ycdc.mmgov./", "obls.ycdc.gov.mm/", regex=False)

    # drop duplicated content, preferring rows whose id is not a "_dup_" copy
    df["_is_dup"] = df["id"].str.contains("_dup_")
    df = df.sort_values("_is_dup").drop_duplicates("content", keep="first")
    df = df.sort_values("id").reset_index(drop=True)

    for col in ["category", "service_name", "section", "content"]:
        df[col] = df[col].map(clean)

    # service_name + section help match questions like "ကိုယ်ပိုင်ကျောင်း ဖွင့်ချင်တယ်"
    prefix = passage_prefix(MODEL_NAME)
    texts = [prefix + f"{r.service_name}။ {r.section}။ {r.content}"
             for r in df.itertuples()]

    print(f"Loading embedding model {MODEL_NAME} (first run downloads ~2 GB)...")
    model = Embedder(MODEL_NAME)

    emb = model.encode(texts, batch_size=8, normalize_embeddings=True,
                       show_progress_bar=True)
    np.save(EMB_OUT, emb.astype("float32"))

    records = df[["id", "category", "service_name", "section",
                  "source_url", "content"]].to_dict("records")
    META_OUT.write_text(
        json.dumps({"model": MODEL_NAME, "records": records}, ensure_ascii=False),
        encoding="utf-8")
    print(f"{n0} rows -> {len(records)} chunks, vectors {emb.shape} saved to data/")


if __name__ == "__main__":
    main()
