"""A button that copies an answer. Streamlit only has one for code."""

import streamlit as st

_button = st.components.v2.component(
    "copy_answer",
    html="""
<button type="button" aria-live="polite">Copy</button>
""",
    css="""
button {
  background: none; border: 1px solid transparent; border-radius: 8px; padding: 0.2rem 0.6rem;
  color: var(--st-text-color); opacity: 0.7; font: 0.85rem var(--st-font); cursor: pointer;
  transition: opacity 0.15s, border-color 0.15s;
}
button:hover, button:focus-visible { opacity: 1; border-color: var(--st-border-color); }
button:focus-visible { outline: 2px solid var(--st-link-color); }
""",
    js="""
export default function ({ data, parentElement }) {
  const button = parentElement.querySelector("button")
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(data.text)
      button.textContent = "Copied"
    } catch {
      button.textContent = "Could not copy"
    }
    setTimeout(() => { button.textContent = "Copy" }, 1500)
  }
}
""",
)


def copy_button(text: str, key: str) -> None:
    _button(data={"text": text}, key=key, height="content")
