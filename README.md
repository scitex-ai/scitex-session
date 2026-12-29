# SciTeX Session (<code>scitex-session</code>)

<p align="center">
  <a href="https://scitex.ai">
    <img src="docs/scitex-icon-navy-inverted.png" alt="SciTeX" width="80">
  </a>
</p>

<p align="center"><b>One decorator turns a script into a reproducible run: CLI, config, seeds, logs and an output directory per run.</b></p>

<p align="center">
  <a href="https://scitex-session.readthedocs.io/">Full Documentation</a> · <code>uv pip install "scitex-session[all]"</code>
</p>

<!-- scitex-badges:start -->
<p align="center">
  <a href="https://pypi.org/project/scitex-session/"><img src="https://img.shields.io/pypi/v/scitex-session?label=pypi" alt="pypi"></a>
  <a href="https://pypi.org/project/scitex-session/"><img src="https://img.shields.io/pypi/pyversions/scitex-session?label=python" alt="python"></a>
  <a href="https://scitex-session.readthedocs.io/"><img src="https://img.shields.io/readthedocs/scitex-session?label=docs" alt="docs"></a>
</p>
<p align="center">
  <a href="https://github.com/scitex-ai/scitex-session/actions/workflows/pytest-matrix-on-ubuntu-py3-11-3-12-3-13.yml"><img src="https://img.shields.io/github/actions/workflow/status/scitex-ai/scitex-session/pytest-matrix-on-ubuntu-py3-11-3-12-3-13.yml?branch=develop&label=tests" alt="tests"></a>
  <a href="https://github.com/scitex-ai/scitex-session/actions/workflows/import-smoke-on-ubuntu-py3-12.yml"><img src="https://img.shields.io/github/actions/workflow/status/scitex-ai/scitex-session/import-smoke-on-ubuntu-py3-12.yml?branch=develop&label=install-check" alt="install-check"></a>
  <a href="https://github.com/scitex-ai/scitex-session/actions/workflows/scitex-session-quality-audit-on-ubuntu-latest.yml"><img src="https://img.shields.io/github/actions/workflow/status/scitex-ai/scitex-session/scitex-session-quality-audit-on-ubuntu-latest.yml?branch=develop&label=quality" alt="quality"></a>
  <a href="https://codecov.io/gh/scitex-ai/scitex-session"><img src="https://img.shields.io/codecov/c/github/scitex-ai/scitex-session/develop?label=cov" alt="cov"></a>
</p>
<!-- scitex-badges:end -->

---

## Problem and Solution

| # | Problem | Solution |
|---|---------|----------|
| 1 | **Boilerplate preambles** — every script repeats argparse, `yaml.safe_load`, logging setup, seeding and `os.makedirs`. | **One decorator** — `@session` builds the CLI from the signature and injects `CONFIG`, `logger`, `plt` and `rngg`. |
| 2 | **Runs overwrite each other** — outputs land in one folder, and a crashed run looks like a finished one. | **One directory per run** — `script_out/RUNNING/<ID>/` is moved to `FINISHED_SUCCESS/` or `FINISHED_ERROR/` when the run ends, with its config snapshot and logs. |
| 3 | **Parameters hide in code** — thresholds sit in function defaults and CLI flags, so a result cannot be traced to its settings. | **Config files** — parameters live in `./config/*.yaml`; the lint rule `STX-S008` flags numeric `main()` defaults. |

## Quick Start

Save this as `squares.py` and run `python squares.py`.

```python
import scitex_session as sess

@sess.session
def main():
    print("Squares:", sum(n * n for n in range(1, 4)))

if __name__ == "__main__":
    main()
```

It prints:

```text
Squares: 14
```

### Settings, plot, log and saved run

Create `config/ANALYSIS.yaml` in your working folder.

```yaml
N_READINGS: 3
```

Save this as `analysis_demo.py` in the same folder as `config/`.

