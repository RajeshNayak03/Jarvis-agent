"""The web page. It only talks to the backend and contains no agent logic.

Start both with: python -m researchai.api
"""

from datetime import datetime
from pathlib import Path

import streamlit as st
from backend import call, plain, request, show
from copy_button import copy_button
from library import TYPES, upload
from progress import show_stages
from report import is_report, show_report, show_sources
from sidebar import sidebar

HERE = Path(__file__).parent
CHAT, RESEARCH = "Chat", "Research report"
EXAMPLES = {
    CHAT: {
        ":material/calculate: What is 18.5% of 72,340?": "What is 18.5% of 72,340?",
        ":material/school: Explain how solar panels work": "Explain simply how solar panels work",
        ":material/description: What do my documents say about refunds?": "What do my documents say about refunds?",
        ":material/alarm: Remind me in 20 minutes to stretch": "Remind me in 20 minutes to stretch",
    },
    RESEARCH: {
        ":material/solar_power: Benefits and limits of home solar panels": "Benefits and limits of home solar panels",
        ":material/psychology: How sleep affects learning": "How sleep affects learning and memory",
        ":material/electric_car: Electric cars compared with petrol cars": "Running costs of electric cars compared with petrol cars",
        ":material/menu_book: Compare the main points in my documents": "Compare the main points in my documents",
    },
}


def send(text: str) -> None:
    path, body = ("/research", {"topic": text}) if state.mode == RESEARCH else ("/chat", {"text": text})
    body |= {"conversation_id": state.conversation, "documents": state.chosen}
    if state.mode == RESEARCH and len(text) < 3:
        started, problem = None, "Use at least 3 characters for a topic."
    else:
        started, problem = request("POST", path, json=body)
    if problem:
        state.update(problem=problem, restore=text)
    else:
        state.messages.append({"role": "user", "content": text})
        state.job = started["job_id"]
    st.rerun()


def welcome() -> None:
    hour = datetime.now().hour
    greeting = "Good morning" if 4 < hour < 12 else "Good afternoon" if 11 < hour < 18 else "Good evening"
    with st.container(key="welcome"):
        st.title(f"{greeting}. What would you like to know?", anchor=False)
        if state.mode == RESEARCH:
            st.markdown("A report collects exact quotes for your topic, names every source, and takes a few minutes.")
        else:
            st.markdown("Ask a question, check your documents, or give a command.")
        with st.container(key="examples"), st.grid(2, min_column_width=260, gap="small"):
            for number, (label, text) in enumerate(EXAMPLES[state.mode].items()):
                if st.button(label, key=f"example{number}", width="stretch", wrap=True):
                    send(text)


def show_message(number: int, message: dict) -> None:
    if message["role"] == "user":
        with (
            st.container(key=f"user-{number}", horizontal_alignment="right"),
            st.chat_message("user", avatar=":material/person:", width="content"),
        ):
            show(message["content"])
        return
    with st.container(key=f"assistant-{number}"), st.chat_message("assistant", avatar=str(HERE / "icon.svg")):
        if message.get("steps"):
            show_stages(st.status("What I did", type="compact", state="complete"), message["steps"], finished=True)
        if message.get("failed"):
            st.error(message["content"], icon=":material/error:")
            return
        if is_report(message["content"]):
            show_report(message["content"], number)
        else:
            show(message["content"])
        if message.get("sources"):
            with st.expander(f"Sources ({len(message['sources'])})", icon=":material/link:"):
                show_sources(message["sources"])
        copy_button(message["content"], key=f"copy-{state.conversation}-{number}")


@st.fragment(run_every=0.7)
def follow_job() -> None:
    """Show what the backend is doing now. Only this part of the page is refreshed."""
    job = call("GET", f"/jobs/{state.job}")
    if job is None:
        if st.button("Continue", key="continue"):
            state.job = None
            st.rerun()
        return
    if job["status"] != "running":
        state.messages.append({
            "role": "assistant", "content": job["answer"], "sources": job["sources"],
            "steps": job["progress"], "failed": job["status"] == "failed",
        })
        state.update(job=None, conversation=job["conversation_id"])
        st.rerun()
    with st.container(key="assistant-now"), st.chat_message("assistant", avatar=str(HERE / "icon.svg")):
        show_stages(st.status(":shimmer[Working on it]", type="compact", expanded=True), job["progress"], finished=False)
        if job["question"]:
            with st.container(border=True, key="approval"):
                st.markdown("**Your answer is needed** :material/front_hand:")
                st.text(job["question"])
                with st.container(horizontal=True):
                    for label, allow in (("Yes", True), ("No", False)):
                        if st.button(label, key=f"answer-{label}", type="primary" if allow else "secondary"):
                            call("POST", f"/jobs/{state.job}/approval", json={"allow": allow})


st.set_page_config(page_title="ResearchAI", page_icon=str(HERE / "icon.svg"))
st.html(HERE / "style.css")
state = st.session_state
if "messages" not in state:
    state.update(conversation=None, messages=[], job=None, chosen=[], uploads=0, mode=CHAT)
busy = state.job is not None
if "restore" in state:  # sending failed, so the typed text comes back
    state.prompt = state.pop("restore")

sidebar(busy)

with st.bottom:
    with st.container(horizontal=True, vertical_alignment="center"):
        st.segmented_control(
            "Mode", [CHAT, RESEARCH], key="mode", required=True, disabled=busy, label_visibility="collapsed",
            format_func={CHAT: ":material/chat: Chat", RESEARCH: ":material/lab_research: Research report"}.get,
        )
        if state.chosen:
            label = plain(state.chosen[0]) if len(state.chosen) == 1 else f"{len(state.chosen)} documents"
            if st.button(
                f"Only {label}", key="use-all", icon=":material/close:", type="tertiary", disabled=busy,
                help="Use all documents again",
            ):
                state.chosen = []
                st.rerun()
    prompt = st.chat_input(
        "Name a topic to research" if state.mode == RESEARCH else "Ask a question or give a command",
        key="prompt", disabled=busy, max_chars=500 if state.mode == RESEARCH else 4000,
        accept_file="multiple", file_type=TYPES,
    )

if not state.messages:
    welcome()
for number, message in enumerate(state.messages):
    show_message(number, message)

if "problem" in state:
    st.error(state.pop("problem"), icon=":material/error:")
for name, problem in state.pop("attached", []):
    if problem:
        st.error(f"{plain(name)}: {plain(problem)}", icon=":material/error:")
    else:
        st.toast(f"{plain(name)} was added to your documents.", icon=":material/check_circle:")

if prompt:
    text = prompt.text.strip()
    if prompt.files:
        state.attached = upload(prompt.files)
        added = [name for name, problem in state.attached if not problem]
        state.chosen = added or state.chosen  # a question about an attached file is about that file
        if len(added) < len(prompt.files) or not text:
            if text:
                state.restore = text
            st.rerun()
    if text:
        send(text)

if busy:
    follow_job()
