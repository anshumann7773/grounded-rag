import { add } from "./passage.js";

const root = document.getElementById("report");
const r = await (await fetch("results.json")).json();
const percent = (x) => `${Math.round(x * 100)}%`;
const count = (x) => x.toLocaleString("en");
const cases = (share) => Math.round(share.value * share.n);

const { steps } = r.retrieval;
add(root, "h1").textContent = "What it gets right, and what it doesn't";
add(root, "p", "lead").textContent =
  `Every number here comes from a script in the project. The questions were written before the system was measured, ` +
  `and the ones used to choose settings are kept apart from the ones reported.`;

section("Does the search find the right passage?", [
  `${steps.meaning.top6.n} questions, each with one known sentence in the handbook that answers it, ` +
  `against ${count(r.retrieval.passages)} passages.`,
  "Searching by meaning understands questions asked in other words. Searching by keywords is better with names, labels and codes. " +
  "Merging the two lists and letting a third model read the best 24 beats either one.",
  "The grey bar is the 95% interval: with this many questions, small differences can be chance.",
], (panel) => {
  const names = { meaning: "By meaning", keywords: "By keywords", merged: "Both, merged", reranked: "Merged and reread" };
  const colors = { meaning: "var(--meaning)", keywords: "var(--keywords)" };
  for (const [key, title] of [["top1", "Right passage in first place"], ["top6", "Right passage among the six used"]]) {
    dots(panel, title, Object.entries(names).map(([step, name]) => ({ name, color: colors[step], ...steps[step][key] })));
  }
});

if (r.answers) {
  const a = r.answers;
  section("Are the answers right?", [
    `The same questions, answered by ${a.model}. An answer counts as right when it contains the key fact.`,
    `The check stopped ${cases(a.wrongUnchecked) - cases(a.wrong)} of ${cases(a.wrongUnchecked)} wrong answers and held back ` +
    `${cases(a.rightUnchecked) - cases(a.right)} right ones, so it pays off only where a wrong answer costs much more than a missing one. ` +
    `The app lists what was held back below the answer, with the reason.`,
    `The last group asks things the handbook does not say, such as the wifi password of an office. ` +
    `The right reaction is to say so.`,
  ], (panel) => {
    dots(panel, "Right answers", [{ name: "With the check", ...a.right }, { name: "Model alone", ...a.rightUnchecked }]);
    dots(panel, "Wrong answers shown", [{ name: "With the check", ...a.wrong }, { name: "Model alone", ...a.wrongUnchecked }]);
    dots(panel, "No answer shown", [{ name: "With the check", ...a.silent }, { name: "Model alone", ...a.silentUnchecked }]);
    dots(panel, "Declined, when the handbook has no answer", [
      { name: "With the check", ...a.refused },
      { name: "Model alone", ...a.refusedUnchecked },
    ]);
  });
}

section("Does the check catch false sentences?", [
  `${r.checks.kept.n} true sentences and ${r.checks.caught.n} false ones, each checked against the same passage. ` +
  "The false ones differ in a single detail: another number, name or condition.",
  "Each square is one sentence. Red ones were judged wrongly.",
  "Comparing numbers alone would catch only " + `${percent(r.checks.caughtBy.number / r.checks.caught.n)}` + " of the false ones. Two small models that read the passage do the rest.",
], (panel) => {
  tally(panel, `True sentences: ${percent(r.checks.kept.value)} kept`, r.checks.kept);
  tally(panel, `False sentences: ${percent(r.checks.caught.value)} caught`, r.checks.caught);
});

if (r.choices) {
  section("What was compared before choosing?", [
    "Each part was chosen on the separate set of questions, by the share that had the right passage among the six used.",
  ], (panel) => {
    for (const { title, rows } of r.choices) {
      const table = add(panel, "table");
      const head = add(table, "tr");
      add(head, "th").textContent = title;
      for (const name of ["First place", "Among six"]) add(head, "th", "n").textContent = name;
      for (const row of rows) {
        const tr = add(table, "tr");
        add(tr, "td").textContent = row.name;
        add(tr, "td", "n").textContent = percent(row.top1);
        add(tr, "td", "n").textContent = percent(row.top6);
      }
    }
  });
}

section("What these numbers don't show", [], (panel) => {
  panel.classList.remove("panel");
  const list = add(panel, "ul");
  for (const text of [
    "An AI model wrote the questions while looking at the pages. Real employees ask less clearly, so expect lower numbers in use.",
    "The false sentences are made up too. The mistakes of a real model can be easier or harder to spot.",
    "All questions are in English and ask for one fact. Questions that need several pages at once are not measured.",
    "The check compares a sentence with the handbook. If the handbook is wrong, the answer is too.",
  ]) add(list, "li").textContent = text;
});

function section(title, paragraphs, draw) {
  const box = add(root, "section");
  const text = add(box, "div");
  add(text, "h2").textContent = title;
  for (const p of paragraphs) add(text, "p", "soft").textContent = p;
  draw(add(box, "div", "panel"));
}

function dots(parent, title, rows) {
  const box = add(parent, "div", "dots");
  add(box, "h3").textContent = title;
  for (const { name, color, value, low, high, n } of rows) {
    add(box, "span").textContent = name;
    add(box, "span", "number").textContent = percent(value);
    const scale = add(box, "div", "scale");
    scale.title = `${Math.round(value * n)} of ${n} questions, 95% interval ${percent(low)} to ${percent(high)}`;
    const range = add(scale, "i");
    range.style.left = `${low * 100}%`;
    range.style.width = `${(high - low) * 100}%`;
    const dot = add(scale, "b");
    dot.style.left = `${value * 100}%`;
    if (color) dot.style.setProperty("--dot", color);
  }
  const axis = add(box, "div", "axis");
  for (const mark of ["0", "50%", "100%"]) add(axis, "span").textContent = mark;
}

function tally(parent, title, { value, n }) {
  const box = add(parent, "div", "tally");
  add(box, "h3").textContent = title;
  const squares = add(box, "div", "squares");
  squares.setAttribute("role", "img");
  const right = Math.round(value * n);
  squares.setAttribute("aria-label", `${right} of ${n} judged correctly`);
  for (let i = 0; i < n; i++) add(squares, "i", i < right ? "" : "bad");
}