```python
import scitex_session as sess


@sess.session
def main(CONFIG=sess.INJECTED, logger=sess.INJECTED,
         plt=sess.INJECTED, rngg=sess.INJECTED):
    rng = rngg("practice")
    readings = rng.integers(1, 10, size=CONFIG.ANALYSIS.N_READINGS)
    logger.info(f"Generated {len(readings)} example readings")
    figure, axes = plt.subplots()
    axes.plot(range(1, len(readings) + 1), readings, marker="o")
    figure.savefig(CONFIG.SDIR_RUN / "readings.png")
    print(f"Readings: {len(readings)}")


if __name__ == "__main__":
    main()
```

```bash
python analysis_demo.py
```

It prints `Readings: 3`. Under `analysis_demo_out/FINISHED_SUCCESS/`, the new run folder contains these files:

```text
readings.png
readings.yaml
CONFIGS/CONFIG.yaml
logs/stdout.log
logs/stderr.log
```

Analysis parameters live in `./config/*.yaml` (resolved against the working
directory), not in `main()` signature defaults or on the command line: the
file stem is the namespace and keys are upper-cased (`CONFIG.ANALYSIS.THRESHOLD`).
CLI arguments are for inputs such as paths or subject ids; there is no CLI
override for `CONFIG` values. Runnable: [`examples/quickstart.py`](examples/quickstart.py)
with [`examples/config/QUICKSTART.yaml`](examples/config/QUICKSTART.yaml).

## Installation

```bash
uv pip install "scitex-session[all]"
```

Requires Python >= 3.9.

## Architecture

```mermaid
flowchart LR
    fn["@session<br/>def main(...)"] --> cli["auto-CLI<br/>(argparse from signature)"]
    cli --> inject["inject CONFIG / logger / plt / rngg"]
    cfg["./config/*.yaml"] --> inject
    inject --> body["main() body"]
    body --> save["stx.io.save"]
    save --> rundir[("script_out/FINISHED_SUCCESS/&lt;ID&gt;/")]
    rundir --> cfgsnap[("CONFIGS/CONFIG.yaml")]
    rundir --> logs[("logs/")]
    rundir --> outputs[("results.csv, plots, ...")]
```

<p align="center"><sub><b>Figure 1.</b> What <code>@session</code> wraps around <code>main()</code>: CLI parsing, injection, and one output directory per run.</sub></p>

```mermaid
sequenceDiagram
    participant User as $ python script.py --data-path X
    participant Dec as @session
    participant Main as main()
    participant FS as Filesystem
    User->>Dec: invoke
    Dec->>Dec: parse args, fix RNG, build CONFIG
    Dec->>FS: mkdir script_out/RUNNING/<ID>/
    Dec->>Main: call(CONFIG, logger, rngg, plt)
    Main->>FS: stx.io.save(...)
    Main-->>Dec: return 0
    Dec->>FS: move to FINISHED_SUCCESS/<ID>/
    Dec->>FS: write CONFIGS/CONFIG.yaml + logs/
```

<p align="center"><sub><b>Figure 2.</b> The lifecycle of one run, from invocation to the finished run directory.</sub></p>

Each run records `project_root` with the rule that chose it
(`project_root_source`: `argument` > `env` (`$SCITEX_SESSION_PROJECT_ROOT`) >
`git` > `marker` > `cwd` > `script_dir`), see
[`_lifecycle/_project_root.py`](src/scitex_session/_lifecycle/_project_root.py).
scitex-clew adopts this root for the run and re-implements the same rule for
standalone use; both suites run their resolver against the shared
[`project-root-vectors.json`](tests/scitex_session/conformance/project-root-vectors.json),
so a change to the rule must update both repositories.

## Four Interfaces

<details open>
<summary>🐍 <strong>Python API</strong> ⭐⭐⭐ — <code>import scitex_session as sess</code></summary>

<br>

