"""The tier-3 LLM assist of design 5.3, and the retrieval pipeline it answers from.

settings  — conf/llm.yaml, its overrides and the hashes stamped on every run
corpus    — the taxonomy guide chunked, the training-window precedents sampled
index     — corpus → embeddings → pgvector, rebuilt by one command (`make index`)
retrieve  — question → top-k, refusing an index built under another config
prompts   — prompt files, rendered and hashed
client    — the OpenAI-compatible endpoint (vLLM locally, an API by config)
assist    — the query path: retrieve → prompt → LLM → a category and a reason
judge     — the LLM-as-judge for the reason, with its own versioned prompt
evalset   — builds the evaluation set from the Lab 2 model's abstained slice
evaluate  — runs one configuration over it and logs a tracked run
sweep     — one parameter, several values, one run each
"""
