# Grounded

Ask a company's documents a question. Every sentence of the answer comes with the exact words it rests on, and a sentence that its source doesn't support is taken out before anyone relies on it.

**[Try it in your browser](https://anshumann7773.github.io/grounded-rag/)** (recorded answers, and a live search that runs on your own computer)

![A question, its answer, and the passage it rests on with the exact words marked](docs/screenshot.png)

The documents are a real company's: [GitLab's public handbook](https://gitlab.com/gitlab-com/content-sites/handbook), 4,467 pages about pay, holidays, incidents, hiring, security and everything else.

## What it does

- **Hybrid search.** One search by meaning and one by keywords, merged by rank, then reread by a third model. People ask "I got hurt at work, who do I tell?", but they also ask about `severity::2`.
- **Cuts that respect the page.** A passage never crosses a heading it doesn't belong to, lists are cut between items, and a table that is split repeats its header.
- **Checked citations.** The model has to copy a quote for each sentence. Then three tests run: the quote must be in the source word for word (only case, spacing and punctuation may differ), every number in the sentence must be in the source, its heading or your question, and two small models, separate from the writer, must agree that the source says so.
- **It can say no.** When the passages don't answer the question, there is no answer.
- **Access control inside the search.** A passage that a reader may not see is never found, so it can't leak into an answer.
- **Any day in the past.** Passages are closed, not overwritten, when a page changes. You can ask what the rule was in April.
- **Cheap updates.** A passage's id comes from its content. When the documents change, only the changed passages are computed again.
- **Any model.** Claude, OpenAI, or a small model on your own computer. Search and checks run on a normal CPU.

## How well it works

60 questions with a known answer, asked against 42,413 passages. None of them was used to choose a setting.

| Search | Right passage first | Among the six used |
| --- | --- | --- |
| By meaning only | 48% | 78% |
| By keywords only | 50% | 78% |
| Both, merged by rank | 52% | 83% |
| Both, merged and reranked | **77%** | **90%** |

Then the whole system, with a small model (Qwen3.5 4B) that runs on a laptop:

| | With the check | Without it |
| --- | --- | --- |
| Right answer | **70%** | 83% |
| No answer shown | 25% | 8% |
| Wrong answer shown | **5%** | 8% |
| Declines when the handbook has no answer (20 other questions) | 95% | 95% |

Does the check pay off? In this test it stopped 2 of 5 wrong answers and held back 8 right ones. That pays off only where a wrong answer costs much more than a missing one. Five wrong answers are too few to say more. What is held back isn't lost: the app lists it under the answer, with the reason. A larger model has not been measured.

The citation check was also tried by itself, on 92 true sentences and 92 with one wrong detail. It kept 95% of the true ones and caught 92% of the false ones. Comparing numbers alone would have caught 27%.

With 60 questions, the 95% interval is about 8 to 14 points to each side. The results page of the app shows it for every number, and lists what these tests don't cover. To measure again:

```bash
python eval/retrieval.py                              # search
python eval/checks.py data/handbook/2026-12-23        # citation check
python eval/answers.py                                # whole answers, needs a language model
```

## Run it

You need Docker, and either [Ollama](https://ollama.com) or an API key.

```bash
git clone https://github.com/anshumann7773/grounded-rag && cd grounded-rag
ollama pull qwen3.5:4b                 # or: export ANTHROPIC_API_KEY=... / OPENAI_API_KEY=... with GROUNDED_LLM=openai
docker compose up -d
docker compose exec app python -m grounded sync 2026-12-23
```

Then open http://localhost:8000. The first sync downloads the handbook, vectors that were computed before, and the small models for search and checking (about 600 MB), so it takes minutes, not an hour. If a download fails, run the same command again.

On a MacBook Air (M2) an answer from the local model takes about 20 seconds. Use a computer with 16 GB of memory for that. With 8 GB it works, but everything else slows down. With an API key, 8 GB is enough.

To ask about earlier versions too, index them oldest first:

```bash
docker compose exec app python -m grounded sync 2026-01-01 2026-04-01 2026-07-01 2026-10-01 2026-12-23
```

Without Docker for the app itself:

```bash
docker compose up -d qdrant
pip install -e ".[dev]"
python -m grounded sync 2026-12-23
python -m grounded ask "How long is maternity leave in France for twins?"
python -m grounded serve
```

## How a question is answered

```mermaid
flowchart LR
  Q[Question] --> M[By meaning<br>40 passages]
  Q --> K[By keywords<br>40 passages]
  M --> F[Merge by rank<br>best 24]
  K --> F
  F --> R[Reranker<br>best 6]
  R --> L[Language model<br>quote, then sentence]
  L --> C{Checks}
  C -->|pass| A[Shown with its source]
  C -->|fail| X[Taken out, with the reason]
```

| Part | File |
| --- | --- |
| Markdown pages to clean text | [`grounded/pages.py`](grounded/pages.py) |
| Text to passages | [`grounded/chunks.py`](grounded/chunks.py) |
| Keyword vectors (BM25) | [`grounded/bm25.py`](grounded/bm25.py) |
| Embeddings and reranker | [`grounded/models.py`](grounded/models.py) |
| Index with access and dates, in Qdrant | [`grounded/store.py`](grounded/store.py) |
| Merging and reranking | [`grounded/search.py`](grounded/search.py) |
| Prompt, streaming, citations | [`grounded/answer.py`](grounded/answer.py) |
| The three checks | [`grounded/checks.py`](grounded/checks.py) |
| Claude, OpenAI, local models | [`grounded/llm.py`](grounded/llm.py) |
| Updating the index | [`grounded/ingest.py`](grounded/ingest.py) |
| Web server and page | [`grounded/api.py`](grounded/api.py), [`web/`](web) |

[docs/decisions.md](docs/decisions.md) explains why each part is the way it is.

## Tests

```bash
pytest
```

The tests replace the models with small stand-ins, so they need no downloads and finish in a second.

## Licences

The code is under the [MIT licence](LICENSE). The handbook belongs to GitLab and is used under its MIT licence. It is downloaded when you set the project up and is not part of this repository. This project is not connected to GitLab. The fonts are Literata and Schibsted Grotesk, under the SIL Open Font License.