```python
@sess.session                          # THE entry point
def main(CONFIG=sess.INJECTED, logger=sess.INJECTED, rngg=sess.INJECTED):
    ...

sess.load_run_provenance(run_dir)      # read back what a run recorded
sess.archive_existing("script_out/FINISHED_SUCCESS", dry_run=True)
```

**[Full API reference](https://scitex-session.readthedocs.io/en/latest/api.html)**

</details>

<details>
<summary>💻 <strong>CLI</strong> ⭐⭐ — <code>scitex-session-archive</code></summary>

<br>

Compress or extract finished run directories. Dry-run by default.

```bash
scitex-session-archive compress script_out/FINISHED_SUCCESS --older-than-days 30
scitex-session-archive compress script_out/FINISHED_SUCCESS --execute
scitex-session-archive extract  script_out/FINISHED_SUCCESS --help
```

</details>

<details>
<summary>🔧 <strong>MCP Server</strong> ⭐⭐ — <code>scitex-session-mcp</code></summary>

<br>

A stdio server with the archive helpers, `finalize_session` (move an
interrupted run out of `RUNNING/`) and the skills tools. See the
[MCP tools skill](src/scitex_session/_skills/scitex-session/05_mcp-tools.md).

</details>

<details>
<summary>📖 <strong>Skills</strong> ⭐⭐ — <code>scitex-dev dev skills get scitex-session</code></summary>

<br>

Workflow pages for agents: quick start, Python API, CLI, MCP tools and
environment variables. Start at [SKILL.md](src/scitex_session/_skills/scitex-session/SKILL.md).

</details>

## SciTeX Ecosystem

```mermaid
flowchart LR
    io["scitex-io"] -->|load_configs, save,<br/>provenance_scope| session["<b>scitex-session</b>"]
    repro["scitex-repro"] -->|RandomStateManager| session
    plt["scitex-plt"] -->|injected plt| session
    session -->|run start/close hooks<br/>entry point, no import| clew["scitex-clew"]
    session -->|STX-S lint rules<br/>linter plugin| dev["scitex-dev"]
```

<p align="center"><sub><b>Figure 3.</b> scitex-session and the packages it is most often used with.</sub></p>

- **scitex-io** owns file I/O. The session loads `./config/*.yaml` with `load_configs`, writes the config snapshot with `save`, and opens one `provenance_scope` per run.
- **scitex-repro** owns seeding; the session injects its `RandomStateManager` as `rngg`.
- **scitex-plt** owns the plotting wrapper the session injects as `plt`.
- **scitex-clew** records provenance. It registers on the `scitex_session.observers` entry point and subscribes to the run start/close hooks; scitex-session never imports clew.
- **scitex-dev** runs the linter; scitex-session contributes the `@session` structure rules (`STX-S001`, `STX-S003`, `STX-S004`, `STX-S006`, `STX-S008`, `STX-S011`) as a plugin.

With the umbrella, the decorator and I/O combine into a recorded run:

```python
import scitex as stx

@stx.session
def main(CONFIG=stx.session.INJECTED):
    data = stx.io.load("input.csv")             # recorded as input
    stx.io.save(data.describe(), "summary.csv") # recorded as output
    return 0
```

## Part of SciTeX

`scitex-session` is part of [**SciTeX**](https://scitex.ai).

The SciTeX system follows the Four Freedoms for Research below, inspired by [the Free Software Definition](https://www.gnu.org/philosophy/free-sw.en.html):

>Four Freedoms for Scientific Research
>
>0. The freedom to **run** your research anywhere — your machine, your terms.
>1. The freedom to **study** how every step works — from raw data to final manuscript.
>2. The freedom to **redistribute** your workflows, not just your papers.
>3. The freedom to **modify** any module and share improvements with the community.
>
>AGPL-3.0 — because we believe research infrastructure deserves the same freedoms as the software it runs on.

---

<p align="center">
  <a href="https://scitex.ai" target="_blank"><img src="docs/scitex-icon-navy-inverted.png" alt="SciTeX" width="40"/></a>
</p>
