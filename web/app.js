import { connect } from "./backend.js";
import { add, fill, passage } from "./passage.js";
import { trace } from "./trace.js";

const $ = (id) => document.getElementById(id);
const form = $("ask");
const EXAMPLES = [
  "How many days do I have to submit an expense report?",
  "What does the label severity::2 mean for a bug?",
  "I got hurt at work. How quickly do I have to tell the absence team?",
  "What is the wifi password in the San Francisco office?",
];
const PROBLEMS = {
  quote: "its quote is not in the source",
  number: "it has a number that is not in the source",
  support: "the source does not clearly say this",
};
// These two are facts, so they take a sentence out. The third is the opinion of two small models and only marks it.
const removed = (s) => s.problems.includes("quote") || s.problems.includes("number");

let backend, running, view;

start();

async function start() {
  try {
    backend = await connect();
  } catch {
    return notice("The handbook could not be loaded. Reload the page to try again.");
  }
  const { status, examples } = backend;
  options($("reader"), status.readers.map((r) => [r, r]));
  const days = status.days.map(iso).reverse();
  options($("on"), days.map((day, i) => [i ? day : "", i ? nice(day) : `latest (${nice(day)})`]));
  if (status.recorded) {
    notice(`These answers were recorded from the running system on ${nice(status.recordedOn)}. ${status.model} wrote them. ` +
      "Ask anything else, and this page searches the handbook itself, in your browser.");
  }
  if (!status.passages) notice("The index is still empty. Run python -m grounded sync, and then reload the page.");
  showExamples(examples ?? EXAMPLES.map((question) => ({ question })));

  form.addEventListener("submit", (e) => { e.preventDefault(); go(read()); });
  for (const name of ["reader", "on"]) $(name).addEventListener("change", () => $("question").value.trim() && go(read()));
  addEventListener("popstate", () => fromAddress());
  fromAddress();
}

const read = () => ({ question: $("question").value.trim(), reader: $("reader").value, on: $("on").value || null });

function fromAddress() {
  const p = new URLSearchParams(location.search);
  const first = backend.status.recorded ? backend.examples[0] : null;
  const question = p.get("q") ?? first?.question;
  $("reader").value = p.get("reader") ?? backend.status.readers[0];
  $("on").value = p.get("on") ?? "";
  for (const name of ["reader", "on"]) if ($(name).selectedIndex < 0) $(name).selectedIndex = 0; // Not in the list.
  $("question").value = question ?? "";
  if (question) go(read(), false);
  else {
    running?.abort();
    $("reply").hidden = $("sheet").hidden = $("trace").hidden = true;
    $("question").focus();
  }
}

async function go(body, remember = true) {
  running?.abort();
  const { signal } = (running = new AbortController());
  $("question").value = body.question;
  if (remember) {
    const p = new URLSearchParams({ q: body.question });
    if (body.reader !== backend.status.readers[0]) p.set("reader", body.reader);
    if (body.on) p.set("on", body.on);
    history.pushState(null, "", `?${p}`);
  }
  view = { found: null, sentences: [], removed: [], picked: null };
  $("reply").hidden = false;
  $("asked").textContent = body.question;
  $("sentences").replaceChildren();
  $("removed").hidden = $("sheet").hidden = $("trace").hidden = true;
  document.querySelectorAll("#examples a").forEach((a) => current(a, isCurrent(a.dataset, body)));
  if (backend.needsLoading?.(body)) return offerSearch();
  $("reply").classList.add("busy");
  state(`Searching ${backend.status.passages.toLocaleString("en")} passages`);

  try {
    for await (const [name, data] of backend.ask(body, signal)) {
      if (signal.aborted) return;
      if (name === "found") showFound(data);
      if (name === "sentence") showSentence(data);
      if (name === "excerpt") showExcerpt(data);
      if (name === "done") showDone(data);
      if (name === "failed") throw new Error(data.message);
    }
  } catch (error) {
    if (!signal.aborted) state(error.message, "error");
  } finally {
    if (!signal.aborted) $("reply").classList.remove("busy");
  }
}

