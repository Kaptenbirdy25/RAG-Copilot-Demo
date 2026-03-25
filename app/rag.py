# rag.py
# Production-ish RAG core: indexing + retrieval + answer-with-citations (validated JSON)
# Features:
# - Incremental indexing using SHA256 for each file
# - Deletes chunks for removed files
# - PDF extraction empty-page logging
# - Cached query embeddings + retries/backoff
# - Retrieval "no-evidence" threshold based on distance
# - Strict JSON citations contract + server-side validation + retry

from __future__ import annotations

import os
import re
import json
import time
import hashlib
import random
import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple
from functools import lru_cache

# -----------------------------
# Logging
# -----------------------------
logger = logging.getLogger("rag")
logger.setLevel(logging.INFO)
if not logger.handlers:
    logger.addHandler(logging.StreamHandler())

def log_event(event: str, **fields: Any) -> None:
    payload = {"event": event, "ts": time.time(), **fields}
    logger.info(json.dumps(payload, ensure_ascii=False))

# -----------------------------
# Dependencies
# -----------------------------
# pip install chromadb openai pypdf
import chromadb
from chromadb.config import Settings
from pypdf import PdfReader
from openai import OpenAI


# -----------------------------
# Manifest helpers (incremental indexing)
# -----------------------------
MANIFEST_NAME = "manifest.json"

def _manifest_path(persist_dir: str) -> str:
    return os.path.join(persist_dir, MANIFEST_NAME)

def _load_manifest(persist_dir: str) -> Dict[str, Any]:
    path = _manifest_path(persist_dir)
    if not os.path.exists(path):
        return {"version": 1, "files": {}}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        log_event("manifest_load_error", error=str(e))
        return {"version": 1, "files": {}}

def _save_manifest(persist_dir: str, manifest: Dict[str, Any]) -> None:
    os.makedirs(persist_dir, exist_ok=True)
    path = _manifest_path(persist_dir)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


# -----------------------------
# File reading
# -----------------------------
TEXT_EXT = {".txt", ".md", ".markdown"}

def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()

def read_pdf_text(path: str) -> str:
    reader = PdfReader(path)
    pages_text: List[str] = []
    empty_pages = 0

    for i, p in enumerate(reader.pages):
        t = p.extract_text() or ""
        if not t.strip():
            empty_pages += 1
        pages_text.append(t)

    if empty_pages > 0:
        log_event(
            "pdf_empty_pages",
            file=os.path.basename(path),
            empty_pages=empty_pages,
            total_pages=len(reader.pages),
        )

    return "\n".join(pages_text)

def read_text_file(path: str) -> str:
    # Robust-ish decoding
    with open(path, "rb") as f:
        b = f.read()
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("latin-1", errors="ignore")

def iter_documents(data_dir: str) -> List[Tuple[str, str, str]]:
    """
    Returns list of (rel_path, text, sha256)
    Only handles PDF + text/markdown.
    """
    docs: List[Tuple[str, str, str]] = []
    for root, _, files in os.walk(data_dir):
        for fn in files:
            ext = os.path.splitext(fn)[1].lower()
            full = os.path.join(root, fn)
            rel = os.path.relpath(full, data_dir)

            try:
                with open(full, "rb") as f:
                    b = f.read()
                file_sha = _sha256_bytes(b)

                if ext == ".pdf":
                    # Use original bytes read above to avoid re-read? We still need PdfReader which expects path.
                    text = read_pdf_text(full)
                elif ext in TEXT_EXT:
                    # reuse bytes
                    try:
                        text = b.decode("utf-8")
                    except UnicodeDecodeError:
                        text = b.decode("latin-1", errors="ignore")
                else:
                    continue

                if text and text.strip():
                    docs.append((rel, text, file_sha))
                else:
                    log_event("doc_empty_text", file=rel)

            except Exception as e:
                log_event("doc_read_error", file=rel, error=str(e))
                continue

    return docs


