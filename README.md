# BioResearch Copilot

An MVP research assistant that combines **CellGemma** single-cell perturbation
predictions with literature retrieval from **Europe PMC**, answering questions
with cited sources.

> Status: Step 1 — project setup and TPU availability check.

## Scope (MVP)

In scope:
- CellGemma inference (TPU first, with a GPU fallback)
- Europe PMC retrieval + embedding-based vector store
- A research pipeline that grounds LLM answers in retrieved, cited papers
- A Streamlit front end

Deliberately out of scope for now: fine-tuning, user authentication,
Kubernetes, large-scale drug screening, multi-omics integration,
patient-specific recommendations, complex multi-agent orchestration.

## Layout

```
notebooks/   exploratory notebooks (CellGemma inference, TPU check, RAG)
src/models/      cellgemma.py, embeddings.py, llm.py
src/retrieval/   europe_pmc.py, vector_store.py
src/pipelines/   perturbation.py, research_pipeline.py
src/utils/       citations.py
app/         streamlit_app.py
data/        examples/ and predictions/ (large files are git-ignored)
benchmarks/  tests/  docs/
```

CellGemma inference lives in `src/models/` apart from the app so it can be
reused by later projects.

## Roadmap

1. **Setup** — repo skeleton, official CellGemma notebook, TPU diagnostic
2. CellGemma inference on TPU, verified cell by cell (GPU fallback kept)
3. Europe PMC retrieval + vector store
4. Research pipeline with citations
5. Streamlit app

## Resources

- CellGemma model card: https://gemma.ai/models/cellgemma/model-card/
- CellGemma on Hugging Face: https://huggingface.co/google/cellgemma-e4b
- CellGemma inference docs: https://gemma.ai/models/cellgemma/inference/
- Official inference notebook: https://colab.research.google.com/github/google-gemma/docs/blob/main/docs/notebooks/cellgemma-inference.ipynb
- TorchTPU: https://github.com/google-pytorch/torch_tpu
- EmbeddingGemma: https://gemma.ai/models/embeddinggemma/
- Europe PMC REST API: https://www.ebi.ac.uk/europepmc/webservices/restfulwebservice

## License

Apache License 2.0 — see [LICENSE](LICENSE). CellGemma model weights are
governed by their own terms on the model card, not by this license.
