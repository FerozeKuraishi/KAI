/* Offline syntax hints only. All editing, selection and undo stay native. */
(() => {
  const editors = new WeakMap();
  const quoted = /"(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?/;
  const literal = /\b(?:true|false|null|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\b/;

  function grammar(tokens, flags = "") {
    const alternatives = Object.entries(tokens).map(([name, re]) => "(?<" + name + ">" + re.source + ")");
    return new RegExp(alternatives.join("|"), "g" + flags);
  }

  const java = grammar({
    // Highlight JML annotations as clauses instead of ordinary comments.
    comment: /\/\/(?!@)[^\n]*|\/\*(?!@)[\s\S]*?(?:\*\/|$)/,
    string: quoted,
    keyword: /\/\/@|\/\*@|@\*\/|\\\w+|\b(?:public|private|protected|class|interface|extends|implements|package|import|static|final|void|int|long|boolean|double|float|short|byte|char|return|if|else|new|this|throw|throws|try|catch|while|for|requires|ensures|assignable|signals|invariant|also|normal_behavior)\b/,
    literal,
    symbol: /\b(?:[A-Z]\w*|[a-z_]\w*(?=\s*\())/,
  });
  const yaml = grammar({
    comment: /#[^\n]*/,
    symbol: /^[ \t-]*[a-zA-Z_][\w.-]*(?=[ \t]*:)/,
    string: quoted,
    literal,
  }, "im");
  const languages = new Map([
    ["java", java], ["jml", java], ["yaml", yaml], ["yml", yaml],
    ["json", grammar({
      symbol: /"(?:\\.|[^"\\\n])*"(?=\s*:)/,
      string: quoted,
      literal,
    })],
    ["sql", grammar({
      comment: /--[^\n]*|\/\*[\s\S]*?(?:\*\/|$)/,
      string: quoted,
      keyword: /\b(?:select|distinct|from|where|and|or|not|as|is|in|like|between|join|left|right|inner|outer|on|group|by|order|asc|desc|limit|offset|having|exists|union|all|with|case|when|then|else|end)\b/,
      symbol: /:[a-z_]\w*|\$\d+/,
      literal,
    }, "i")],
    ["rego", grammar({
      comment: /#[^\n]*/,
      string: quoted,
      keyword: /\b(?:package|import|as|default|some|every|if|else|contains|in|not|with)\b/,
      symbol: /\b(?:input|data)\b/,
      literal,
    })],
  ]);

  function highlight(text, pattern) {
    const fragment = document.createDocumentFragment();
    let offset = 0;
    let count = 0;
    for (const match of text.matchAll(pattern)) {
      if (++count > 1500) return null;
      if (match.index > offset) fragment.append(text.slice(offset, match.index));
      const type = Object.keys(match.groups).find(key => match.groups[key] !== undefined);
      const span = document.createElement("span");
      span.className = "editor-" + type;
      span.textContent = match[0];
      fragment.append(span);
      offset = match.index + match[0].length;
    }
    fragment.append(text.slice(offset));
    return fragment;
  }

  function attach(field) {
    const frame = document.createElement("div");
    frame.className = "kai-editor";
    const lines = document.createElement("div");
    const ink = document.createElement("div");
    lines.className = "editor-lines";
    ink.className = "editor-ink";
    lines.setAttribute("aria-hidden", "true");
    ink.setAttribute("aria-hidden", "true");
    field.wrap = "off";
    field.before(frame);
    frame.append(lines, ink, field);

    let pattern;
    let previous;
    let rowCount;
    let composing = false;

    function scroll() {
      lines.scrollTop = ink.scrollTop = field.scrollTop;
      ink.scrollLeft = field.scrollLeft;
    }

    function paint() {
      const text = field.value;
      if (text === previous) return scroll();
      previous = text;
      // Bound work per keystroke. Large files stay editable as plain text.
      const rows = text.length > 48000 ? 0 : text.split("\n", 1000).length;
      const plain = !rows || rows === 1000;
      if (rows !== rowCount) {
        rowCount = rows;
        lines.textContent = plain ? "" : Array.from({ length: rows }, (_, i) => i + 1).join("\n");
        frame.classList.toggle("is-plain", plain);
      }
      const layer = !plain && pattern && text && !composing ? highlight(text, pattern) : null;
      ink.replaceChildren(layer || "");
      frame.classList.toggle("has-ink", Boolean(layer));
      scroll();
    }

    // Match the actual viewport after native resize or scrollbar changes.
    new ResizeObserver(() => {
      ink.style.width = field.clientWidth + "px";
      lines.style.height = ink.style.height = field.clientHeight + "px";
      scroll();
    }).observe(field);

    field.addEventListener("input", paint);
    field.addEventListener("scroll", scroll);
    field.addEventListener("compositionstart", () => {
      composing = true;
      frame.classList.remove("has-ink");
    });
    field.addEventListener("compositionend", () => {
      composing = false;
      previous = undefined;
      paint();
    });
    return filePath => {
      const next = languages.get(String(filePath).split(".").pop().toLowerCase());
      if (next !== pattern) previous = undefined;
      pattern = next;
      paint();
    };
  }

  window.KaiEditor = {
    refresh(field, filePath) {
      if (!field || !window.ResizeObserver) return;
      if (!editors.has(field)) editors.set(field, attach(field));
      editors.get(field)(filePath);
    },
  };
})();
