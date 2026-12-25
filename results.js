import { add } from "./passage.js";

const root = document.getElementById("report");
const r = await (await fetch("results.json")).json();
const percent = (x) => `${Math.round(x * 100)}%`;
const count = (x) => x.toLocaleString("en");
const cases = (share) => Math.round(share.value * share.n);

const { steps } = r.retrieval;
add(root, "h1").textContent = "What it gets right, and what it doesn't";
add(root, "p", "lead").textContent =
  `Every number here comes from a script in the project. The questions used to choose the search settings are ` +
  `kept apart from the ones reported here. After a first test with 60 questions, 129 new ones were added.`;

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
  const models = r.answers;
  const rows = (measure) => models.map((m) => ({ name: m.model, ...m[measure] }));
  section("Are the answers right?", [
    `The same ${models[0].right.n} questions, answered by ${models.length} open models of different size. ` +
    `Each got the same passages. ` +
    `An answer counts as right when it contains the key fact.`,
    `The last group is ${models[0].refused.n} other questions that the handbook does not answer, such as the wifi password of an office. ` +
    `The right reaction is to say so.`,
  ], (panel) => {
    dots(panel, "Right answer shown", rows("right"));
    dots(panel, "Wrong answer shown", rows("wrong"));
    dots(panel, "No answer shown", rows("silent"));
    dots(panel, "Declined, when the handbook has no answer", rows("refused"));
  });

  section("What should a failed check do?", [
    "The same answers, counted in three ways. The exact tests, for the quote and the numbers, take a sentence out. " +
    "The two judge models only mark it as not confirmed. That is what the app does.",
    "Before this test the judges could take sentences out as well. They removed many right answers and did not lower the number of wrong ones, " +
    "so that was changed. The change was chosen with these questions, so a new set would be the fairer test of it.",
    "A mark is a reason to open the source. The last rows show how often an answer was right with and without one.",
  ], (panel) => {
    for (const m of models) {
      const table = add(panel, "table", "counts");
      const head = add(table, "tr");
      for (const [i, name] of [m.model, "No check", "The app", "Judges remove"].entries()) add(head, "th", i ? "n" : "").textContent = name;
      for (const [name, measure] of [["Right", "right"], ["Wrong", "wrong"], ["No answer", "silent"]]) {
        const tr = add(table, "tr");
        add(tr, "td").textContent = name;
        for (const share of [m.unchecked[measure], m[measure], m.strict[measure]]) add(tr, "td", "n").textContent = cases(share);
      }
    }
    dots(panel, "Right, when nothing was marked", rows("rightWhenConfirmed"));
    dots(panel, "Right, when a sentence was marked", rows("rightWhenMarked"));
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