# -----------------------------
# Chunking
# -----------------------------
_ws_re = re.compile(r"\s+")

def normalize_text(t: str) -> str:
    t = t.replace("\x00", " ")
    t = _ws_re.sub(" ", t).strip()
    return t

def chunk_text(text: str, chunk_size: int = 900, overlap: int = 150) -> List[Dict[str, Any]]:
    """
    Char-based chunking with overlap. Keeps start/end char offsets for traceability.
    """
    text = text or ""
    text = text.strip()
    if not text:
        return []

    if overlap >= chunk_size:
        overlap = max(0, chunk_size // 4)

    chunks: List[Dict[str, Any]] = []
    n = len(text)
    start = 0
    idx = 0

    while start < n:
        end = min(n, start + chunk_size)
        chunk = text[start:end]
        chunk_norm = normalize_text(chunk)

        if chunk_norm:
            chunks.append(
                {
                    "chunk_index": idx,
                    "start_char": start,
                    "end_char": end,
                    "text": chunk_norm,
                }
            )
            idx += 1

        if end == n:
            break
        start = max(0, end - overlap)

    return chunks


# -----------------------------
# Chroma client/collection
# -----------------------------
COLLECTION_NAME = "rag_docs_v1"

def _chroma_client(persist_dir: str) -> chromadb.PersistentClient:
    os.makedirs(persist_dir, exist_ok=True)
    return chromadb.PersistentClient(
        path=persist_dir,
        settings=Settings(anonymized_telemetry=False),
    )

def _collection(client: chromadb.PersistentClient) -> chromadb.api.models.Collection.Collection:
    # cosine is common; chroma distances for cosine are typically smaller=better.
    return client.get_or_create_collection(name=COLLECTION_NAME, metadata={"hnsw:space": "cosine"})


# -----------------------------
# OpenAI helpers (retries + cache)
# -----------------------------
def _openai_client() -> OpenAI:
    return OpenAI()

def _retry_sleep(attempt: int) -> None:
    base = min(8.0, 0.5 * (2 ** attempt))
    time.sleep(base + random.random() * 0.2)

@lru_cache(maxsize=4096)
def embed_query_cached(text: str, embed_model: str) -> Tuple[float, ...]:
    """
    Fix E: cache query embeddings in-memory.
    Return tuple (hashable).
    """
    client = _openai_client()
    for attempt in range(4):
        try:
            resp = client.embeddings.create(model=embed_model, input=text)
            vec = resp.data[0].embedding
            return tuple(vec)
        except Exception as e:
            log_event("embed_query_retry", attempt=attempt, error=str(e))
            _retry_sleep(attempt)
    raise RuntimeError("Failed to embed query after retries")

def embed_texts(texts: List[str], embed_model: str) -> List[List[float]]:
    """
    Batch embeddings for indexing. Includes retries.
    """
    client = _openai_client()
    for attempt in range(4):
        try:
            resp = client.embeddings.create(model=embed_model, input=texts)
            return [d.embedding for d in resp.data]
        except Exception as e:
            log_event("embed_batch_retry", attempt=attempt, error=str(e))
            _retry_sleep(attempt)
    raise RuntimeError("Failed to embed batch after retries")

def chat_complete(model: str, system: str, user: str) -> str:
    client = _openai_client()
    for attempt in range(4):
        try:
            resp = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                temperature=0.2,
            )
            return (resp.choices[0].message.content or "").strip()
        except Exception as e:
            log_event("chat_retry", attempt=attempt, error=str(e))
            _retry_sleep(attempt)
    raise RuntimeError("Chat failed after retries")


# -----------------------------
# Indexing
# -----------------------------
def _doc_chunk_id(rel_path: str, file_sha: str, chunk_index: int) -> str:
    # Unique per version of file content (sha), ensures reindex is clean
    # while allowing deletes per "source".
    return f"{rel_path}::{file_sha}::{chunk_index}"

