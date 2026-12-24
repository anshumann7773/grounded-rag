// The same hybrid search as on the server, inside the browser: vectors, BM25,
// rank fusion and reranking. It follows grounded/bm25.py and grounded/search.py.

import { Tokenizer } from "./tokenizer.js";

const RRF_K = 60;

export class Engine {
  // `load(name)` returns a Response for a file of the index, `model(source)` runs an ONNX model.
  static async open(load, model, vocabulary) {
    const engine = new Engine();
    const bytes = async (name) =>
      new Uint8Array(await new Response((await load(name)).body.pipeThrough(new DecompressionStream("gzip"))).arrayBuffer());
    const json = async (name) => (await load(name)).json();
    const [index, keywords, postings, vectors] = await Promise.all([
      json("index.json"), json("keywords.json"), bytes("keywords.bin.gz"), bytes("vectors.bin.gz"),
    ]);
    Object.assign(engine, { index, load });
    engine.tokenizer = new Tokenizer(await vocabulary(index.embedder));
    [engine.embed, engine.rerank] = await Promise.all([model(index.embedder), model(index.reranker)]);
    engine.readKeywords(keywords, postings);
    engine.readVectors(new Int8Array(vectors.buffer));
    engine.groups = index.groups.flatMap(([group, size]) => Array(size).fill(group));
    engine.parts = new Map();
    return engine;
  }

  readKeywords({ ids, counts, stems, stopWords }, postings) {
    this.stems = new Map(Object.entries(stems));
    this.stopWords = new Set(stopWords);
    this.terms = new Map();
    let id = 0;
    let at = 0;
    ids.forEach((gap, i) => {
      id += gap;
      this.terms.set(id, { at, count: counts[i] });
      for (let n = 0; n < counts[i]; n++) {
        while (postings[at++] & 128);
        at++;
      }
    });
    this.postings = postings;
  }

  readVectors(vectors) {
    const size = this.index.dimensions;
    this.vectors = vectors;
    this.lengths = new Float32Array(vectors.length / size);
    for (let row = 0; row < this.lengths.length; row++) {
      let sum = 0;
      for (let i = row * size; i < (row + 1) * size; i++) sum += vectors[i] ** 2;
      this.lengths[row] = Math.sqrt(sum);
    }
  }

  async search(question, reader, { limit = 6, depth = 40, pool = 24 } = {}) {
    const milliseconds = {};
    let start = performance.now();
    const lap = (step) => {
      const now = performance.now();
      milliseconds[step] = Math.round(now - start);
      start = now;
    };
    const open = new Set(this.index.readers[reader]);
    const allowed = (row) => open.has(this.groups[row]);

    const query = await this.embedding(this.index.queryPrefix + question);
    lap("embed");
    const meaning = best(this.byMeaning(query), depth, allowed);
    const keywords = best(this.byKeywords(question), depth, allowed);
    const merged = fuse(meaning, keywords).slice(0, pool);
    lap("search");
    await Promise.all(merged.map(async (r) => Object.assign(r, await this.passage(r.row))));
    lap("fetch");
    for (const r of merged) r.score = await this.score(question, `${r.path.join(" > ")}\n\n${r.text}`);
    merged.sort((a, b) => b.score - a.score);
    lap("rerank");
    return {
      passages: merged.slice(0, limit).map(({ id, path, url, text, score }) => ({ id, path, url, text, score })),
      considered: merged.map((r) => ({
        id: r.id, heading: r.path.join(" > "), meaning: r.meaning, keywords: r.keywords, merged: r.merged,
      })),
      milliseconds,
    };
  }

  // The sentence or line of a passage that fits the question best.
  async quote(question, text) {
    let found = null;
    for (const match of text.matchAll(/[^\n]+?(?:[.!?](?=\s)|$)/gm)) {
      const line = match[0].trim();
      if (line.split(/\s+/).length < 4 || /^[|\s:-]+$/.test(line)) continue;
      const score = await this.score(question, line);
      const start = match.index + match[0].indexOf(line);
      if (!found || score > found.score) found = { score, span: [start, start + line.length] };
    }
    return found?.span ?? null;
  }

  async embedding(text) {
    const { data, dims } = await this.embed(this.tokenizer.single(text));
    return data.slice(0, dims.at(-1));
  }

  async score(question, text) {
    return (await this.rerank(this.tokenizer.pair(question, text))).data[0];
  }

  byMeaning(query) {
    const size = this.index.dimensions;
    const { vectors, lengths } = this;
    const scores = new Float32Array(lengths.length);
    for (let row = 0, at = 0; row < scores.length; row++) {
      let sum = 0;
      for (let i = 0; i < size; i++) sum += query[i] * vectors[at++];
      scores[row] = sum / lengths[row];
    }
    return scores;
  }

  byKeywords(question) {
    const { postings, index } = this;
    const scores = new Float32Array(index.passages);
    for (const term of new Set(this.words(question))) {
      const entry = this.terms.get(crc32(term));
      if (!entry) continue;
      const idf = Math.log(1 + (index.passages - entry.count + 0.5) / (entry.count + 0.5));
      for (let n = 0, at = entry.at, row = 0; n < entry.count; n++) {
        for (let shift = 0; ; shift += 7) {
          const byte = postings[at++];
          row += (byte & 127) << shift;
          if (byte < 128) break;
        }
        scores[row] += idf * postings[at++];
      }
    }
    return scores;
  }

  words(text) {
    const out = [];
    for (const [match] of text.toLowerCase().replace(/(\d),(?=\d{3})/g, "$1").matchAll(/[a-z0-9]+(?:(?:[./_+&'’-]|::)[a-z0-9]+)*/g)) {
      const word = match.replaceAll("’", "'").replace(/'s$/, "");
      const parts = word.match(/[a-z0-9]+/g);
      if (parts.length > 1) out.push(word);
      for (const p of parts) if (!this.stopWords.has(p) && (p.length > 1 || /\d/.test(p))) out.push(this.stems.get(p) ?? p);
    }
    return out;
  }

  async passage(row) {
    const { part } = this.index;
    const number = Math.floor(row / part);
    if (!this.parts.has(number)) this.parts.set(number, this.load(`passages/${number}.json`).then((r) => r.json()));
    const [id, path, url, text] = (await this.parts.get(number))[row % part];
    return { id, path, url, text };
  }
}

function best(scores, count, allowed) {
  const rows = [];
  for (let row = 0; row < scores.length; row++) if (scores[row] > 0 && allowed(row)) rows.push(row);
  return rows.sort((a, b) => scores[b] - scores[a]).slice(0, count);
}

function fuse(meaning, keywords) {
  const merged = new Map();
  meaning.forEach((row, i) => merged.set(row, { row, meaning: i + 1, keywords: null }));
  keywords.forEach((row, i) => {
    if (!merged.has(row)) merged.set(row, { row, meaning: null, keywords: null });
    merged.get(row).keywords = i + 1;
  });
  const score = (r) => (r.meaning ? 1 / (RRF_K + r.meaning) : 0) + (r.keywords ? 1 / (RRF_K + r.keywords) : 0);
  const ranked = [...merged.values()].sort((a, b) => score(b) - score(a));
  ranked.forEach((r, i) => (r.merged = i + 1));
  return ranked;
}

function crc32(text) {
  let crc = -1;
  for (const byte of new TextEncoder().encode(text)) {
    crc ^= byte;
    for (let bit = 0; bit < 8; bit++) crc = (crc >>> 1) ^ (crc & 1 ? 0xedb88320 : 0);
  }
  return ~crc >>> 0;
}
