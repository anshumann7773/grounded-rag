// Where answers come from: the server when there is one. The public page has none
// (tools/build_site.sh marks it with data-recorded), so it shows answers recorded from it, and searches for any other question itself.

export async function connect() {
  if (!("recorded" in document.documentElement.dataset)) return new Live(await (await fetch("api/status")).json());
  const recorded = await (await fetch("demo/index.json")).json();
  return new Recorded(recorded);
}

class Live {
  constructor(status) {
    this.status = status;
    this.examples = null;
  }

  async *ask(body, signal) {
    const response = await fetch("api/ask", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal,
    });
    if (!response.ok) throw new Error(`The server answered with error ${response.status}.`);
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let text = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) return;
      text += value;
      const parts = text.split("\n\n");
      text = parts.pop();
      for (const part of parts) {
        const [, name, data] = /^event: (\w+)\ndata: (.*)$/s.exec(part);
        yield [name, JSON.parse(data)];
      }
    }
  }
}

class Recorded {
  constructor({ status, answers }) {
    this.status = { ...status, recorded: true };
    this.examples = answers;
    this.waiting = new Map();
  }

  recording(body) {
    const same = (a) => a.question === body.question && a.reader === body.reader && (a.on ?? null) === (body.on ?? null);
    return this.examples.find(same);
  }

  // True when a question needs the search in the browser, which has to be loaded first. It has only the latest version,
  // so a question about an older day goes straight to ask(), which says so.
  needsLoading(body) {
    return !body.on && !this.recording(body) && !this.ready;
  }

  async load(progress) {
    this.worker ??= new Worker(new URL("live/worker.js", import.meta.url), { type: "module" });
    this.worker.onmessage = ({ data }) => {
      if (data.progress) return this.ready || progress(data.progress);
      const call = this.waiting.get(data.id);
      if (data.error) call.fail(new Error(data.error));
      else if (data.partial) call.partial(data.partial);
      else call.done(data.result);
      if (!data.partial) this.waiting.delete(data.id);
    };
    this.worker.onerror = () => {
      for (const call of this.waiting.values()) call.fail(new Error("This browser can't run the search."));
      this.waiting.clear();
      this.worker = null;
    };
    await this.call({ task: "open" });
    this.ready = true;
  }

  call(message, partial) {
    const id = crypto.randomUUID();
    return new Promise((done, fail) => {
      this.waiting.set(id, { done, fail, partial });
      this.worker.postMessage({ id, ...message });
    });
  }

  async *ask(body, signal) {
    const recording = this.recording(body);
    if (recording) {
      yield* await (await fetch(`demo/${recording.file}`, { signal })).json();
      return;
    }
    if (body.on) throw new Error("This public page can only search the latest version of the handbook. Choose \"latest\" above, or run the app yourself for older ones.");
    let quote;
    const found = await new Promise((done, fail) => {
      quote = this.call({ task: "search", question: body.question, reader: body.reader }, done);
      quote.catch(fail);
    });
    yield ["found", found];
    yield ["excerpt", { passage: 0, quote_span: await quote }];
  }
}
