// Shows a passage (light Markdown) as HTML, with some character ranges marked.
// Offsets always refer to the raw text, which is what the server checked.

export function passage(text, marks = []) {
  const out = document.createDocumentFragment();
  const lines = [];
  let at = 0;
  for (const line of text.split("\n")) {
    lines.push({ start: at, end: at + line.length, text: line });
    at += line.length + 1;
  }

  for (let i = 0; i < lines.length; ) {
    const line = lines[i];
    if (!line.text.trim()) { i++; continue; }

    if (/^\s*```/.test(line.text)) {
      let last = i + 1;
      while (last < lines.length && !/^\s*```/.test(lines[last].text)) last++;
      const pre = add(out, "pre");
      if (last > i + 1) fill(pre, text, lines[i + 1].start, lines[last - 1].end, marks);
      i = last + 1;
    } else if (line.text.startsWith("|")) {
      const table = add(add(out, "div", "scroll"), "table");
      for (let row = 0; i < lines.length && lines[i].text.startsWith("|"); i++, row++) {
        if (row === 1 && /^[|\s:-]+$/.test(lines[i].text)) continue;
        const tr = add(table, "tr");
        for (const [start, end] of cells(lines[i])) fill(add(tr, row ? "td" : "th"), text, start, end, marks);
      }
    } else {
      const item = /^(\s*)(-|\d+[.)])\s+/.exec(line.text);
      const indent = /^\s*/.exec(line.text)[0].length;
      let last = i;
      const plain = (l) => l.text.trim() && !/^\s*(-|\d+[.)])\s|^\||^\s*```/.test(l.text);
      while (last + 1 < lines.length && plain(lines[last + 1])) last++;
      const block = add(out, "p", item ? "item" : "");
      if (item) {
        add(block, "span", "bullet").textContent = item[2] === "-" ? "•" : item[2];
      } else if (last === i && line.text.length < 70 && !/[.:;,!?)]$/.test(line.text) && last + 1 < lines.length) {
        block.className = "subhead";
      }
      if (indent) block.style.marginLeft = `${Math.min(indent, 12) * 0.5}em`;
      fill(block, text, line.start + (item ? item[0].length : indent), lines[last].end, marks);
      i = last + 1;
    }
  }
  return out;
}

function cells(line) {
  const found = [];
  let start = 1;
  for (let i = 1; i < line.text.length; i++) {
    if (line.text[i] === "|" && line.text[i - 1] !== "\\") {
      found.push([line.start + start, line.start + i]);
      start = i + 1;
    }
  }
  if (line.text.slice(start).trim()) found.push([line.start + start, line.end]);
  return found;
}

// Append text[start, end), wrapping the parts that fall into a mark.
export function fill(parent, text, start, end, marks) {
  let at = start;
  for (const mark of [...marks].sort((a, b) => a.start - b.start)) {
    const from = Math.max(at, mark.start);
    const to = Math.min(end, mark.end);
    if (from >= to) continue;
    parent.append(text.slice(at, from));
    add(parent, "mark", mark.kind).textContent = text.slice(from, to);
    at = to;
  }
  parent.append(text.slice(at, end));
}

export function add(parent, tag, className = "") {
  const node = document.createElement(tag);
  if (className) node.className = className;
  parent.append(node);
  return node;
}