def _delete_by_source(coll, source_rel_path: str) -> int:
    """
    Delete all chunks matching source=source_rel_path.
    Returns how many were deleted (best-effort).
    """
    # Chroma delete supports where filter.
    # We'll try delete and then return unknown count; to be safe, query first for count.
    try:
        # Get ids first
        res = coll.get(where={"source": source_rel_path})
        ids = res.get("ids", []) or []
        if ids:
            coll.delete(ids=ids)
        return len(ids)
    except Exception as e:
        log_event("delete_by_source_error", source=source_rel_path, error=str(e))
        return 0

def build_index(
    data_dir: str,
    persist_dir: str,
    chunk_size: int = 900,
    overlap: int = 150,
    embed_model: str = "text-embedding-3-small",
    batch_size: int = 64,
) -> Dict[str, Any]:
    """
    Ingest docs from data_dir, chunk + embed, store in Chroma.
    Uses manifest.json to skip unchanged files.
    """
    t0 = time.time()
    os.makedirs(persist_dir, exist_ok=True)

    manifest = _load_manifest(persist_dir)
    prev_files: Dict[str, Any] = manifest.get("files", {})

    docs = iter_documents(data_dir)
    current_files = {rel: sha for (rel, _txt, sha) in docs}

    client = _chroma_client(persist_dir)
    coll = _collection(client)

    files_total = len(docs)
    files_indexed = 0
    files_skipped = 0
    files_removed = 0
    chunks_added = 0
    chunks_deleted = 0

    # Remove files that no longer exist
    removed = sorted(set(prev_files.keys()) - set(current_files.keys()))
    for rel in removed:
        deleted = _delete_by_source(coll, rel)
        chunks_deleted += deleted
        prev_files.pop(rel, None)
        files_removed += 1

    # Index new/changed
    for rel, text, sha in docs:
        prev = prev_files.get(rel)
        if prev and prev.get("sha256") == sha:
            files_skipped += 1
            continue

        # If changed, delete old chunks for that source first
        deleted = _delete_by_source(coll, rel)
        chunks_deleted += deleted

        chunks = chunk_text(text, chunk_size=chunk_size, overlap=overlap)
        if not chunks:
            prev_files[rel] = {"sha256": sha, "chunks": 0, "updated_at": time.time()}
            files_indexed += 1
            continue

        # Prepare batches
        texts = [c["text"] for c in chunks]
        metadatas = []
        ids = []

        for c in chunks:
            metadatas.append(
                {
                    "source": rel,
                    "file_sha": sha,
                    "chunk_index": int(c["chunk_index"]),
                    "start_char": int(c["start_char"]),
                    "end_char": int(c["end_char"]),
                }
            )
            ids.append(_doc_chunk_id(rel, sha, int(c["chunk_index"])))

        # Embed + add in batches
        for i in range(0, len(texts), batch_size):
            batch_texts = texts[i : i + batch_size]
            batch_metas = metadatas[i : i + batch_size]
            batch_ids = ids[i : i + batch_size]
            batch_emb = embed_texts(batch_texts, embed_model=embed_model)
            coll.add(
                ids=batch_ids,
                documents=batch_texts,
                metadatas=batch_metas,
                embeddings=batch_emb,
            )
            chunks_added += len(batch_texts)

        prev_files[rel] = {"sha256": sha, "chunks": len(chunks), "updated_at": time.time()}
        files_indexed += 1

    # Save manifest
    manifest["files"] = prev_files
    manifest["last_index"] = time.time()
    manifest["embed_model"] = embed_model
    manifest["chunk_size"] = chunk_size
    manifest["overlap"] = overlap
    _save_manifest(persist_dir, manifest)

    latency_ms = int((time.time() - t0) * 1000)
    stats = {
        "files_total": files_total,
        "files_indexed": files_indexed,
        "files_skipped": files_skipped,
        "files_removed": files_removed,
        "chunks_added": chunks_added,
        "chunks_deleted": chunks_deleted,
        "latency_ms": latency_ms,
        "collection": COLLECTION_NAME,
    }
    log_event("index_stats", **stats)
    return stats


