"""The left side: chats, documents and settings."""

from pathlib import Path

import streamlit as st
from backend import call, plain
from library import library

SHOWN_CHATS = 15


def open_conversation(number: int | None) -> bool:
    messages = call("GET", f"/conversations/{number}") if number else []
    if messages is not None:
        st.session_state.update(conversation=number, messages=messages)
    return messages is not None


@st.dialog("Settings", icon=":material/settings:")
def settings() -> None:
    if not (now := call("GET", "/settings")):
        return
    st.markdown(f"**Model** · {plain(now['model'])}")
    st.caption("It runs on this computer with Ollama. To change it, edit LLM_MODEL in the .env file.")
    st.markdown(f"**Web search** · {'Your own Tavily key' if now['own_search_key'] else 'Shared free limit'}")
    st.caption(
        "Search questions go to Tavily over the internet. After reading your documents, the agent asks you first."
        + ("" if now["own_search_key"] else " The shared limit can run out. A free TAVILY_API_KEY in .env avoids that.")
    )
    st.markdown("**Your data**")
    st.caption("Chats, documents and reports are saved in this folder:")
    st.code(now["data_folder"], language=None, wrap_lines=True)
    st.markdown("**Account**")
    st.caption("There is no account or login. Only this computer can open the page.")
    st.caption("After a change in .env, start the app again.")


def sidebar(busy: bool) -> None:
    state = st.session_state
    st.logo(Path(__file__).with_name("logo.svg"), size="large", icon_image=Path(__file__).with_name("icon.svg"))
    with st.sidebar, st.container(key="side"):
        if st.button("New chat", key="new", icon=":material/edit_square:", type="primary", disabled=busy, width="stretch"):
            open_conversation(None)
        st.button(
            "Document library", key="library", icon=":material/folder_open:", width="stretch", disabled=busy,
            on_click=library,
        )
        with st.container(gap="xxsmall"):
            for document in (call("GET", "/documents") or [])[:5]:
                icon = {"ready": "description", "waiting": "schedule", "skipped": "warning"}[document["status"]]
                st.caption(f":material/{icon}: {plain(document['name'])}")

        wanted = st.text_input(
            "Search chats", key="search", type="search", live="300ms", placeholder="Search chats",
            label_visibility="collapsed",
        ).casefold()
        chats = [chat for chat in call("GET", "/conversations") or [] if wanted in chat["title"].casefold()]
        st.caption("Results" if wanted else "Recent")
        with st.container(gap=None, key="chats"):
            for chat in chats if wanted else chats[:SHOWN_CHATS]:
                clicked = st.button(
                    plain(chat["title"]), key=f"chat{chat['id']}", disabled=busy, width="stretch", wrap=False,
                    type="secondary" if chat["id"] == state.conversation else "tertiary",
                )
                if clicked and open_conversation(chat["id"]):
                    st.rerun()  # marks the open chat in this list
            if not chats:
                st.caption("No chat has these words in its title." if wanted else "Your chats appear here.")
        with st.container(key="account"):
            st.button(
                "This computer · Settings", key="settings", icon=":material/account_circle:", type="tertiary",
                width="stretch", on_click=settings,
            )
