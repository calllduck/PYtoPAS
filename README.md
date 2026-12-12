# PYtoPAS

PYtoPAS is a browser-based Python-to-Pascal transpiler for Compilation
Technique Project 2. It uses Python's standard AST library to parse source
code and generate Pascal. The four programs from pages 7–10 of the group
assignment are available in the **Examples** tab.

| Python source | Pascal output | Demonstrates |
|---|---|---|
| dist/examples/hello.py | hasil/hello.pas | A print statement |
| dist/examples/sumavg.py | hasil/sumavg.pas | Arithmetic, with a sum of 60 and an average of 20 |
| dist/examples/bignumber.py | hasil/bignumber.pas | An if/else block that selects 20 as the larger value |
| dist/examples/listodd.py | hasil/listodd.pas | A loop with an if block that prints the odd numbers from 1 through 99 |

## Project structure

- **dist/transpiler.py** parses Python source, determines variable types, and generates Pascal.
- **dist/examples/** contains the four Python programs from the assignment.
- **hasil/** contains the four generated Pascal programs.
- **dist/index.html**, **dist/styles.css**, and **dist/app.js** provide the web interface.
- **dist/worker.js** runs the Python engine in a Web Worker.
- **dist/run_programs.py** runs Python and interprets the generated Pascal to compare their output.
- **dist/runtime/** contains the Pyodide distribution that runs Python in the browser.

## Run locally

Start a static file server from the project folder.

~~~sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory dist
~~~

Open [PYtoPAS on localhost](http://127.0.0.1:8000). Choose a **.py** file from the
**Upload** tab, select a program from **Examples**, or type directly in the
Python editor. On narrow screens, swipe horizontally to see the remaining
examples.

Click **Transpile** to generate code in the Pascal panel. Then click
**Run & Compare** to see both programs' output. The copy and download icons
are in the top-right corner of the Pascal panel.

CPython runs the Python program through Pyodide, and the PYtoPAS interpreter
runs the generated Pascal separately. The results panel distinguishes
identical output, equivalent output with different real-number formatting,
and different output. Each run has a time limit, an iteration limit of
50,000, and an output limit of 24,000 characters.

## Verify the Pascal output

Use Free Pascal to compile a downloaded file or one of the outputs in
**hasil/**. From the project folder, compile and run the Hello World example
with these commands.

~~~sh
fpc -ohello hasil/hello.pas
./hello
~~~

On Windows, run the **hello.exe** file produced by the compiler.

## Deploy the web app

Serve **dist/** as the public directory on a static host. It contains the web
page, worker, engine, examples, and runtime assets. Keep the directory
structure and file names intact. The host needs to serve JavaScript and
WebAssembly. Use HTTPS for browser clipboard access and for the URL shared
with reviewers.

## Supported syntax and limits

- Python assignment becomes Pascal **:=**. The transpiler infers **integer**,
  **real**, **string**, or **boolean** from the assigned value. Define a
  variable before reading it and keep its type consistent.
- **print()** becomes **WRITELN**. The transpiler supports string literals
  for **end** and **sep**. In **listodd.py**, **end=" "** produces **WRITE**.
- Boolean conditions and comparisons become **IF ... THEN**. Branches use
  **BEGIN ... END**, including nested blocks.
- **range(stop)** and **range(start, stop)** advance in steps of one. Pascal's
  inclusive upper limit is **stop - 1**. The loop counter can be read inside
  the loop. Assign it a new value before reading it after the loop.
- **%** becomes **MOD** when the loop counter is nonnegative and the divisor
  is positive. For signed operands, **PyModulo** preserves Python's remainder
  rules.
- Pascal integers use a signed 32-bit range. Overflow and division by zero
  can produce runtime errors. Free Pascal prints the real-valued average of
  20 from **sumavg.py** as **2.0000000000000000E+001**.
- The transpiler supports the four examples and variations within the same
  subset. User-defined functions, collections, and a third **range** argument
  produce a diagnostic with a source location. **Run & Compare** starts
  execution after transpilation.

The program name comes from an initial **# Program NAME** comment when one
is present. **hello.py** uses this comment to generate **PROGRAM HELLOWORLD**.
In **listodd.py**, **print()** and **for** are at the top level, and **if** is
nested in the loop. Generated Pascal includes compiler mode directives and
consistent spacing.

## Demo recording

The assignment sets an eight-minute limit. Fill in the group name, class,
and member names and student IDs on the first page of the PDF before
submission.

| Time | What to show |
|---|---|
| 00:00–00:35 | Introduce the group and the Python-to-Pascal translation. |
| 00:35–01:20 | Select hello.py, click Transpile, then click Run & Compare to show both outputs. |
| 01:20–02:25 | Show sumavg.py, the VAR section, assignments, and arithmetic results. |
| 02:25–03:30 | Show bignumber.py, the IF/ELSE blocks, and the larger value. |
| 03:30–04:45 | Show listodd.py, the range limit, MOD, and WRITE. |
| 04:45–05:40 | Edit a value, transpile again, and download the .pas file. |
| 05:40–06:30 | Explain the AST and show verification with Free Pascal. |

## Third-party runtime

The browser app uses [Pyodide 0.28.3](https://github.com/pyodide/pyodide/tree/0.28.3)
and CPython 3.13.2. The runtime files come from the official Pyodide
distribution. The licenses are included in **dist/runtime/**.