// The public page asks before it downloads the search.
function offerSearch(problem = "") {
  state(`${problem}To look this up, the page has to load its search first: about 80 MB, kept in your browser for next time. `);
  const button = add($("state"), "button", "load");
  button.type = "button";
  button.textContent = "Load the search";
  button.addEventListener("click", async () => {
    $("reply").classList.add("busy");
    state("Loading the search");
    try {
      await backend.load((bytes) => state(`Loading the search, ${Math.round(bytes / 1e6)} MB so far`));
      go(read(), false);
    } catch (error) {
      $("reply").classList.remove("busy");
      console.warn(error);
      offerSearch("The search could not be loaded. Check your connection and try again. ");
    }
  });
}

function showExcerpt({ passage: index, quote_span: span }) {
  if (!view.found.passages.length) return state("No passage that this reader may see matches the question.");
  state("This passage fits best, with the closest words marked. It may not answer the question: this public page finds " +
    "and quotes, but it has no language model to write or check an answer. The other passages found are listed below.");
  sheet(index, span ? [{ start: span[0], end: span[1], kind: "quote" }] : [], true);
}

function showFound(found) {
  view.found = found;
  state(backend.ready && !backend.recording(read()) ? "Looking for the closest words" : "Writing the answer and checking each sentence");
  if (found.passages.length) {
    sheet(0, []);
    trace($("trace"), found, { total: backend.status.passages, pick: showSource });
    $("trace").hidden = false;
  }
}

function showSentence(s) {
  if (removed(s)) {
    view.removed.push(s);
    return showRemoved();
  }
  view.sentences.push(s);
  const index = view.sentences.length - 1;
  if (index) $("sentences").append(" ");
  const link = add($("sentences"), "a", "sentence");
  link.href = "#sheet";
  fill(link, s.text, 0, s.text.length, s.supported ? [] : s.doubted.map(([start, end]) => ({ start, end, kind: "doubt" })));
  link.addEventListener("click", (e) => { e.preventDefault(); showQuote(index, true); });
  if (!s.supported) add($("sentences"), "span", "unsure").textContent = " (not confirmed)";
  if (!index) showQuote(0);
}

function showRemoved() {
  const box = $("removed");
  box.replaceChildren();
  box.hidden = false;
  add(box, "h2").textContent = view.removed.length === 1 ? "One sentence was taken out" : `${view.removed.length} sentences were taken out`;
  for (const s of view.removed) {
    const p = add(box, "p");
    fill(add(p, "s"), s.text, 0, s.text.length, s.doubted.map(([start, end]) => ({ start, end, kind: "doubt" })));
    const why = s.problems.map((name) => PROBLEMS[name]).join(", and ");
    add(p, "span").textContent = `${why[0].toUpperCase()}${why.slice(1)}.`;
  }
}

function showDone({ milliseconds }) {
  const kept = view.sentences.length;
  if (kept) {
    const time = backend.status.recorded ? "" : ` Done in ${(milliseconds / 1000).toFixed(1)} seconds.`;
    const unsure = view.sentences.filter((s) => !s.supported).length;
    const which = ["This sentence was", "Both sentences were"][kept - 1] ?? `All ${kept} sentences were`;
    const doubt = unsure
      ? ` The check could not confirm ${kept === 1 ? "it" : unsure === kept ? "them" : unsure === 1 ? "one of them" : `${unsure} of them`}, ` +
        "so read the source before you rely on it."
      : "";
    state(`${which} checked against the source.${doubt} Select ${kept === 1 ? "it" : "one"} to see the words it rests on.${time}`);
    return;
  }
  if (view.removed.length) {
    $("sentences").textContent = "No answer passed the check.";
    state("The model wrote something, but its quote or a number in it is not in the source. The passage is shown below.");
    showSource(view.removed[0].passage);
    return;
  }
  $("sentences").textContent = "The handbook doesn't answer this.";
  state(view.found.passages.length
    ? "Nothing in the passages found answers the question, so there is no guess. The closest passage is shown for reference."
    : "No passage that this reader may see matches the question.");
  if (view.found.passages.length) showSource(0);
}

