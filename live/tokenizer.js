// BERT's word pieces, as used by both models of the live search.

export class Tokenizer {
  constructor(vocabulary) {
    this.ids = new Map(Object.entries(vocabulary));
    [this.cls, this.sep, this.unknown] = ["[CLS]", "[SEP]", "[UNK]"].map((t) => this.ids.get(t));
  }

  pieces(text) {
    const words = text
      .toLowerCase()
      .normalize("NFD")
      .replace(/\p{Mn}/gu, "")
      .replace(/[\u0000\ufffd]|(?![\t\n\r])\p{Cc}|\p{Cf}/gu, "")
      .replace(/([\u4e00-\u9fff\u3400-\u4dbf\uf900-\ufaff])/g, " $1 ")
      .replace(/([\p{P}$+<=>^`|~])/gu, " $1 ")
      .split(/\s+/);
    return words.flatMap((word) => (word ? this.split(word) : []));
  }

  // The longest known piece first, then the longest known continuation, and so on.
  split(word) {
    const letters = [...word];
    if (letters.length > 100) return [this.unknown];
    const found = [];
    for (let start = 0; start < letters.length; ) {
      let end = letters.length;
      let id;
      for (; end > start; end--) {
        id = this.ids.get((start ? "##" : "") + letters.slice(start, end).join(""));
        if (id !== undefined) break;
      }
      if (id === undefined) return [this.unknown];
      found.push(id);
      start = end;
    }
    return found;
  }

  single(text, limit = 512) {
    const ids = [this.cls, ...this.pieces(text).slice(0, limit - 2), this.sep];
    return { ids, types: ids.map(() => 0) };
  }

  pair(first, second, limit = 512) {
    const a = this.pieces(first);
    const b = this.pieces(second).slice(0, limit - 3 - a.length);
    return {
      ids: [this.cls, ...a, this.sep, ...b, this.sep],
      types: [...Array(a.length + 2).fill(0), ...Array(b.length + 1).fill(1)],
    };
  }
}
