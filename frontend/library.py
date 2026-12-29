"""The document library: add, check, choose and remove documents."""

from urllib.parse import quote

import streamlit as st
from backend import call, plain, request

TYPES = ["pdf", "docx", "txt"]
STATUS = {
    "ready": ":green-badge[:material/check: Ready]",
    "waiting": ":gray-badge[:material/schedule: Prepared with your next question]",
    "skipped": ":orange-badge[:material/warning: Cannot be searched]",
}


def upload(files) -> list[tuple[str, str]]:
    """Add files to the library. Returns each name with its problem, or "" if it was added."""
    return [
        (file.name, request("PUT", f"/documents/{quote(file.name, safe='')}", content=file.getvalue())[1])
        for file in files
    ]


@st.dialog("Document library", width=680, icon=":material/folder_open:", on_dismiss="rerun")
def library() -> None:
    state = st.session_state
    # A new key empties the box after each upload, so a file is never sent twice.
    if files := st.file_uploader(
        "Add documents", type=TYPES, accept_multiple_files=True, key=f"files{state.uploads}",
        help="Files stay on this computer.",
    ):
        with st.spinner("Checking the files"):
            state.upload_results = upload(files)
        state.uploads += 1
        st.rerun(scope="fragment")
    for name, problem in state.pop("upload_results", []):
        if problem:
            st.error(f"{plain(name)}: {plain(problem)}", icon=":material/error:")
        else:
            st.success(f"{plain(name)} was added.", icon=":material/check_circle:")

    documents = call("GET", "/documents")
    if documents is None:
        return
    if not documents:
        state.chosen = []
        st.caption("No documents yet. Add a file above, then ask a question about it.")
        return
    st.caption("Tick documents to use only those. With none ticked, answers can use all of them.")
    chosen = []
    for document in documents:
        name = document["name"]
        with st.container(border=True, horizontal=True, vertical_alignment="center", key=f"row-{name}"):
            with st.container(gap=None):
                if st.checkbox(plain(name), value=name in state.chosen, key=f"use-{name}"):
                    chosen.append(name)
                st.markdown(f"{STATUS[document['status']]} :gray-badge[{size(document['bytes'])}]")
                if document["reason"]:
                    st.text(document["reason"])
            with st.popover("", icon=":material/delete:", type="tertiary", key=f"remove-{name}"):
                st.text(f"Delete {name} from the library? This cannot be undone.")
                if st.button("Delete", type="primary", key=f"delete-{name}") and call(
                    "DELETE", f"/documents/{quote(name, safe='')}"
                ) is not None:
                    st.rerun(scope="fragment")
    state.chosen = chosen


def size(count: int) -> str:
    return f"{count / 1_000_000:.1f} MB" if count >= 1_000_000 else f"{max(1, round(count / 1000))} KB"
