# Environment

## DormFix Spaces

The December 1, 2026 edition runs with Python 3.12, SQLite and a desktop browser. Launch `run.py` from the repository root. The app uses Python's HTTP server and the HTML, CSS and JavaScript files in `app/frontend/`. No third-party Python packages are required to run the product or the tests.

The source distribution uses an installed interpreter. The Windows launcher also recognizes the team's portable interpreter if one is already present in `runtime/`. The optional development script `tools/build_floorplan_images.py` uses Pillow to regenerate the included illustrations.

Use [the README](../README.md) for the working configuration. The entries below document earlier design decisions.

## Chapter 2 prototype

The canned UC.1 scenario runs with `python app.py` using Python 3.12 and the
standard library plus local stub modules. It was checked with Python 3.12.14.
No web server, database, or language-model service is started by this increment.

## Original toolchain plan

These selections describe the planned runtime integration, as recorded in
[ADR-0001](adr/0001-initial-toolchain.md). They are not all implemented in the
current walking skeleton.

Language / version: Python 3.12

Runtime: Local Python virtual environment

User interface: Streamlit

API framework: FastAPI

Database: SQLite

Model runner: LM Studio (local hosting)

Language model: Llama 3.1 8B Instruct (initial selection)

Editor: Visual Studio Code

Source control: GitHub

System modeling environment: Innoslate

## Development assistants

- Zhengxu AN (anzhengxu): Gemini for framework and operational-logic discussions;
  personally wrote the initial draft.
- wanhaoyu: AI assistance during revision, with personal review as the main basis
  for changes. The specific tool was not recorded.
- Gengrui Jiang (jgr / `gj248-arch`): ChatGPT for diagrams and model/report
  refinement; Codex for repository preparation and consistency checks.

Exact model versions and the other two members' AI usage were not recorded.
See [the prompt log](prompt-log.md) for the concise team summary and human review.
