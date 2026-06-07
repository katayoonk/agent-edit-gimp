# AgentEdit

AgentEdit is a GIMP 3 plugin that edits an open image from a natural-language prompt. It uses an OpenAI planner to create an edit plan, applies the edit in GIMP, then uses an OpenAI critic to verify the result and retry if needed.

Current support includes recoloring, brightness/contrast, rotate, flip, grayscale, blur, selection-based removal, and simple two-step combinations.

## Requirements

- GIMP 3.x
- Python 3.10+
- OpenAI API key

## Setup

1. Clone the repo.
2. Copy `.env.example` to `.env`.
3. Set `OPENAI_API_KEY` in `.env`.
4. Set `PYTHON_PATH` in `.env` if the setup script does not detect Python.
5. Run the setup script for your OS.

Windows:

```bat
setup.bat
```

macOS/Linux:

```sh
chmod +x setup.sh
./setup.sh
```

Run Command Prompt as Administrator on Windows if symlink creation fails.

Manual plugin links:

Windows:

```bat
mklink /D "%APPDATA%\GIMP\3.2\plug-ins\agent_edit" "<repo>\gimp-plugin\agent_edit"
```

macOS:

```sh
ln -s "<repo>/gimp-plugin/agent_edit" "$HOME/Library/Application Support/GIMP/3.2/plug-ins/agent_edit"
```

Linux:

```sh
ln -s "<repo>/gimp-plugin/agent_edit" "$HOME/.config/GIMP/3.2/plug-ins/agent_edit"
```

## Run

1. Launch GIMP.
2. Open an image.
3. Go to `Filters > Agent > Agent Edit`.
4. Enter a prompt, for example `make the image cooler` or `make it black and white and slightly blurred`.

Outputs are saved to `results/outputs/original.png` and `results/outputs/edited.png`.

## Project Layout

- `gimp-plugin/agent_edit/agent_edit.py`: GIMP plugin UI and edit executor.
- `agent/agent_script.py`: planner and critic calls to OpenAI.
- `agent/rag.py`: lightweight local retrieval over curated GIMP API notes.
- `docs/gimp-api/`: GIMP API notes used by the planner.
- `setup.bat` / `setup.sh`: local setup helpers.
- `.env.example`: required environment variables.

## RAG Docs

Planner RAG reads markdown files recursively from `docs/gimp-api/`.

- `docs/gimp-api/*.md`: curated project notes for supported operations.
- `docs/gimp-api/website/`: downloaded official GIMP API pages.

Refresh official website docs:

```sh
python tools/ingest_gimp_docs.py
```

Add extra GIMP API pages:

```sh
python tools/ingest_gimp_docs.py "https://developer.gimp.org/api/3.0/libgimp/path/to/page.html"
```

To add a new executable edit type:

1. Add a short GIMP API note in `docs/gimp-api/`.
2. Update the planner schema in `agent/agent_script.py`.
3. Add a matching safe executor branch in `gimp-plugin/agent_edit/agent_edit.py`.
4. Test the prompt in GIMP.

## Notes for Development

- `.env` is ignored by git; do not commit API keys.
- The plugin currently supports `recolor`, `brightness_contrast`, `rotate`, `flip`, `grayscale`, `blur`, and `remove_selection`.
- General object removal, automatic masking, inpainting, and adding new objects are not implemented yet.
- If the plugin cannot find the project, check `agentdit_debug.txt` in your system temp directory.