function showQuote(index, move = false) {
  const s = view.sentences[index];
  document.querySelectorAll(".sentence").forEach((n, i) => current(n, i === index));
  const [start, end] = s.quote_span;
  sheet(s.passage, [{ start, end, kind: "quote" }], move);
}

function showSource(index) {
  const quoted = view.sentences.findIndex((s) => s.passage === index);
  if (quoted >= 0) return showQuote(quoted, true);
  document.querySelectorAll(".sentence").forEach((n) => n.removeAttribute("aria-current"));
  sheet(index, [], view.sentences.length > 0);
}

function sheet(index, marks, move) {
  const source = view.found.passages[index];
  const node = $("sheet");
  node.replaceChildren();
  node.hidden = false;
  const path = add(node, "p", "path");
  path.textContent = source.path.slice(0, -1).join(" / ");
  add(node, "h2").textContent = source.path.at(-1);
  add(node, "div", "text").append(passage(source.text, marks));
  const end = add(node, "p", "open");
  if (source.since > backend.status.days[0]) {
    add(end, "span").textContent = `This wording first appears in the version of ${nice(iso(source.since))}. `;
  }
  const link = add(end, "a");
  link.href = source.url;
  link.target = "_blank";
  link.rel = "noopener";
  link.textContent = "Open this page of the handbook";
  document.querySelectorAll(".flow li").forEach((n, i) => current(n, i === index));

  const mark = node.querySelector("mark");
  node.scrollTop = 0;
  if (mark && mark.offsetTop > node.clientHeight * 0.6) node.scrollTop = mark.offsetTop - node.clientHeight / 3;
  if (move) {
    const stacked = matchMedia("(max-width: 900px)").matches;
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (stacked || node.getBoundingClientRect().top < 0) {
      (stacked && mark ? mark : node).scrollIntoView({ behavior: still ? "auto" : "smooth", block: stacked ? "center" : "start" });
    }
    node.focus({ preventScroll: true });
  }
}

function showExamples(list) {
  const box = $("examples");
  for (const { question, reader, on, label } of list) {
    const a = add(box, "a");
    const p = new URLSearchParams({ q: question });
    if (reader && reader !== backend.status.readers[0]) p.set("reader", reader);
    if (on) p.set("on", on);
    a.href = `?${p}`;
    Object.assign(a.dataset, { question, reader: reader ?? backend.status.readers[0], on: on ?? "" });
    a.textContent = label ?? question;
    a.addEventListener("click", (e) => {
      if (e.metaKey || e.ctrlKey) return;
      e.preventDefault();
      $("reader").value = reader ?? backend.status.readers[0];
      $("on").value = on ?? "";
      go({ question, reader: $("reader").value, on: on ?? null });
    });
  }
}

const isCurrent = (data, body) =>
  data.question === body.question && data.reader === body.reader && data.on === (body.on ?? "");

function current(node, on) {
  if (on) node.setAttribute("aria-current", "true");
  else node.removeAttribute("aria-current");
}

function options(select, list) {
  select.replaceChildren(...list.map(([value, text]) => new Option(text, value)));
}

function notice(text) {
  $("notice").textContent = text;
  $("notice").hidden = false;
}

function state(text, kind = "") {
  $("state").textContent = text;
  $("state").className = `state ${kind}`;
}

function iso(day) {
  return String(day).replace(/(\d{4})(\d\d)(\d\d)/, "$1-$2-$3");
}

function nice(day) {
  return new Date(`${day}T12:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}
