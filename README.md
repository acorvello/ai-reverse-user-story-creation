# 🔎 AI Reverse User Story Creation: Document Business Rules from Source Code with a Local LLM

![Status](https://img.shields.io/badge/Status-In_Development-orange?style=flat)
![Python](https://img.shields.io/badge/Python-3670A0?style=flat&logo=python&logoColor=white)
![Ollama](https://img.shields.io/badge/Ollama-000000?style=flat&logo=ollama&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-E92063?style=flat&logo=pydantic&logoColor=white)
![License: MIT](https://img.shields.io/badge/License-MIT-green?style=flat)

### Reverse-Engineer a Repository into User Stories, Business Rules and Flows, with Evidence for Every Rule

**AI Reverse User Story Creation** reads a code repository, identifies how its **business rules** work and documents them as **user stories, acceptance criteria and flow diagrams**. It runs on a **local LLM (Ollama)**, so the code never leaves your machine, and **every rule must cite the files and lines that prove it**. Rules without evidence are rejected, and the citations are checked against the repository.

It is useful when a system has code but no documentation: legacy applications, inherited projects, or any repository where QA needs to understand what the software is supposed to do before writing tests.

> **Status:** 🚧 In development. The repository scanner, the data models, the evidence verification and the local web interface are in place and tested. The documentation writer is next. Features are marked ✅ available, 🚧 in progress or 💡 planned.

> **Responsible use:** run the tool only on repositories you are allowed to analyze. Processing is local, and the scanner skips common secret files by name, but that filter is not a guarantee. Review the output before sharing it.

---

## 🗺️ Quick Navigation

* [Where It Fits](#-where-it-fits)
* [How It Works](#-how-it-works)
* [Output Format](#-output-format)
* [Capabilities](#-capabilities)
* [Getting Started](#-getting-started)
* [Local Web Interface](#local-web-interface)
* [Design Goals](#-design-goals)
* [Tech Stack](#%EF%B8%8F-tech-stack)
* [Roadmap](#%EF%B8%8F-roadmap)
* [Related Projects](#-related-projects)

<div align="center">
  <img src="assets/ai_reverse_01.jpg" alt="U-Net training curves for knee X-ray joint space segmentation" width="80%" />
  <br/><br/>
  <img src="assets/ai_reverse_02.jpg" alt="Knee X-ray segmentation overlay showing true positives, false negatives and false positives" width="80%" />
  <br/><br/>
  <img src="assets/ai_reverse_03.jpg" alt="Knee X-ray segmentation overlay showing true positives, false negatives and false positives" width="80%" />
</div>

---

## 🧭 Where It Fits

```mermaid
flowchart LR
    REPO["Source Code Repository<br/>any language"] --> REV["AI Reverse User Story Creation<br/>this repository"]
    REV -->|"User stories, business rules<br/>and acceptance criteria"| GEN["AI Test Case Generator<br/>RAG and Ollama"]
    GEN --> TS["Test Suites<br/>Cypress, Playwright,<br/>Selenium, API"]
    TS --> CI["CI/CD Pipeline<br/>Jenkins, Docker, SonarQube"]
    REV -->|"Markdown docs<br/>and Mermaid flows"| DOCS["Business Rule<br/>Documentation"]

    style REV fill:#1f2d3d,stroke:#38bdf8,stroke-width:2px
```

The output can be sent straight to the [AI Test Case Generator](https://github.com/acorvello/ai-test-case-generator): each feature exports a request body with `title`, `user_story` and `acceptance_criteria`.

---

## 🔄 How It Works

```mermaid
flowchart LR
    A["Layer 1<br/>Scan, filter and correlate modules"] --> B["Layer 2<br/>Extract technical rules and verify literal evidence"]
    B --> C["Layer 3<br/>Write base user stories in micro-batches"]
    C --> D["Layer 4<br/>Expand personas, audit and export CSV"]
    D -.-> E["Documentation writer<br/>Markdown, Mermaid, JSON"]

    style A fill:#1f2d3d,stroke:#38bdf8,stroke-width:2px
    style B fill:#1f2d3d,stroke:#38bdf8,stroke-width:2px
    style C fill:#1f2d3d,stroke:#38bdf8,stroke-width:2px
    style D fill:#1f2d3d,stroke:#38bdf8,stroke-width:2px
    style E fill:#111827,stroke:#10b981,stroke-width:1px,stroke-dasharray: 5 5
```

The four generation layers are implemented as resumable checkpoints. Documentation generation remains planned.

1. **Layer 1:** filters source files, removes noise and near-clones, and groups related files by a domain-name radical.
2. **Layer 2:** extracts atomic rules from code chunks and rejects evidence not found literally in source files.
3. **Layer 3:** converts verified rules into user stories in the selected language in batches and preserves numbers, identifiers, endpoints and other quoted details.
4. **Layer 4:** creates PO Ágil, QA Técnico and PO Subjetivo variations, audits them, removes duplicates and exports a CSV.
5. **Checkpoints and errors:** each layer reports its processed volume and duration; safe-boundary interruption preserves progress for resume. Layer 3 retries malformed model JSON once with a corrective prompt, then splits failed batches progressively down to individual rules before retaining an error and checkpoint for resume. Failed layers retain their error message in the layer card. HTTP 409 responses include a conflict code, and the interface shows that code with the conflict message.
6. **Documentation writer:** Markdown pages, Mermaid flow diagrams and JSON remain planned.

---

## 📄 Output Format

Each feature follows this structure. The example below is **illustrative**: file paths and line numbers are placeholders that show the format.

```json
{
  "name": "Apply coupon at checkout",
  "module": "Basket and Orders",
  "user_story": {
    "actor": "a customer at checkout",
    "goal": "to enter a coupon code",
    "benefit": "I get a discount on my order"
  },
  "rules": [
    {
      "statement": "An expired coupon is rejected with an error message.",
      "evidence": [{ "file": "routes/coupon.ts", "start_line": 10, "end_line": 24 }]
    }
  ],
  "open_questions": ["Can coupons be combined?"]
}
```

* **`rules`** is the core of the output. A rule always has at least one piece of evidence.
* **`open_questions`** lists what the code does not settle, so a person can decide instead of the model guessing.
* **Generator export:** `Feature.to_generator_payload()` returns the request body for the AI Test Case Generator:

```json
{
  "title": "Apply coupon at checkout",
  "user_story": "As a customer at checkout, I want to enter a coupon code so that I get a discount on my order.",
  "acceptance_criteria": ["An expired coupon is rejected with an error message."]
}
```

---

## 🎯 Capabilities

| Capability | Description | Status |
| :--- | :--- | :---: |
| **Repository scanner** | Stable file listing with ignore, size, symlink and secret-name filters | ✅ |
| **Data models** | Features, user stories and rules, where a rule without evidence is rejected | ✅ |
| **Evidence verification** | Checks that cited files exist and line ranges are valid | ✅ |
| **Local web interface** | Browser UI to scan repos, generate datasets, manage settings and view history | ✅ |
| **Four-layer dataset generation** | Structural grouping, evidence-backed rules, natural user stories, persona expansion and CSV export | ✅ |
| **Layer checkpoints** | Each layer saves repository-scoped progress and can resume after a safe interruption | ✅ |
| **Layer reports and progress** | Review metrics and story samples after each layer before continuing | ✅ |
| **Per-layer model selection** | Choose a locally installed Ollama model in Settings for layers 2–4 | ✅ |
| **Generation history** | Log table with status badges, filterable by outcome (ok / cancelled / error) | ✅ |
| **Dataset Visualization screen** | Separate screen to preview CSVs as formatted cards, table or raw; auto-loads latest CSV on navigation | ✅ |
| **Open dataset from history** | 📂 button per history row loads that run's CSV directly into Dataset Visualization | ✅ |
| **Per-run pipeline snapshots** | Each completed Layer 4 saves a full state snapshot; run selector in History loads any past run's layer statistics | ✅ |
| **Language badge on dataset** | Detects EN / PT-BR from the `language` column and shows a flag badge in the dataset header | ✅ |
| **Editable layer prompts** | Edit each layer prompt in Settings and restore the immutable prototype default | ✅ |
| **Resumable model changes** | Change a model while paused and continue with the remaining checkpointed units | ✅ |
| **Light / dark / system theme** | UI theme toggle persisted in settings | ✅ |
| **Custom output folder** | Select the folder for checkpointed state and final CSV export | ✅ |
| **User Story language** | Generate stories in English, Brazilian Portuguese or both | ✅ |
| **Language-aware artifact portal (separate workflow)** | Export an HTML portal with locale filtering and module pages, outside the Layer 4 CSV export | ✅ |
| **Module grouping** | Correlates related front-end/back-end files by domain-name radical | ✅ |
| **Documentation writer** | Markdown pages per module and Mermaid flow diagrams | 💡 |
| **Export to the Test Case Generator** | JSON ready for the generator's API | 💡 |
| **Command-line interface** | One command to analyze a repository | 💡 |

---

## 🚀 Getting Started

**Prerequisites:** Python 3.10+.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m unittest discover -v
```

**Linux / macOS:**

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m unittest discover -v
```

---

## Local Web Interface

With Python 3.10+ installed, run `start-app.cmd` or launch it from PowerShell:

```powershell
.\start-app.cmd
```

The launcher starts the local server and opens `http://127.0.0.1:8765` in the default browser. Alternatively, run `python app.py` and navigate to that address manually. The server only accepts connections from the local machine.

### Web interface map

The interface is organized into six local screens:

* **Overview:** summarizes the last scan and selected repository.
* **Analyze Repository:** selects or types a local repository path, runs the scanner and lists compatible files with size and extension information.
* **Create User Stories:** configures the output folder and runs the four generation layers, checkpoint by checkpoint.
* **Dataset Visualization:** previews the newest CSV from the configured output folder by default; allows choosing another CSV file via the file picker.
* **Analysis History:** shows completed, cancelled and failed runs in a filterable log table; clicking a row loads its layer statistics in the panel below; the 📂 button opens the run's CSV directly in Dataset Visualization.
* **Settings:** separates general scanner/theme preferences from Ollama models and prompts for the AI layers.

The interface also includes a Light, Dark or System theme and a local Ollama connection indicator. Existing JSON/CSV field names remain backward-compatible.

### Scanning a repository

On the **Analyze Repository** screen, enter the full path of the folder you want to inspect or use **Select Repository**. The first folder search starts at the application project root; the selected repository path is remembered locally in the browser for later runs. The interface uses the existing scanner to list source files, respecting the folder, size and sensitive-name filters.

### Generating a dataset

After scanning a repository, the **Create User Stories From Repository** screen presents four sequential layers:

1. **Structural analysis:** filters source files, removes noise and near-clones, and correlates related front-end/back-end files into modules.
2. **Technical reverse engineering:** extracts atomic rules and accepts only evidence copied literally from the source.
3. **Natural user-story writing:** turns verified rules into user stories in the selected language in micro-batches, preserving numbers, identifiers, endpoints and other quoted details.
4. **Persona expansion and export:** generates PO Ágil, QA Técnico and PO Subjetivo variations in the selected language, audits them, removes near-duplicates and writes the final CSV file or files.

Run one layer at a time and review its report before continuing. The active layer shows its progress bar, elapsed time and estimated remaining time directly in its card. When complete, a compact statistics line appears there above the detailed report. Models and prompts for layers 2–4 are configured in **Settings → Ollama and layers**; the notebook models (`qwen2.5-coder:14b`, `gemma4:12b` and `qwen2.5-coder:7b`) are the defaults. If a default model is not installed, choose an installed model before running that layer. Layer 1 uses CPU and has no model or prompt.

Before running the layers, choose **User Story language**: English, Portuguese (Brazil) or both. The web interface remains in English. In bilingual mode, the pipeline generates stories and persona variations in each locale and exports two separate CSVs, each with a `language` column: one for English and one for Brazilian Portuguese. Their filenames end in `_EN` and `_PT-BR`, respectively. Counts can differ after persona expansion and near-duplicate removal. The **Change folder** selection is also remembered locally in the browser. Rerunning Layer 3 with a different language invalidates dependent Layer 3 and Layer 4 checkpoints, so stories are regenerated in the selected locale while verified rules from Layers 1–2 are preserved.

Reports follow the notebook's performance and audit structure: structural file/module counts and pruning; technical rules, logical inventory and rejected evidence; user-story batches, fallback calls and samples; and persona acceptance/rejection, deduplication, expansion, export size/path and samples. The final layer also summarizes model, volume and duration for all four layers.

Use **Stop layer** to request interruption at a safe unit boundary. Progress is checkpointed and the layer can be resumed later. While paused, you may change and save the layer model or prompt, then continue: completed checkpoint units are preserved and the new configuration applies only to remaining units. Reports record the model/prompt revisions used across the run. Earlier reports remain visible; rerunning a completed layer asks for confirmation and invalidates dependent later-layer checkpoints and reports. The default final CSV location is `datasets/<repository>/`, but the interface allows choosing another output folder. Repository-specific checkpoints use a path-hashed subfolder under the selected output folder to avoid collisions between repositories with the same folder name. Single-language exports are named `<repository>_<YYYYMMDD_HHMMSS>.csv`; bilingual exports produce `<repository>_<YYYYMMDD_HHMMSS>_EN.csv` and `<repository>_<YYYYMMDD_HHMMSS>_PT-BR.csv`.

Layer 4 writes the final CSV file or files according to the selected language. The language-aware artifact portal is generated separately and is not part of this CSV export.

### Settings

The **Settings** screen separates **General** settings (scanner and theme) from **Ollama and layers**. The Ollama tab has a separate section for each AI layer, lists models installed at the local Ollama address and provides an editable prompt with **Restore original prompt**. Customized prompts and model selections are persisted in `conf/settings.json`; original prompts remain immutable defaults and are never overwritten. Use **Test connection** to validate the Ollama address and load compatible generation models. The sidebar shows the connection status (green / red) and the legacy single-pass model name.

Settings are validated by the server before each AI layer starts or resumes. A missing/uninstalled model or invalid prompt prevents the layer from starting and identifies the setting to fix. When resuming after editing model or prompt, the previous checkpoint remains intact and only unprocessed modules/batches/stories use the new values. The layer report lists model runs and prompt revision identifiers so mixed-model continuations are visible.

The **Legacy single-pass endpoint settings** remain available for `/api/generate`; its prompt supports `{module}`, `{context}` and `{max_features}`. Its saved prompt is backed up to `conf/prompt_backup.txt` on first save. Maximum 8 000 characters.

The **Max file size** field is expressed in MB (stored internally as bytes).

The **Theme** selector switches between Light, Dark and System (follows the OS preference).

### Dataset Visualization

The **Dataset Visualization** screen loads the newest CSV from the configured output folder automatically on navigation. If no CSV is found, a dialog offers to open the file picker. Use **Choose CSV** to load any other file. A language badge (🇺🇸 English / 🇧🇷 Portuguese Brazil) is detected from the first data row's `language` column. Records can be browsed as formatted cards, a table or raw CSV.

### Analysis History

The **Analysis History** screen shows a log of every generation run: date, repository, model, total stories created and per-language counts, modules processed, skipped modules, elapsed time, combined file size, output file(s) and status. Runs can be filtered by status (ok / cancelled / error). Clicking a row loads its layer performance statistics in the panel below the table. The 📂 button in each row opens that run's CSV directly in Dataset Visualization, searching the configured output folder and its immediate subdirectories by filename.

When a run has a saved pipeline snapshot, a run selector dropdown appears above the layer statistics panel, allowing navigation between multiple completed runs for the same repository.

The global log is stored in `logs/generation_log.csv`; each repository also gets a filtered copy named `logs/<repository>_<path-hash>_generation_log.csv`. Each completed Layer 4 run saves a full pipeline state snapshot under `<output_dir>/<repository>/<hash>/snapshots/run_<timestamp>.json`.

### Project structure

```text
ai-reverse-user-story-creation/
├── app.py               # local web server and API endpoints
├── pipeline.py          # four-layer generation, validation and checkpoints
├── conf/
│   ├── settings.json    # scanner/theme plus Ollama model and prompt per layer
│   └── prompt_backup.txt
├── datasets/            # generated CSV exports (default output folder)
│   └── <repository>/    # per-repository subfolder
│       └── <hash>/
│           ├── checkpoints/
│           └── snapshots/   # per-run pipeline state snapshots
├── logs/
│   ├── generation_log.csv
│   └── <repository>_<path-hash>_generation_log.csv
├── models.py
├── scanner.py
├── verify.py
├── web/
│   ├── index.html
│   ├── app.js
│   └── styles.css
├── test_app.py
├── test_models.py
├── test_pipeline.py
├── test_scanner.py
├── start-app.cmd
├── requirements.txt
└── LICENSE
```

### Origin

The project started as a notebook prototype that used Ollama to extract features and user stories from the [OWASP Juice Shop](https://github.com/juice-shop/juice-shop) source code. The prototype notebooks remain at the repository root for reference. They are tied to Juice Shop's folder layout and do not record evidence for each rule, which are the two limitations this repository addresses.

---

## 🧩 Design Goals

* **Evidence first:** no rule without file and line citations, and every citation is verified.
* **Local first:** the model runs on your machine through Ollama, so source code is not sent to external services.
* **Structured output:** answers must match a schema before they are accepted.
* **Humans decide what the code does not say:** gaps become open questions, not guesses.
* **Language-agnostic:** no fixed folder layout. The scanner and the grouping work on any repository.
* **Ready for test generation:** output that the AI Test Case Generator can use directly.

---

## 🛠️ Tech Stack

* **Language:** Python 3.10+
* **Local LLM:** Ollama (model selected at runtime according to available hardware)
* **Validation:** Pydantic
* **Web interface:** vanilla HTML, CSS and JavaScript — no frontend framework
* **Tests:** `unittest`
* **Output:** CSV, Markdown, Mermaid and JSON

---

## 🗓️ Roadmap

- [x] Project scaffold: models, repository scanner and evidence verification, with tests
- [x] Local web interface: scan, generate, settings and history screens
- [x] Four-layer notebook pipeline with per-layer reports and CSV export
- [x] Safe layer interruption, checkpoint persistence and resume
- [x] Per-layer local Ollama model selection
- [x] Per-layer editable prompts with immutable defaults and revision history on resume
- [x] Light / dark / system theme
- [x] Structural grouping by domain-name radical in the four-layer pipeline
- [x] Split Dataset Visualization and Analysis History into separate screens
- [x] Per-run pipeline snapshots with run selector in Analysis History
- [x] Language badge (EN / PT-BR) auto-detected in Dataset Visualization
- [x] Open dataset from history with 📂 button per run
- [ ] Ollama client with schema validation and retries
- [ ] First end-to-end run on the OWASP Juice Shop source
- [ ] Documentation writer: Markdown pages and Mermaid flow diagrams
- [ ] Export to the AI Test Case Generator
- [ ] Command-line interface
- [ ] Evaluation of extracted rules on a repository with known behavior

---

## 🔗 Related Projects

* [ai-test-case-generator](https://github.com/acorvello/ai-test-case-generator): RAG + local LLM generator of BDD scenarios and test code
* [docker-test-env](https://github.com/acorvello/docker-test-env): Docker Compose + Jenkins + SonarQube orchestration
* [e2e-playwright-python](https://github.com/acorvello/e2e-playwright-python): Playwright E2E suite
* [api-testing](https://github.com/acorvello/api-testing): REST API tests with Pytest
* [Profile & ecosystem overview](https://github.com/acorvello)

---

## ⚖️ License

This repository is licensed under the **MIT License**.

---

## 👤 Author

**Alexsander Corvello da Silveira**, Senior QA Engineer focused on AI-driven testing and applied machine learning.
GitHub: [@acorvello](https://github.com/acorvello)
