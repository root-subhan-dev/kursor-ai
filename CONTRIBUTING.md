# Contributing to KursorAI

Thanks for helping make **KursorAI** faster, safer, and sharper for everyone!

## Ways to Contribute
- **Report bugs** using the Bug Report issue template (include Windows version, Python version, and steps to reproduce — **never paste your `.env` or `GEMINI_API_KEY`**).
- **Suggest features or voice workflows** (new desktop integrations, HUD polish, accessibility improvements).
- **Submit pull requests** with focused changes and passing tests.

## Local Development Setup
```powershell
git clone https://github.com/root-subhan-dev/kursor-ai.git
cd kursor-ai

python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

## Before Opening a PR
1. Run the test suite:
   ```powershell
   $env:QT_QPA_PLATFORM = "offscreen"
   pytest -v
   ```
2. Make sure **no secrets, `.env`, `logs/`, `*.exe`, or personal screenshots** are staged in git.
3. Keep PR titles and descriptions concise and link any related issue.

## Code Style & Safety Rules
- Preserve the **F9** safety stop and Win32 cursor crash watcher (`WaitForSingleObject`) behavior.
- Never hardcode API keys, personal names, local drive paths, or credentials in code, tests, or docs.
- Keep `KursorAI` branding consistent across files and UI text.
