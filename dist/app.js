"use strict";

const byId = (id) => document.getElementById(id);
const source = byId("source");
const result = byId("result");
const upload = byId("upload");
const translate = byId("translate");
const run = byId("run");
const copy = byId("copy");
const download = byId("download");
const status = byId("status");
const comparison = byId("comparison");
const comparisonStatus = byId("comparison-status");
const runOutputs = byId("run-outputs");
const sourceTabs = [...document.querySelectorAll(".source-tab")];
const exampleOptions = document.querySelectorAll(".example-option");

const state = {
  version: 0,
  filename: "main.py",
  loadingFile: false,
  translating: false,
  running: false,
  runtime: "loading",
};

const tokenRules = {
  python: /#[^\n]*|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|\b\d+(?:\.\d+)?(?:e[+-]?\d+)?\b|[a-z_]\w*|[()+*/%=<>:!-]/gi,
  pascal: /\{\$[^}]*\}|'(?:''|[^'\n])*'|#\d+|\b\d+(?:\.\d+)?(?:e[+-]?\d+)?\b|[a-z_]\w*|:=|<>|<=|>=|[()+*/%=<>:!-]/gi,
};
const keywords = {
  python: new Set("if else elif for in and or not true false pass".split(" ")),
  pascal: new Set("program var begin end if then else for to do mod and or not true false integer real boolean string function".split(" ")),
};
const builtins = new Set(["print", "range", "write", "writeln", "pymodulo", "pybool"]);

