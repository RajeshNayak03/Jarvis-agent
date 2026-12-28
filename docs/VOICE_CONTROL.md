# Voice Control

```powershell
python -m researchai.voice
```

Wait for "I am ready", then say **"Jarvis"** and your command. Say "Jarvis, goodbye" or press `Ctrl+C` to stop.

## What you can say

| Say "Jarvis, ..." | What happens |
|---|---|
| open Notepad / open YouTube / open example.com | Opens any app in the Start menu, a known website or a web address |
| set a timer for 10 minutes | Announces when time is up |
| remind me to call Rahul at 5:30 pm | Speaks and shows the reminder |
| what are my reminders / cancel the reminder to call Rahul | Lists or cancels |
| add milk to my shopping list / read my shopping list | Text files in `data/notes` |
| take a note that the meeting is on Friday / read my notes | The same, in your notes |
| search Google for train times | Opens Google in the browser |
| what time is it | Speaks the time and date |
| what is 15 percent of 640 | Calculated by Python, not guessed |
| research customer returns policy | Creates a report in `data/reports`, which takes a few minutes |
| any other question | Answered by the model, using your documents when they match |

You can join commands: "open Notepad and remind me to call Rahul at 5:30".

## How it works

```mermaid
flowchart LR
    A[Microphone] --> B[Detect speech]
    B --> C[Whisper: speech to text]
    C --> D{Starts with Jarvis?}
    D -->|No| X[Forget it]
    D -->|Yes| E{Clear command?}
    E -->|Yes| F[Run the tool at once]
    E -->|No| G[Agent and LLM]
    F --> H[Windows voice speaks]
    G --> H
```

Clear commands skip the LLM, so they are quick and reliable. They still pass through the tool list, argument checks, policy and audit log.

| Part | Technology |
|---|---|
| Speech to text | Whisper base (int8) through `onnx-asr`, on this computer |
| Speaking | The voice built into Windows |
| Wake word | The start of the recognised text is compared with "Jarvis" |

To change the name, edit `WAKE_WORD` in `researchai/voice.py`. Choose a common word that is easy to recognise.

## Privacy and safety

- While it runs, the microphone is always on. Speech is converted to text on this computer, and sentences without the wake word are not shown or saved.
- **Anyone nearby can give commands**, and so can a video that says the name. It does not recognise your voice in particular.
- It can open apps, but it cannot click inside them, delete files, send messages, make payments or run system commands.
- Notes, reminders and chats are stored unencrypted in `data`.
- If the model wants to search the web after private text was read, it asks aloud and needs a clear "yes".

## Limits

- Reminders only work while the program is running. Missed ones are announced at the next start.
- It cannot hear you while it is speaking.
- English only.
- The model needs about 3 GB of free memory. With less, answers can take minutes.
