"use strict";

async function loadRunner(python) {
  const response = await fetch("./run_programs.py?v=6");
  if (!response.ok) throw new Error("Execution source is unavailable");
  python.FS.writeFile("run_programs.py", await response.text());
  return python.runPython(
    "from run_programs import compare_programs\n" +
    "def compare_for_web(source, pascal, filename):\n" +
    "    return json.dumps(compare_programs(source, pascal, filename))\n" +
    "compare_for_web\n"
  );
}

async function startEngine() {
  try {
    importScripts("./runtime/pyodide.js");
    const indexURL = new URL("./runtime/", self.location.href).href;
    const [python, response] = await Promise.all([
      loadPyodide({ indexURL }),
      fetch("./transpiler.py?v=6"),
    ]);
    if (!response.ok) throw new Error("Transpiler source is unavailable");
    python.FS.writeFile("transpiler.py", await response.text());
    const convert = python.runPython(
      "import json\n" +
      "from transpiler import TranspileError, transpile\n" +
      "def translate_for_web(source, filename):\n" +
      "    try:\n" +
      "        return json.dumps({'pascal': transpile(source, filename)})\n" +
      "    except TranspileError as error:\n" +
      "        return json.dumps({'error': str(error)})\n" +
      "translate_for_web\n"
    );
    let runner;
    self.addEventListener("message", async ({ data }) => {
      const { type, version, code, filename, pascal } = data;
      if (type === "compare") {
        try {
          runner ??= loadRunner(python);
          const compare = await runner;
          self.postMessage({ type: "comparison", version, ...JSON.parse(compare(code, pascal, filename)) });
        } catch (error) {
          runner = undefined;
          console.error(error);
          self.postMessage({ type: "comparison", version, error: "Could not run the programs. Try again." });
        }
        return;
      }
      try {
        self.postMessage({ version, ...JSON.parse(convert(code, filename)) });
      } catch (error) {
        console.error(error);
        self.postMessage({ version, error: "Transpilation failed. Check your code and try again." });
      }
    });
    self.postMessage({ type: "ready" });
  } catch (error) {
    console.error(error);
    self.postMessage({ type: "startup-error" });
  }
}

startEngine();