function tokenType(token, language) {
  if (token.startsWith("{") || (language === "python" && token.startsWith("#"))) return "comment";
  if (/^['"#]/.test(token)) return "string";
  if (/^\d/.test(token)) return "number";
  if (keywords[language].has(token.toLowerCase())) return "keyword";
  if (builtins.has(token.toLowerCase())) return "builtin";
  if (/^[^a-z_]/i.test(token)) return "symbol";
  return "";
}

function paint(text, language, element) {
  const parts = document.createDocumentFragment();
  let position = 0;
  for (const match of text.matchAll(tokenRules[language])) {
    parts.append(text.slice(position, match.index));
    const type = tokenType(match[0], language);
    if (type) {
      const token = document.createElement("span");
      token.className = "token-" + type;
      token.textContent = match[0];
      parts.append(token);
    } else {
      parts.append(match[0]);
    }
    position = match.index + match[0].length;
  }
  parts.append(text.slice(position), "\n");
  element.replaceChildren(parts);
}

function connectEditor(editor, language) {
  const highlight = byId(editor.id + "-highlight");
  const gutter = byId(editor.id + "-lines");
  const count = byId(editor.id + "-count");
  function syncScroll() {
    highlight.parentElement.scrollTop = editor.scrollTop;
    highlight.parentElement.scrollLeft = editor.scrollLeft;
    gutter.parentElement.scrollTop = editor.scrollTop;
  }
  editor.addEventListener("scroll", syncScroll);
  return function update() {
    const lines = editor.value.split("\n");
    const lastLine = editor.value.endsWith("\n") ? lines.length - 1 : lines.length;
    const lineCount = editor.value ? lastLine : 0;
    count.textContent = lineCount + (lineCount === 1 ? " line" : " lines");
    gutter.textContent = lines.map((_, index) => index + 1).join("\n");
    paint(editor.value, language, highlight);
    syncScroll();
  };
}

const refreshSource = connectEditor(source, "python");
const refreshResult = connectEditor(result, "pascal");

function setStatus(message, kind = "ready") {
  status.textContent = message;
  status.dataset.state = kind;
}

function refreshActions() {
  translate.disabled = (
    state.runtime !== "ready" || state.loadingFile || state.translating || state.running || !source.value.trim()
  );
  run.hidden = !result.value;
  run.disabled = state.runtime !== "ready" || state.running || !result.value;
  copy.disabled = !result.value;
  download.disabled = !result.value;
}

function invalidate() {
  state.version += 1;
  state.loadingFile = false;
  state.translating = false;
  state.running = false;
  comparison.hidden = true;
  result.value = "";
  byId("result-name").textContent = "";
  refreshResult();
  refreshActions();
  return state.version;
}

function outputName() {
  return state.filename.replace(/\.py$/i, "") + ".pas";
}

function selectSourceTab(selected) {
  for (const tab of sourceTabs) {
    const active = tab === selected;
    tab.setAttribute("aria-selected", String(active));
    tab.tabIndex = active ? 0 : -1;
    byId(tab.getAttribute("aria-controls")).hidden = !active;
  }
  selected.focus();
}

function selectExample(selected) {
  for (const option of exampleOptions) {
    option.setAttribute("aria-pressed", String(option === selected));
  }
}

function idleMessage() {
  if (state.runtime === "ready") {
    setStatus(source.value.trim() ? "Ready to transpile." : "Enter Python code.");
  } else if (state.runtime === "loading") {
    setStatus("Loading the Python runtime…", "pending");
  } else {
    setStatus("The Python runtime failed to load. Refresh the page to try again.", "error");
  }
}

function setSource(text, filename) {
  state.filename = filename;
  state.loadingFile = false;
  source.value = text;
  source.scrollTop = 0;
  source.scrollLeft = 0;
  byId("source-name").textContent = filename;
  refreshSource();
  refreshActions();
  idleMessage();
}

function showLoadError(message) {
  state.loadingFile = false;
  selectExample(null);
  refreshActions();
  setStatus(message, "error");
}

async function loadSource(filename, readText, example = null) {
  const version = invalidate();
  selectExample(example);
  state.loadingFile = true;
  refreshActions();
  setStatus("Opening " + filename + "…", "pending");
  try {
    const text = await readText();
    if (version !== state.version) return;
    if (text.length > source.maxLength) {
      showLoadError("Source code is limited to 32,000 characters.");
    } else {
      setSource(text, filename);
    }
  } catch {
    if (version !== state.version) return;
    const message = example
      ? "Could not open " + filename + ". Select it again to retry."
      : "Could not read the file. Save the Python file in UTF-8 and try again.";
    showLoadError(message);
  }
}

function loadExample(option) {
  const filename = option.dataset.file;
  loadSource(filename, async () => {
    const response = await fetch("./examples/" + filename);
    if (!response.ok) throw new Error("The example file is unavailable.");
    return response.text();
  }, option);
}

function loadUpload(file) {
  if (!file) return;
  let errorMessage;
  if (!/\.py$/i.test(file.name)) {
    errorMessage = "Choose a file with the .py extension.";
  } else if (file.size > 128_003) {
    errorMessage = "Source code is limited to 32,000 characters.";
  }
  if (errorMessage) {
    invalidate();
    showLoadError(errorMessage);
    return;
  }
  loadSource(file.name, async () => {
    const bytes = await file.arrayBuffer();
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  });
}

function runTranslation() {
  if (translate.disabled) return;
  const version = invalidate();
  state.translating = true;
  refreshActions();
  setStatus("Transpiling Python…", "pending");
  worker.postMessage({ version, code: source.value, filename: state.filename });
}

function showRunOutput(language, { output = "", error = "" }, emptyMessage = "No output.") {
  const consoleOutput = byId(language + "-stdout");
  const diagnostic = byId(language + "-run-error");
  consoleOutput.textContent = output || (error ? "" : emptyMessage);
  consoleOutput.hidden = Boolean(error && !output);
  diagnostic.textContent = error || "";
  diagnostic.hidden = !error;
}

function setComparisonStatus(message, kind) {
  comparisonStatus.textContent = message;
  comparisonStatus.dataset.state = kind;
}

function runComparison() {
  if (run.disabled) return;
  state.running = true;
  comparison.hidden = false;
  runOutputs.hidden = false;
  runOutputs.setAttribute("aria-busy", "true");
  setComparisonStatus("Running Python and Pascal…", "pending");
  showRunOutput("python", {}, "Waiting for output…");
  showRunOutput("pascal", {}, "Waiting for output…");
  refreshActions();
  comparison.scrollIntoView({ block: "start" });
  worker.postMessage({
    type: "compare", version: state.version, code: source.value, pascal: result.value, filename: state.filename,
  });
}

function showComparison(data) {
  const panelTop = comparison.getBoundingClientRect().top;
  state.running = false;
  runOutputs.setAttribute("aria-busy", "false");
  if (data.error) {
    runOutputs.hidden = true;
    setComparisonStatus(data.error, "error");
  } else {
    const messages = {
      equal: "Matching output",
      equivalent: "Equivalent output (different number formatting)",
      different: "Different output",
      error: "Execution error",
    };
    setComparisonStatus(messages[data.comparison], data.comparison);
    showRunOutput("python", data.python);
    showRunOutput("pascal", data.pascal);
  }
  refreshActions();
  if (panelTop >= 0 && panelTop < window.innerHeight) {
    comparison.scrollIntoView({ block: "nearest" });
  }
}

function handleRuntimeFailure() {
  state.runtime = "error";
  state.translating = false;
  if (state.running) showComparison({ error: "The execution engine failed. Refresh the page to try again." });
  refreshActions();
  idleMessage();
}

let worker;
try {
  worker = new Worker("./worker.js?v=6");
  worker.addEventListener("error", handleRuntimeFailure);
  worker.addEventListener("message", ({ data }) => {
    if (data.type === "startup-error") {
      handleRuntimeFailure();
    } else if (data.type === "ready") {
      state.runtime = "ready";
      refreshActions();
      if (!state.loadingFile) idleMessage();
    } else if (data.version !== state.version) {
      return;
    } else if (data.type === "comparison") {
      if (state.running) showComparison(data);
    } else if (state.translating) {
      state.translating = false;
      if (data.error) {
        setStatus(data.error, "error");
      } else {
        result.value = data.pascal;
        byId("result-name").textContent = outputName();
        refreshResult();
        setStatus("Pascal code is ready. Run both programs to compare their output.");
      }
      refreshActions();
    }
  });
} catch {
  handleRuntimeFailure();
}

for (const [index, tab] of sourceTabs.entries()) {
  tab.addEventListener("click", () => selectSourceTab(tab));
  tab.addEventListener("keydown", (event) => {
    let nextIndex;
    switch (event.key) {
      case "ArrowLeft":
        nextIndex = (index + sourceTabs.length - 1) % sourceTabs.length;
        break;
      case "ArrowRight":
        nextIndex = (index + 1) % sourceTabs.length;
        break;
      case "Home":
        nextIndex = 0;
        break;
      case "End":
        nextIndex = sourceTabs.length - 1;
        break;
      default:
        return;
    }
    event.preventDefault();
    selectSourceTab(sourceTabs[nextIndex]);
  });
}
for (const option of exampleOptions) {
  option.addEventListener("click", () => loadExample(option));
}
byId("open-file").addEventListener("click", () => upload.click());
upload.addEventListener("change", () => {
  loadUpload(upload.files[0]);
  upload.value = "";
});
source.addEventListener("input", () => {
  invalidate();
  selectExample(null);
  refreshSource();
  idleMessage();
});
translate.addEventListener("click", runTranslation);
run.addEventListener("click", runComparison);
copy.addEventListener("click", async () => {
  if (!result.value) return;
  try {
    await navigator.clipboard.writeText(result.value);
    setStatus("Pascal code copied.");
  } catch {
    result.focus();
    result.select();
    setStatus("Pascal code selected. Press Ctrl+C or Cmd+C to copy.");
  }
});
download.addEventListener("click", () => {
  if (!result.value) return;
  const link = document.createElement("a");
  const url = URL.createObjectURL(new Blob([result.value], { type: "text/plain;charset=utf-8" }));
  link.href = url;
  link.download = outputName();
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  setStatus("Download started for " + outputName() + ".");
});

source.value = "";
refreshSource();
invalidate();
