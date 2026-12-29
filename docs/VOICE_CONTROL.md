# Voice Control

```powershell
python -m researchai.voice
```

Wait for "I am ready", then say **"Jarvis"** and your command. Say "Jarvis, goodbye" or press `Ctrl+C` to stop.

## Start with Windows

```powershell
python -m researchai.autostart on
python -m researchai.autostart off
```

When it is on, Jarvis starts in a minimised window about 20 seconds after you sign in. **The microphone is then on whenever you are signed in.** Close the window to stop it until the next sign-in. If you move the project folder, run `on` again.

## What you can say

| Say "Jarvis, ..." | What happens |
|---|---|
| open Notepad / open YouTube / open example.com | Opens any app in the Start menu, a known website or a web address |
| open Spotify and play music / play music | Starts the music that was last open in Spotify |
| play Believer on Spotify / on YouTube | Shows the search results; you press play |
| pause / next song / previous song / volume up / volume down | Controls the music |
| close Notepad | Like clicking X, so the app can still ask you to save |
| open Notepad and type hello everyone / type hello everyone | Types in that app, or in the window in front. It never presses Enter |
| open my downloads / open the units folder / open the resume file | Opens a folder, or the newest matching document, picture or media file |
| take a screenshot | Saves a picture in `data/screenshots` |
| lock my computer | Locks the screen |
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

After each command it listens for 8 more seconds, and you can give the next one **without** saying "Jarvis". After that, say "Jarvis" again. After commands about music it always needs "Jarvis", so that songs are not taken as commands. If you see `(I heard speech, but it did not start with "Jarvis".)`, the name was missing or misheard.

## When it mishears a name

If an app, file or folder is not found, it looks for names that **sound** similar and asks, for example, "Did you mean Notepad?". Answer "yes" and it does it, and remembers it for next time in `data/corrections.json`. Delete a line there if it learned something wrong. Without a clear "yes" it does nothing.

## Test it with your own voice

```powershell
python -m researchai.voice_test
```

It asks you to read 15 sentences and plays each one back so you can confirm it, then shows how many each speech model understood. Nothing is opened. The recordings stay in `data/voice_test`. Use `--again` to record them again. To change the model, edit `SPEECH_MODEL` in `researchai/voice.py`.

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
| Speech to text | Whisper base through `onnx-asr`, on this computer. Parakeet 0.6b v2 (NVIDIA, CC-BY-4.0) can be chosen instead |
| Speaking | The voice built into Windows |
| Wake word | The start of the recognised text is compared with "Jarvis" |

To change the name, edit `WAKE_WORD` in `researchai/voice.py`. Choose a common word that is easy to recognise.

## Privacy and safety

- While it runs, the microphone is always on. Speech is converted to text on this computer, and sentences without the wake word are not shown or saved. The exception is the 8 seconds after a command, when **anything** it hears is treated as a command, including music and other people. To turn this off, change the line that starts with `self._follow_up = not` to `self._follow_up = False` in `researchai/voice.py`.
- **Anyone nearby can give commands**, and so can a video that says the name. It does not recognise your voice in particular.
- It can open and close apps, type text, open files and control music. It cannot click buttons, delete files, send messages, make payments or run system commands.
- It refuses to type in a terminal or code editor, and does not open programs or scripts as files.
- Notes, reminders and chats are stored unencrypted in `data`.
- If the model wants to search the web after private text was read, it asks aloud and needs a clear "yes".

## Limits

- Reminders only work while the program is running. Missed ones are announced at the next start.
- It cannot hear you while it is speaking.
- English only.
- Loud music or video can hide your voice.
- The model needs about 3 GB of free memory. With less, answers can take minutes.
