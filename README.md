# ResearchAI Agent

A personal assistant for Windows that runs on your own computer with a free local model. Say "Jarvis" and a command, or use the web page.

- **Does things:** opens apps, websites and files, controls music, takes notes, sets reminders.
- **Answers:** from your own documents (PDF, DOCX, TXT) with sources, from web search, and with exact calculations.
- **Researches:** writes reports whose quotes are checked against their sources.

Conversations are saved and can be continued later. Quality has not been measured yet (Phase 9), and the small model makes mistakes.

- [Installation](docs/INSTALLATION_GUIDE.md)
- [Voice control](docs/VOICE_CONTROL.md)
- [Web app](docs/WEB_APP.md)
- [Project overview and phase tracker](docs/PROJECT_OVERVIEW.md)
- [How the agent works](docs/AGENT_WORKFLOW.md)
- Design details: [documents](docs/RAG_ARCHITECTURE.md), [memory](docs/MEMORY_DESIGN.md), [databases](docs/DATABASE_DESIGN.md)

```powershell
.\.venv\Scripts\Activate.ps1
python -m researchai.voice  # speak
python -m researchai.api    # web page
python -m researchai.main   # type
python -m pytest            # tests
```
