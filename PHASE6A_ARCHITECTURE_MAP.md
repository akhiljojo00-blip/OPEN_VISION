# VISION — Phase 6A Architecture Map

## 1. High-Level System & Threading Boundaries

```mermaid
flowchart TD
    subgraph QtThread["Qt Main Thread (ui.py / gui/*)"]
        UI["MainWindow & HUD"]
        CB["ConfirmBanner (_confirm_sig)"]
    end

    subgraph AsyncLive["Background Asyncio Thread (main.py)"]
        Live["Gemini Live Session (LIVE_MODEL)"]
        Disp["Tool Dispatcher (core/action_loader.py)"]
    end

    subgraph LegacyTools["Worker Threads — Existing JARVIS Actions"]
        CC["actions/computer_control.py (F6A-03 gap)"]
        BC["actions/browser_control.py (Phase 4 gated)"]
        OA["actions/open_app.py (shell-free)"]
        SP["actions/screen_processor.py (RGB->JPEG)"]
    end

    subgraph Ultron["core/ultron/ (Zero Qt, Zero AirControl — NOT yet wired to main.py)"]
        Loop["loop.py: ExecutionEngine"]
        FP["fastpath.py"]
        DSL["dsl.py: StreamSplitter"]
        Router["router.py: ModelRouter"]
        Perc["perception.py: Snapshotter + TimedUiaWorker + WinOcrWorker"]
        VF["vision_fallback.py (F6A-08 unwired)"]
        Ver["verify.py: 64x40 Settle + Revalidate"]
        Safe["safety.py: Classify + Redact + Untrusted"]
        Stop["stop.py: StopController (F6A-01 start_watching gap)"]
        Audit["audit.py: SQLite WAL (5,000 cap)"]
    end

    subgraph Frozen["Frozen Experimental (Disabled by Default)"]
        AC["core/gesture_controller.py (AirControl)"]
    end

    UI <-->|"pyqtSignal / thread-safe"| Live
    Live --> Disp
    Disp --> CC & BC & OA & SP
    CC & BC --> ScreenAct["core/screenact.py (halt + self-win + protected)"]
    BC --> Confirm["core/confirm.py (standard / firm)"]
    Confirm -->|"pyqtSignal"| CB
    Confirm --> Audit
    BC --> Safe & Audit

    Loop --> FP & Router & DSL & Perc & Ver & Safe & Stop & Audit
    Loop -.->|"unwired (mark_map=None)"| VF
    Loop --> Confirm & ScreenAct & BC & OA
    AC -.->|"yield hook only"| Arb["core/input_arbitrator.py"]
    Loop & FP --> Arb
    Stop -->|"set_halt_fn + stop hook"| ScreenAct & Arb
```

## 2. Execution Engine State Machine (`core/ultron/loop.py`)

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> EXECUTE: fastpath match (zero LLM)
    IDLE --> OBSERVE: LLM path
    OBSERVE --> UNDERSTAND: wrap_untrusted() + [PROTECTED] mask
    UNDERSTAND --> PLAN
    PLAN --> STREAM: ModelRouter (FAST / SMART)
    STREAM --> EXECUTE: complete DSL line via StreamSplitter
    EXECUTE --> VERIFY: non-trivial action
    VERIFY --> RECOVER: recoverable failure (<3 repeats)
    RECOVER --> OBSERVE: escalate SMART
    VERIFY --> CONTINUE: needs_reobs
    CONTINUE --> OBSERVE
    VERIFY --> COMPLETE: done / budget / stop / blocked / confirm
    EXECUTE --> COMPLETE: done / blocked / cancelled
    COMPLETE --> [*]
```

## 3. Input Ownership & Emergency-Stop Paths

```mermaid
flowchart LR
    Idle["owner='idle' (priority 0)"]
    Air["owner='aircontrol' (priority 1, frozen)"]
    Ult["owner='ultron' (priority 2)"]
    Air -->|"preempted + yield cb"| Ult
    Esc["Double-Esc / Ctrl+Alt+G / Mouse >40px"] --> StopC["StopController.trigger()"]
    StopC --> Rel["Win32 mouse_event/keybd_event UP"]
    StopC --> Cancel["Router cancel_active()"]
    StopC --> ArbStop["input_arbitrator.trigger_emergency_stop()"]
    ArbStop --> Idle
    StopC --> AuditLog["audit.py: emergency_stop"]
```

## 4. Provider & Model Routing Topology (Current vs Target Phase 6B)

```mermaid
flowchart LR
    Calls["One-shot JARVIS (core/gemini.py)"] --> GemLadder["LIVE -> REST FAST/SMART -> prov:"]
    Ultron["ExecutionEngine (core/ultron/router.py)"] --> RestFirst["REST / prov: streaming -> LIVE tail"]
    RestFirst --> OAI["providers/llm_openai.py (CATALOG)"]
    OAI --> G["Google Gemini (present)"]
    OAI --> X["xAI / Grok (present)"]
    OAI --> OR["OpenRouter (present)"]
    OAI -.->|"Phase 6B (F6A-05)"| NV["NVIDIA API / NIM (missing)"]
    OAI -.->|"Phase 6B (F6A-05)"| HF["Hugging Face Inference (missing)"]
```

## 5. Key Trust & Safety Boundaries

- **Untrusted data zone:** Browser DOM/text, OCR output, window titles, UIA element names → must cross `safety.wrap_untrusted()` (and ideally `safety.redact()`, see `F6A-13`) before entering planner prompts.
- **Unconditional refusal zone:** OS `protected` controls, `input[type=password]`, `autocomplete="current-password"|"new-password"`, and self-window targets → refused in both `screenact.py` and `browser_control.py` with no override.
- **HUD-only consent zone:** `firm` tier actions require physical HUD `CONFIRM` click (`core/confirm.py`); voice, silence, timeout, and ambiguous inputs never approve.
- **Secret storage zone:** `memory/config_manager.py` DPAPI user-scope encryption (fail-closed, refuses plaintext fallback).