# -----------------------------
# Retrieval
# -----------------------------
def retrieve(
    persist_dir: str,
    query: str,
    k: int = 5,
    embed_model: str = "text-embedding-3-small",
) -> List[Dict[str, Any]]:
    """
    Returns list of contexts:
      {text, source, distance, chunk_index, start_char, end_char}
    """
    if not query or not query.strip():
        return []

    client = _chroma_client(persist_dir)
    coll = _collection(client)

    q_in = query.strip()

    # LLM query rewrite (helps with typos/synonyms/multilingual)
    try:
        q_rewritten = rewrite_query_cached(q_in, model=REWRITE_MODEL_DEFAULT)
        q_for_embed = q_rewritten if q_rewritten else q_in
    except Exception as e:
        log_event("query_rewrite_fail", error=str(e))
        q_for_embed = q_in

    qvec = list(embed_query_cached(q_for_embed, embed_model))
    n_results = max(k, 10)
    res = coll.query(
        query_embeddings=[qvec],
        n_results=n_results,
        include=["documents", "metadatas", "distances"],
    )

    docs = (res.get("documents") or [[]])[0]
    metas = (res.get("metadatas") or [[]])[0]
    dists = (res.get("distances") or [[]])[0]

    contexts: List[Dict[str, Any]] = []
    for doc, meta, dist in zip(docs, metas, dists):
        if not doc or not meta:
            continue
        contexts.append(
            {
                "text": doc,
                "source": meta.get("source", "unknown"),
                "distance": float(dist),
                "chunk_index": meta.get("chunk_index"),
                "start_char": meta.get("start_char"),
                "end_char": meta.get("end_char"),
            }
        )

    # Useful debug logging
    if contexts:
        best = min(float(c["distance"]) for c in contexts)
    else:
        best = None
    log_event("retrieve", k=k, results=len(contexts), best_distance=best)

    return contexts


# -----------------------------
# Guardrail (Fix B + point 3.1)
# -----------------------------
def should_fallback_no_evidence(contexts: List[Dict[str, Any]], max_distance: float) -> bool:
    if not contexts:
        return True
    dists = [float(c.get("distance", 999)) for c in contexts]
    best = min(dists) if dists else 999
    # cosine distance: lower is better; if best > threshold -> weak evidence
    return best > max_distance


# -----------------------------
# Answer + validated JSON citations (Fix C + point 3.2)
# -----------------------------
def _build_json_prompt(question: str, contexts: List[Dict[str, Any]]) -> Tuple[str, str]:
    sources_block: List[str] = []
    for i, c in enumerate(contexts, start=1):
        src = c.get("source", "unknown")
        loc = f"chunk={c.get('chunk_index')} chars={c.get('start_char')}-{c.get('end_char')}"
        txt = (c.get("text") or "").strip()
        sources_block.append(f"SOURCE {i}\nFILE: {src}\nLOC: {loc}\nTEXT:\n{txt}\n")

    system = (
        "You are a careful assistant. You MUST only use the provided SOURCES.\n"
        "Answer in the SAME language as the QUESTION.\n"
        "If the QUESTION is in German, answer in German. If in Swedish, answer in Swedish, etc.\n"
        "Return STRICT JSON only, no markdown, no extra text.\n"
        'Schema: {"answer": string, "used_sources": [int, ...]}\n'
        "used_sources must contain the SOURCE numbers you actually relied on.\n"
        "You may translate the meaning of the SOURCES, but do not add facts not present in SOURCES.\n"
        "If there is not enough evidence in sources, answer must be a short sentence in the SAME language as the QUESTION meaning: "
        "'I cannot find support in the sources to answer.' and used_sources=[]\n"
    )

    user = f"QUESTION:\n{question}\n\nSOURCES:\n\n" + "\n".join(sources_block)
    return system, user


