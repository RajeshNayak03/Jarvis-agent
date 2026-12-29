"""Shows a research report as a document, with contents, sources and a download."""

import re

import streamlit as st
from backend import plain, show

UNCHECKED = " (written by the model, not checked)"
MARK = "\n## Executive summary" + UNCHECKED
WEB_ADDRESS = re.compile(r"https?://[^\s<>()\[\]\\`]+")
ICONS = {
    "Executive summary": "summarize",
    "Research objectives": "target",
    "Main findings and evidence": "format_quote",
    "Conclusion": "flag",
    "Limitations": "warning",
    "Sources": "link",
}


def is_report(text: str) -> bool:
    return text.startswith("# ") and MARK in text


def split_report(text: str) -> tuple[str, str, list[tuple[str, str]]]:
    """The title, the line under it, and each section as (heading, text)."""
    top, *parts = re.split(r"^## ", text, flags=re.MULTILINE)
    title, _, created = top.partition("\n")
    sections = [part.partition("\n") for part in parts]
    return title.removeprefix("# "), created.strip(" *\n"), [(head, body.strip()) for head, _, body in sections]


def show_report(text: str, number: int) -> None:
    title, created, sections = split_report(text)
    with st.container(border=True, key=f"report-{number}"):
        st.header(plain(title), anchor=False)
        st.caption(plain(created))  # the model can imitate a report, so this line is not trusted
        with st.container(horizontal=True, vertical_alignment="center"):
            quotes = len(re.findall(r'^- ".*\[\d+\]$', text, re.MULTILINE))
            sources = len(re.findall(r"^\d+\. ", dict(sections).get("Sources", ""), re.MULTILINE))
            st.badge(f"{quotes} checked quote{'s' * (quotes != 1)}", icon=":material/format_quote:", color="green")
            st.badge(f"{sources} source{'s' * (sources != 1)}", icon=":material/link:", color="gray")
            st.download_button(
                "Download",
                text,
                file_name="-".join(re.findall(r"\w+", title.lower()))[:60] + ".md",
                mime="text/markdown",
                key=f"download-{number}",
                icon=":material/download:",
                size="small",
                on_click="ignore",
            )
        with st.expander("Contents", icon=":material/toc:", expanded=True):
            st.markdown("\n".join(
                f"{n}. [{plain(head.removesuffix(UNCHECKED))}](#report-{number}-{n})"
                for n, (head, _) in enumerate(sections, 1)
            ))
        for n, (head, body) in enumerate(sections, 1):
            name = head.removesuffix(UNCHECKED)
            icon = f":material/{ICONS[name]}:" if name in ICONS else None
            st.subheader(plain(name), anchor=f"report-{number}-{n}", icon=icon)
            if head.endswith(UNCHECKED):
                st.badge("Written by the model, not checked", icon=":material/info:", color="orange")
            if name == "Sources":
                show_sources(re.findall(r"^\d+\. .*", body, re.MULTILINE) or [body])
            else:
                show(body)


def show_sources(sources: list[str]) -> None:
    for source in sources:
        number, _, address = source.rpartition(". ") if re.match(r"\d+\. ", source) else ("", "", source)
        if WEB_ADDRESS.fullmatch(address):
            st.markdown(f"{number and f'**{number}** · '}<{address}>")  # keeps the report's own numbers
        else:
            st.text(source)
