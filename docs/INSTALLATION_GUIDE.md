# Installation Guide

For Windows and PowerShell. Tested with Python 3.14.6 and Ollama.

## Requirements

- [Python 3.14](https://www.python.org/downloads/)
- [Git](https://git-scm.com/downloads)
- [Ollama](https://ollama.com/download), running, with two models: `ollama pull qwen2.5:3b` (about 1.9 GB, for chat) and `ollama pull nomic-embed-text` (about 270 MB, for document search)

No payment is needed. Web search works best with a free Tavily API key.

## Set up

Run these from the project folder:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

`(.venv)` appears at the start of the prompt when the environment is active. Activate it again in every new terminal. If you already have a `.env`, skip the last command, because it would overwrite your settings.

## Run

```powershell
python -m researchai.main
```

Type a question and press Enter. Type `exit` to stop.

**In the browser:** run `python -m researchai.api` and see [WEB_APP.md](WEB_APP.md).

**By voice:** run `python -m researchai.voice` and see [VOICE_CONTROL.md](VOICE_CONTROL.md). The first start downloads the speech model.

**Documents:** put PDF, DOCX or TXT files in `data/uploads`, or add them on the web page, then just ask your question. New files are prepared automatically before your next question. A long document can take several minutes the first time.

**Saved chats:** at the start, type a number to continue a recent chat, or press Enter for a new one. Chats are stored unencrypted in `data/memory.db`. To erase all of them, close the program and delete that file.

**Web search:** create a free key at [tavily.com](https://tavily.com) and set `TAVILY_API_KEY` in `.env`. Without a key, search uses Tavily's shared free mode, which often refuses requests.

## Test

```powershell
python -m pytest
```

The tests use a fake model and prepared search replies, so they need neither Ollama nor the internet.

## Common errors

| Message | Fix |
|---|---|
| `running scripts is disabled on this system` | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, then activate again |
| `No module named 'ollama'`, `'dotenv'` or `'pytest'` | Activate the environment, then install the requirements |
| `No module named 'researchai'` | Run the command from the project folder |
| `Missing settings` | Copy `.env.example` to `.env` |
| `new documents cannot be searched yet` | Follow the reason shown. If a model is missing, run `ollama pull nomic-embed-text` |
| `The backend is not running` | Start the web page with `python -m researchai.api`, and keep that window open |
| `Voice could not start` | Allow microphone access for desktop apps in Windows Settings > Privacy & security > Microphone |
| Answers take minutes | Close large programs, because the model needs about 3 GB of free memory |
| `The search limit is reached` | Try again later, or add a free `TAVILY_API_KEY` to `.env` |
| `The search key was rejected` | Check `TAVILY_API_KEY` in `.env` |
| `... has no readable text` | The file is empty or a scanned image, which needs text recognition (OCR). That is not supported |
| `Cannot reach Ollama` | Open the Ollama app, then ask again |
| `The model took longer than 120 seconds` | Close heavy programs and try again, or ask something shorter |
| `model ... not found` | Run `ollama pull qwen2.5:3b`, or correct `LLM_MODEL` in `.env` |