# -----------------------------
# Query rewrite (Fix 2 - LLM-based)
# -----------------------------
REWRITE_MODEL_DEFAULT = os.getenv("RAG_REWRITE_MODEL", "gpt-4o-mini")

@lru_cache(maxsize=2048)
def rewrite_query_cached(question: str, model: str = REWRITE_MODEL_DEFAULT) -> str:
    """
    Uses an LLM to rewrite the query for better retrieval:
    - fixes typos
    - expands abbreviations
    - adds domain keywords (policy/support/refunds/SLA/PII) when implied
    - preserves the user's language
    Returns a single rewritten query string.
    Cached in-memory.
    """
    q = (question or "").strip()
    if not q:
        return ""

    system = (
        "You rewrite user questions into a search-friendly query for semantic retrieval.\n"
        "Return STRICT JSON only (no markdown, no code fences).\n"
        "Rules:\n"
        "- Keep the SAME language as the input question.\n"
        "- Correct typos/spelling.\n"
        "- Expand short/underspecified questions by adding 3-8 relevant keywords.\n"
        "- Do NOT add facts. Only add likely intent keywords.\n"
        "- Output schema: {\"rewritten_query\": string}\n"
    )

    user = f"INPUT QUESTION:\n{q}"

    raw = chat_complete(model=model, system=system, user=user)

    # tolerate accidental code fences
    raw2 = raw.strip()
    if raw2.startswith("```"):
        raw2 = raw2.strip("`")
        # try to extract JSON object inside
        start = raw2.find("{")
        end = raw2.rfind("}")
        if start != -1 and end != -1 and end > start:
            raw2 = raw2[start : end + 1]

    obj = json.loads(raw2)
    rq = obj.get("rewritten_query")
    if not isinstance(rq, str) or not rq.strip():
        raise ValueError("rewrite_query: missing rewritten_query")

    # Keep it bounded
    rq = rq.strip()
    if len(rq) > 400:
        rq = rq[:400].strip()

    return rq


def _parse_and_validate_json(raw: str, max_source: int) -> Tuple[str, List[int]]:
    obj = json.loads(raw)
    if not isinstance(obj, dict):
        raise ValueError("JSON is not an object")

    ans = obj.get("answer")
    used = obj.get("used_sources", [])

    if not isinstance(ans, str):
        raise ValueError("answer must be a string")
    if not isinstance(used, list) or any(not isinstance(x, int) for x in used):
        raise ValueError("used_sources must be a list[int]")

    if any(x < 1 or x > max_source for x in used):
        raise ValueError("used_sources contains out-of-range indices")

    # dedupe preserve order
    seen = set()
    used2: List[int] = []
    for x in used:
        if x not in seen:
            used2.append(x)
            seen.add(x)

    return ans.strip(), used2

def answer_with_citations(
    question: str,
    contexts: List[Dict[str, Any]],
    model: str = "gpt-4o-mini",
    max_distance: float = 0.35,
) -> Tuple[str, List[int]]:
    """
    Returns (answer, used_sources_indices)
    used_sources_indices are 1-based indices referring to the order of `contexts`.
    """
    # Fix B + point 3.1: fallback not only when empty, but also when weak retrieval
    if should_fallback_no_evidence(contexts, max_distance=max_distance):
        return "I cannot find support in the sources to answer the question.", []

    system, user = _build_json_prompt(question, contexts)

    raw = chat_complete(model=model, system=system, user=user)
    try:
        ans, used = _parse_and_validate_json(raw, max_source=len(contexts))
        return ans, used
    except Exception as e:
        log_event("json_parse_fail", error=str(e), raw_preview=raw[:250])

    # Retry once with stricter instruction
    system2 = system + "\nIf you output anything other than valid JSON, you have failed."
    raw2 = chat_complete(model=model, system=system2, user=user)
    ans2, used2 = _parse_and_validate_json(raw2, max_source=len(contexts))
    return ans2, used2
