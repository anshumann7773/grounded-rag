// "How it was found": two ranked lists flow into the passages that were used.

import { add } from "./passage.js";

const ROW = 52;
const DEPTH = 40;
const SVG = "http://www.w3.org/2000/svg";

export function trace(root, found, { total, pick }) {
  root.replaceChildren();
  const title = add(root, "h2");
  title.id = "trace-title";
  title.textContent = "How the passages were found";
  const seconds = Object.values(found.milliseconds).reduce((a, b) => a + b, 0) / 1000;
  add(root, "p").textContent =
    `Two searches ran over ${total.toLocaleString("en")} passages, one by meaning and one by keywords. ` +
    `A third model then read the best ${found.considered.length} against the question and kept ` +
    `${found.passages.length}. That took ${seconds.toFixed(2)} seconds.`;

  const kept = found.considered.slice(0, found.passages.length);
  const chart = add(root, "div", "flow");
  chart.style.setProperty("--row", `${ROW}px`);
  chart.append(side(kept, "meaning"));
  const list = add(chart, "ol");
  chart.append(side(kept, "keywords"));
  for (const [i, r] of kept.entries()) {
    const button = add(add(list, "li"), "button");
    button.type = "button";
    add(button, "b").textContent = r.heading.split(" > ").at(-1);
    add(button, "span").textContent = `${place(r.meaning)} by meaning, ${place(r.keywords)} by keywords`;
    button.addEventListener("click", () => pick(i));
    const focus = (on) => () => chart.querySelectorAll(`[data-row="${i}"]`).forEach((n) => n.classList.toggle("on", on));
    for (const name of ["pointerenter", "focus"]) button.addEventListener(name, focus(true));
    for (const name of ["pointerleave", "blur"]) button.addEventListener(name, focus(false));
  }
}

const place = (rank) => (rank ? `No. ${rank}` : `not in the first ${DEPTH}`);

// One ranked list as a ruler of 40 places, with a line from each used place to its row.
function side(kept, kind) {
  const height = kept.length * ROW;
  const left = kind === "meaning";
  const figure = document.createElement("div");
  figure.className = `side ${kind}`;
  add(figure, "h3").textContent = left ? "By meaning" : "By keywords";
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("viewBox", `0 0 200 ${height}`);
  svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("aria-hidden", "true");
  svg.style.height = `${height}px`;
  const y = (rank) => 8 + ((rank - 1) / (DEPTH - 1)) * (height - 16);
  const x = (share) => (left ? share : 1 - share) * 200;
  for (let rank = 1; rank <= DEPTH; rank++) {
    draw(svg, "path", { d: `M${x(0.1)} ${y(rank)}H${x(rank === 1 || rank % 10 === 0 ? 0.17 : 0.14)}`, class: "tick" });
  }
  kept.forEach((r, i) => {
    if (!r[kind]) return;
    const from = y(r[kind]);
    const to = (i + 0.5) * ROW;
    draw(svg, "path", {
      d: `M${x(0.1)} ${from}H${x(0.18)}C${x(0.6)} ${from} ${x(0.55)} ${to} ${x(1)} ${to}`, class: "line", "data-row": i,
    });
  });
  figure.append(svg);
  for (const rank of [1, 10, 20, 30, 40]) {
    const label = add(figure, "span", "rank");
    label.textContent = rank;
    label.style.top = `calc(var(--head) + ${y(rank)}px)`;
  }
  return figure;
}

function draw(parent, tag, attributes) {
  const node = document.createElementNS(SVG, tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  parent.append(node);
}
