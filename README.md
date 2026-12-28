# ResearchAI Agent

A voice-controlled assistant for Windows, built in phases. Say "Jarvis" and a command. **Current state:** an agent using a local LLM that answers from your own documents (PDF, DOCX, TXT) and names its sources. It can also calculate, search the web and search earlier chats. Conversations are saved and can be continued later.

- [Installation](docs/INSTALLATION_GUIDE.md)
- [Voice control](docs/VOICE_CONTROL.md)
- [Project overview and phase tracker](docs/PROJECT_OVERVIEW.md)
- [Planned workflow](docs/AGENT_WORKFLOW.md)

```powershell
.\.venv\Scripts\Activate.ps1
python -m researchai.voice  # speak
python -m researchai.main   # type
python -m pytest            # tests
```
