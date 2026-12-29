# Rules for coding agents working on JARVIS

The built-in coding agent (`actions/dev_agent.py`) reads this file before every
change it makes to this project, and so should any other agent or contributor.
Each rule below exists because breaking it produced code that looked right,
passed a syntax check and did nothing when used.

## How the app runs

- `main.py` holds the voice session on an asyncio event loop in a background
  thread. The window — the `gui/` package, built by `ui.py` — lives on the
  **Qt main thread**.
- Tools — `actions/*.py` and `plugins/*.py` — run on **worker threads**, never
  on the Qt main thread.
- There is exactly **one** `QApplication`, created by `ui.py`.
- Long work the user asks for in the background — research, drafting — is the
  task engine's job (`core/tasks/`, agents in `agents/*.md`), not a plugin's.

## Threading: the rule that breaks most generated code

Code in `actions/` and `plugins/` must **never create or touch a Qt widget**.
That means no `QApplication`, `QWidget`, `QMainWindow`, `QDialog`, `QThread` or
anything else from `PyQt6.QtWidgets` or `PyQt6.QtGui`. Creating a widget from a
worker thread prints `QObject::setParent: Cannot set parent, new parent is in a
different thread` and nothing appears on screen.

To show something, call the **thread-safe methods on `player`** (the `JarvisUI`
object passed to every tool). They hand the work to the Qt thread for you. The
current list, with signatures, is appended below this file by the coding agent
automatically. The ones plugins usually need:

| Need | Call |
|---|---|
| A line in the activity log | `player.write_log("text")` |
| Text in the panel under the head | `player.show_content(title, text)` |
| A quiz the user answers on screen | `player.show_quiz(topic, questions, grade=None)` |
| A structured review | `player.show_review(title, summary, findings)` |
| Play a video in the HUD | `player.show_video(path_or_url, title)` |

`show_quiz` takes `questions` as a list of dicts:
`{"question": str, "options": [str, ...] (empty list for a typed answer),
"answer": str, "note": str (shown after answering, optional)}`.
`grade(question, given) -> True | False | None` is optional; `None` means
"let the assistant judge this answer". The user answers at their own pace and
the result comes back to the conversation by itself — `run()` returns at once.

Do **not** start a separate GUI program (`subprocess` running a PyQt script)
to work around this rule. It hides every error from the user, and the app
already has a screen for it.

## Plugins

A plugin is one file `plugins/<name>.py` (no leading underscore) with:

- `PLUGIN = {"name": ..., "description": ..., "parameters": {"type": "OBJECT", ...}}`
- `def run(parameters: dict, player=None, session_memory=None) -> str`

`run()` must:

- return a **short string** — the assistant turns it into speech;
- **never raise** — catch errors and return a sentence saying what went wrong;
- return **within a few seconds** — put slow work on a `threading.Thread`
  and show its result through `player` when it is done;
- treat `player` as possibly `None` (tests and the phone dashboard).

Helper modules may live beside it with a leading underscore
(`plugins/_helper.py`); the loader skips those. See `plugins/_template.py`.

A new plugin is **enabled automatically** the moment its file exists — nothing
needs to be registered or switched on. Never edit `config/api_keys.json` to
"enable" one; that file holds the user's API keys and settings.

## Asking a model for something

Always go through `core.gemini` — it has deadlines, a fallback ladder and the
user's chosen provider:

```python
from core import gemini
text = gemini.text(prompt, tier=gemini.FAST)       # short answers
data = gemini.as_json(prompt, tier=gemini.SMART)    # structured, may return None
```

Every call can fail or return `None`. Code must handle that — for example with
a small built-in fallback — instead of crashing.

## Changing the window (`gui/`)

- The window is the `gui/` package: `window.py` (MainWindow — columns, drawers,
  content panel), `widgets.py`, `overlays.py`, `providers_panel.py`, `hud.py`.
  `ui.py` keeps only `JarvisUI` and re-exports every older name.
