# Grounded

Ask a company's documents a question. Every sentence of the answer comes with the exact words it rests on. A sentence with a made-up quote or number is taken out, and one that its source may not support is marked.

**[Try it in your browser](https://anshumann7773.github.io/grounded-rag/)** (recorded answers, and a live search that runs on your own computer)

![A question, its answer, and the passage it rests on with the exact words marked](docs/screenshot.png)

The documents are a real company's: [GitLab's public handbook](https://gitlab.com/gitlab-com/content-sites/handbook), 4,467 pages about pay, holidays, incidents, hiring, security and everything else.

## What it does

- **Hybrid search.** One search by meaning and one by keywords, merged by rank, then reread by a third model. People ask "I got hurt at work, who do I tell?", but they also ask about `severity::2`.
- **Cuts that respect the page.** A passage never crosses a heading it doesn't belong to, lists are cut between items, and a table that is split repeats its header.
- **Checked citations.** The model has to copy a quote for each sentence. The quote must be in the source word for word (only case, spacing and punctuation may differ), and every number in the sentence must be in the source, its heading or your question. Otherwise the sentence is removed. Two small models, separate from the writer, then judge whether the source says so. If they doubt it, the sentence is marked "not confirmed".
- **It can say no.** When the passages don't answer the question, there is no answer.
- **Access control inside the search.** A passage that a reader may not see is never found, so it can't leak into an answer.
- **Any day in the past.** Passages are closed, not overwritten, when a page changes. You can ask what the rule was in April.
- **Cheap updates.** A passage's id comes from its content. When the documents change, only the changed passages are computed again.
- **Any model.** Claude, OpenAI, or a small model on your own computer. Search and checks run on a normal CPU.

## How well it works

189 questions with a known answer, asked against 42,413 passages. None of them was used to choose a setting of the search.

| Search | Right passage first | Among the six used |
| --- | --- | --- |
| By meaning only | 47% | 78% |
| By keywords only | 56% | 84% |
| Both, merged by rank | 55% | 88% |
| Both, merged and reranked | **75%** | **93%** |

Then the whole system, with three open models in 4-bit versions. Each got the same passages:

| | Qwen3.5 4B | Qwen3.5 9B | Qwen3.6 35B |
| --- | --- | --- | --- |
| Right answer | **88%** | 83% | 82% |
| No answer | 5% | 15% | 17% |
| Wrong answer | 6% | 2% | **1%** |
| Declines when the handbook has no answer (60 other questions) | 97% | 98% | 98% |

**A larger model isn't simply better here.** It is more careful: the 35B model gave 2 wrong answers and the 4B model 12, but it also declined 32 times. In 23 of those cases the right passage was in front of it.

**The check does less than I expected.** Hardly any wrong answer has a made-up quote or number. The model copies a real sentence and misreads it, or takes one about another country. So removing sentences does not lower the number of wrong answers in this test. The two judge models used to remove sentences as well. That cost 15 to 20 right answers per model and did not lower the number of wrong ones, so now they only mark a sentence. A mark is a hint and no more: with the 4B model 83% of the marked answers were right, against 95% of the others. With the 35B model all 20 marked answers were right. What helps most is the quote itself, because a reader can compare it with the answer in seconds.

By itself, on 221 true sentences and 221 with one made-up mistake, the check keeps 94% of the true ones and catches 93% of the false ones. Comparing numbers alone would catch 21%. Real mistakes are harder than made-up ones.

With 189 questions, the 95% interval is 2 to 7 points to each side. The results page of the app shows it for every number, and lists what these tests don't cover. The change to the judges was made because of these same questions, so its effect should be tested again on new ones.

To measure again:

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
  C -->|judges doubt it| D[Shown, marked as not confirmed]
  C -->|quote or number not in the source| X[Taken out, with the reason]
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

## How it was made

I built this project with the help of an AI coding assistant.

## Licences

The code is under the [MIT licence](LICENSE). The handbook belongs to GitLab and is used under its MIT licence. It is downloaded when you set the project up and is not part of this repository. This project is not connected to GitLab. The fonts are Literata and Schibsted Grotesk, under the SIL Open Font License.
