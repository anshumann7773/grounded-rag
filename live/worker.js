// Runs the search away from the page, so that the page never freezes.

import * as ort from "./ort/ort.wasm.min.mjs";
import { Engine } from "./engine.js";

ort.env.wasm.wasmPaths = new URL("./ort/", import.meta.url).href;
ort.env.wasm.numThreads = 1;

let engine;
const sizes = new Map();

onmessage = async ({ data }) => {
  const { id, task, ...input } = data;
  try {
    if (task === "open") {
      engine ??= Engine.open((name) => get(new URL(`data/${name}`, import.meta.url)), model, vocabulary);
      const { index } = await engine;
      postMessage({ id, result: { passages: index.passages } });
    } else {
      const live = await engine;
      const found = await live.search(input.question, input.reader);
      postMessage({ id, partial: found });
      const quote = found.passages.length ? await live.quote(input.question, found.passages[0].text) : null;
      postMessage({ id, result: quote });
    }
  } catch (error) {
    engine = task === "open" ? undefined : engine;
    postMessage({ id, error: error.message });
  }
};

const address = ({ repo, revision }, file) => `https://huggingface.co/${repo}/resolve/${revision}/${file}`;

async function vocabulary(source) {
  return (await (await get(address(source, "tokenizer.json"))).json()).model.vocab;
}

async function model(source) {
  const bytes = await (await get(address(source, source.file))).arrayBuffer();
  const session = await ort.InferenceSession.create(bytes, { executionProviders: ["wasm"] });
  return async ({ ids, types }) => {
    const row = (values) => new ort.Tensor("int64", BigInt64Array.from(values, BigInt), [1, values.length]);
    const inputs = { input_ids: row(ids), attention_mask: row(ids.map(() => 1)), token_type_ids: row(types) };
    const outputs = await session.run(Object.fromEntries(session.inputNames.map((name) => [name, inputs[name]])));
    return outputs[session.outputNames[0]];
  };
}

// Fetch a file, keep it for the next visit, and report how much has arrived.
async function get(url) {
  const cache = await caches.open("grounded-live-1").catch(() => null);
  const key = String(url);
  const kept = await cache?.match(key);
  if (kept) return kept;
  const response = await fetch(url);
  if (!response.ok) throw new Error(`Could not load ${key.split("/").at(-1)} (error ${response.status}).`);
  const parts = [];
  let size = 0;
  const reader = response.body.getReader();
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    parts.push(value);
    sizes.set(key, (size += value.length));
    postMessage({ progress: [...sizes.values()].reduce((a, b) => a + b, 0) });
  }
  const whole = new Blob(parts);
  await cache?.put(key, new Response(whole)).catch(() => {});
  return new Response(whole);
}