- Widgets are created and changed only on the Qt thread.
- To let other threads trigger a change: add a `pyqtSignal` to `MainWindow` in
  `gui/window.py`, connect it to a slot in its `__init__`, and add a thin public
  method on `JarvisUI` in `ui.py` that only emits the signal. `show_content` /
  `_content_sig` / `_show_content` is the pattern to copy.
- Colours come from the `C` palette in `gui/theme.py`; stylesheets use only its
  hex values, so the live re-theme can repaint them. Fonts come from
  `gui/style.py` — `hud_font(size)`, `mono_font(size)`, `px_font(px)` — never a
  hard-coded family.

## General

- Never send a child process's output to `DEVNULL` without logging it, and
  never report success without checking that the thing actually happened.
- Settings and keys live in `config/api_keys.json` through
  `memory/config_manager.py`; never write that file directly.
- Keep to the libraries already in `requirements.txt`.
- VISION ULTRON must remain disabled by default (`ultron_enabled=False`). Never
  enable unrestricted autonomy or set `manual_hardware_verified=True` based
  solely on automated, mocked, or simulated tests. Physical validation and
  explicit user authorization are required.

## Testing & Integration Guardrails (from VISION Phases 6A–6C)

- Tests that save or mutate configuration MUST use
  `memory.config_manager.use_temp_config(tmp_path)` instead of writing to or
  restoring the production `config/api_keys.json`. DPAPI re-encryption can
  change the file hash even when logical credentials remain unchanged.
- Tests exercising `core.ultron.audit`, `core.confirm`, or their global
  singletons MUST inject or redirect to a temporary `AuditLog`. Test execution
  must not modify the production `memory/ultron_audit.db`.
- After editing `gui/window.py` or `ui.py`, run a headless Qt smoke test using
  `QT_QPA_PLATFORM=offscreen`. Construct `MainWindow` and invoke every newly
  connected signal/slot path. Syntax checks alone cannot detect missing
  theme/style attributes or incorrectly placed slot code.
- Streaming cancellation MUST be verified against a real local TCP HTTP SSE
  server (`127.0.0.1:0`). Measure cancellation from the actual cancellation
  timestamp and verify connection closure, task cleanup, and resource release.
  Mock queue-exit timing is not evidence of network cancellation.
- Every new execution integration MUST preserve the existing safety,
  confirmation, audit, and cancellation architecture. Never introduce a
  parallel execution engine or independent confirmation mechanism without an
  explicitly reviewed architectural decision.

## Window, Browser & Git Hygiene

- On Windows, default `python` on `PATH` may point to MSYS2 Python without project
  dependencies (`numpy`, `PyQt6`, `google-genai`). Run tests and benchmarks with
  the project interpreter (e.g. Python 3.13 at
  `C:\Users\akhil\AppData\Local\Programs\Python\Python313\python.exe`).
- Never put inline `# comments` on `.gitignore` pattern lines — Git treats
  trailing text on the same line as part of the filename, which silently breaks
  ignoring `config/api_keys.json`. Always verify with
  `git check-ignore -v config/api_keys.json memory/ultron_audit.db` before
  committing.
- `core.appidentity.fold()` removes all whitespace and punctuation. Strip filler
  words (`the`, `window`, `app`) and run word-boundary regexes on
  whitespace-preserving text *before* compacting with `fold()`.
- Single-tab-close goals must hard-block `close_app`, `close_window`, `Alt+F4`,
  `Ctrl+Shift+W`, `Ctrl+Q`, `Ctrl+Shift+Q`, and window caption `Close (X)`
  buttons; verify the active tab title matches the target before sending `Ctrl+W`.
- When opening URLs or web-site shortcuts while `chrome.exe` is running, switch
  to an existing matching tab or invoke `chrome.exe <url>` directly — never fall
  back to `os.startfile()` / `webbrowser.open()` (Edge) or pass `--new-window`.
- In tests touching `StopController`, inject fake `key_down_fn` and
  `cursor_pos_fn`, and clean up with `detach()`, `screenact.set_halt_fn(None)`,
  and `confirm.bind(None, None, None)` in `tearDown()`.
- Run `scripts/run_benchmark.py` as the single-exit acceptance gate before
  claiming automation, fastpath, Pilot Mode, or safety work is complete.
