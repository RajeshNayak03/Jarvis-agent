# ResearchAI Agent

A Python research assistant, built in phases. **Current state:** a terminal agent using a local LLM and four tools: a calculator, a document reader (PDF, DOCX, TXT), web search and a search of earlier chats. Conversations are saved and can be continued later.

- [Installation](docs/INSTALLATION_GUIDE.md)
- [Project overview and phase tracker](docs/PROJECT_OVERVIEW.md)
- [Planned workflow](docs/AGENT_WORKFLOW.md)

```powershell
.\.venv\Scripts\Activate.ps1
python -m researchai.main   # chat
python -m pytest            # tests
```
