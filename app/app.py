import streamlit as st
import requests

API_URL = "http://127.0.0.1:8000"

st.set_page_config(page_title="RAG Copilot", layout="wide")
st.title("RAG Copilot (OpenAI + Chroma)")
st.caption("Index documents in /data and ask questions. Answers include sources.")

with st.sidebar:
    st.header("Index & Settings")

    llm_model = st.selectbox(
        "LLM model",
        ["gpt-4o-mini", "gpt-4.1-mini", "gpt-4o"],
        index=0,
        key="llm_model_select",
    )
    st.caption(f"Selected model: `{llm_model}`")

    embed_model = "text-embedding-3-small"

    if st.button("Index documents", key="index_button"):
        with st.spinner("Indexing..."):
            try:
                r = requests.post(
                    f"{API_URL}/index",
                    json={"chunk_size": 900, "overlap": 150, "embed_model": embed_model},
                    timeout=300,
                )
            except requests.RequestException as e:
                st.error(f"Kunde inte nå API:t: {e}")
                st.stop()

            if not r.ok:
                st.error(f"API error {r.status_code} (index)")
                st.code(r.text)
                st.stop()

            stats = r.json()["stats"]

        st.success(
            f"Done! Total files: {stats['files_total']} | Indexed: {stats['files_indexed']} | "
            f"Skipped: {stats['files_skipped']} | Removed: {stats['files_removed']} | "
            f"Chunks added: {stats['chunks_added']}"
        )

    k = st.slider("Number of chunks to retrieve (k)", 2, 10, 5, key="k_slider")


# Chat history
if "messages" not in st.session_state:
    st.session_state.messages = []

chat_box = st.container()
with chat_box:
    for m in st.session_state.messages:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])

question = st.chat_input("Type a question and press Enter…", key="main_chat_input")

if question:
    st.session_state.messages.append({"role": "user", "content": question})

    with chat_box:
        with st.chat_message("user"):
            st.markdown(question)

        with st.chat_message("assistant"):
            with st.spinner("Retrieving sources & generating..."):
                try:
                    r = requests.post(
                        f"{API_URL}/answer",
                        json={
                            "question": question,
                            "k": k,
                            "model": llm_model,
                            "embed_model": embed_model,
                        },
                        timeout=120,
                    )
                except requests.RequestException as e:
                    st.error(f"Kunde inte nå API:t: {e}")
                    st.stop()

                if not r.ok:
                    st.error(f"API error {r.status_code} (answer)")
                    st.code(r.text)
                    st.stop()

                data = r.json()

            ans = data["answer"]
            ctx = data["sources"]
            st.markdown(ans)

    st.session_state.messages.append({"role": "assistant", "content": ans})
    st.session_state["last_sources"] = ctx
    st.rerun()

if "last_sources" in st.session_state:
    with st.expander("Sources (latest answer)", expanded=False):
        for i, c in enumerate(st.session_state["last_sources"], start=1):
            loc = f"chunk={c.get('chunk_index')} chars={c.get('start_char')}-{c.get('end_char')}"
            st.markdown(f"**SOURCE {i}** — `{c['source']}` ({loc})")
            st.caption(f"distance: {c['distance']:.3f}")
            st.write(c.get("text", ""))
            st.divider()
