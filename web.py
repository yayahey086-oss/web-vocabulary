"""網頁版介面（Streamlit）。執行方式：streamlit run web.py"""

from __future__ import annotations

from html import escape
from pathlib import Path
import re

import streamlit as st

from cleaner import extract_candidates, load_text, load_word_list, parse_word_lines
from enricher import NOT_FOUND_DEFINITION, enrich_candidates
from exporter import EXPORT_FORMATS, append_learned_words, export_to_bytes
from main import DEFAULT_INPUT_PATH, DEFAULT_LEARNED_PATH, DEFAULT_STOPWORDS_PATH
from picker import word_picker

CARD_CSS = """<style>
.vc summary{list-style:none;cursor:pointer;padding:18px 20px;font:600 1.5rem Georgia,serif}
.vc summary::-webkit-details-marker{display:none}
.vc{background:#fffdf5;color:#1f2a44;border:1px solid #c9d3e6;border-top:6px solid #d64550;
    border-radius:6px;margin-bottom:14px;overflow-wrap:anywhere}
.vc small{display:block;font:400 .9rem sans-serif;color:#5b6784}
.vc div{padding:0 20px 16px;border-top:1px solid #9fb4dd}
.vc summary:focus-visible{outline:3px solid #3b6fd4}
</style>"""


def read_upload(file) -> str:
    return file.getvalue().decode("utf-8-sig", errors="replace")


def upload_words(file) -> set[str]:
    return parse_word_lines(read_upload(file))


def load_fixes() -> dict[str, list[str]]:
    """讀取人工修正，每行格式：單字=中文詞義|/音標/（兩項都可單獨填）"""
    path = DEFAULT_LEARNED_PATH.with_name("fixes.txt")
    if not path.exists():
        return {}
    fixes = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.replace("＝", "=").replace("｜", "|")  # 全形符號也接受
        if "=" in line and not line.startswith("#"):
            word, value = line.split("=", 1)
            fixes[word.strip().lower()] = [part.strip() for part in value.split("|")]
    return fixes


# 詞性對應到字典裡的縮寫
POS_TAGS = {"noun": ("n.",), "verb": ("v.", "vt.", "vi."), "adjective": ("a.", "adj."), "adverb": ("ad.", "adv.")}


@st.cache_data
def load_dictionary() -> dict[str, list[str]]:
    """讀取離線英漢字典 data/dict.tsv（資料來自開源的 ECDICT）"""
    path = DEFAULT_LEARNED_PATH.with_name("dict.tsv")
    if not path.exists():
        return {}
    entries = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        word, meanings = line.split("\t", 1)
        entries[word] = meanings.split("|")
    return entries


def offline_zh(word: str, pos: str) -> str:
    """優先挑和詞性相同的那一行，取前兩個中文意思"""
    lines = load_dictionary().get(word.lower())
    if not lines:
        return ""
    line = next((x for x in lines if x.startswith(POS_TAGS.get(pos, ()))), lines[0])
    meaning = re.sub(r"\(.*?\)|（.*?）|\[.*?\]|<.*?>", "", line.split(".", 1)[1])
    parts = [p.strip() for p in re.split(r"[,，;；]", meaning) if p.strip()]
    return "、".join(parts[:2])


def card_html(card: dict[str, str]) -> str:
    source = card.get("example_source", "文章")
    c = {k: escape(v) for k, v in card.items()}
    return (
        f"<details class='vc'><summary>{c['lemma']}<small>{c['phonetic']}　{c['zh_definition']}</small></summary>"
        f"<div><p><i>{c['pos']}</i></p><p>原文詞形：{c['original_word']}</p>"
        f"<p>{c['en_definition']}</p><p>例句（{escape(source)}）：{c['example']}</p></div></details>"
    )


st.set_page_config(page_title="VocabCard 單字卡產生器", page_icon="📇", layout="wide")
st.markdown(CARD_CSS, unsafe_allow_html=True)
st.title("📇 VocabCard 單字卡產生器")
st.write("貼上英文文章，挑出生字，做成單字卡。")

default_text = load_text(DEFAULT_INPUT_PATH) if DEFAULT_INPUT_PATH.exists() else ""
article_file = st.file_uploader("上傳文章（.txt），或直接在下面貼上", type="txt")
if article_file:
    default_text = read_upload(article_file)
text = st.text_area("英文文章", default_text, height=220)

with st.sidebar:
    st.header("設定")
    min_length = st.slider("單字最短字母數", 3, 12, 6)
    translate = st.toggle("中文詞義", True)
    skip_learned = st.toggle("略過已學過的單字", True)
    stop_file = st.file_uploader("停用詞表（沒上傳就用內建檔案）", type="txt")
    learned_file = st.file_uploader("已學單字（沒上傳就用內建檔案）", type="txt")
    delay = st.slider("API 間隔（秒）", 0.0, 2.0, 0.3, 0.1)
    timeout = st.slider("超時（秒）", 1.0, 5.0, 5.0, 0.5)
    export_format = st.selectbox("匯出格式", list(EXPORT_FORMATS), format_func=EXPORT_FORMATS.get)
    file_name = st.text_input("匯出檔名（不用打副檔名）", "flashcards")
    if not load_dictionary():
        st.error("找不到 data/dict.tsv，中文詞義無法顯示")
    st.caption(f"fixes.txt 已讀到 {len(load_fixes())} 個單字")

stopwords = upload_words(stop_file) if stop_file else load_word_list(DEFAULT_STOPWORDS_PATH)
learned = upload_words(learned_file) if learned_file else load_word_list(DEFAULT_LEARNED_PATH)

if st.button("找出生字", type="primary"):
    # 彎引號先轉成直引號，避免 couldn’t 被切出假單字
    st.session_state.candidates = extract_candidates(
        text.replace("’", "'"),
        min_length=min_length,
        stopwords=stopwords,
        learned_words=learned if skip_learned else None,
    )
    st.session_state.pop("cards", None)
candidates = st.session_state.get("candidates")
if candidates == []:
    st.info("沒有找到新單字。可以換一篇文章，或在左側關掉「略過已學過的單字」，再按一次「找出生字」。")
elif candidates:
    st.subheader(f"找到 {len(candidates)} 個單字，取消勾選不需要的")
    chosen = word_picker(candidates)
    if st.button(f"產生 {len(chosen)} 張單字卡", disabled=not chosen):
        bar = st.progress(0.0, "查詢中")
        st.session_state.cards = enrich_candidates(
            chosen,
            delay=delay,
            timeout=timeout,
            enable_translation=False,  # 中文改查離線字典
            show_progress=False,
            on_progress=lambda done, total, word: bar.progress(done / total, f"查詢中：{word}"),
        )
        if translate:
            for card in st.session_state.cards:
                card["zh_definition"] = offline_zh(card["lemma"], card["pos"])
        article_example = {c["lemma"]: c["example"] for c in chosen}
        for card in st.session_state.cards:
            card["example_source"] = "文章" if card["example"] == article_example[card["lemma"]] else "網路字典"
        bar.empty()

cards = st.session_state.get("cards")
if cards:
    fixes = load_fixes()
    cards = [dict(card) for card in cards]
    for card in cards:
        fix = fixes.get(card["lemma"])
        if fix:
            if fix[0]:
                card["zh_definition"] = fix[0]
            if len(fix) > 1 and fix[1].startswith("/"):
                card["phonetic"] = fix[1]
    st.subheader("你的單字卡")
    columns = st.columns(3)
    for i, card in enumerate(cards):
        columns[i % 3].markdown(card_html(card), unsafe_allow_html=True)

    try:
        data = export_to_bytes(cards, export_format)
    except ImportError as error:
        name = error.name or "openpyxl"
        st.error(f"缺少套件 {name}，請在專案資料夾的 cmd 執行：python -m pip install {name}")
        st.stop()
    left, right = st.columns(2)
    left.download_button(f"下載 {EXPORT_FORMATS[export_format]}", data, f"{Path(file_name).stem}.{export_format}")
    found = [c for c in cards if c["en_definition"] != NOT_FOUND_DEFINITION]
    if learned_file:
        # 網頁無法改你電腦上的原檔，所以讓你下載更新後的清單
        updated = sorted(learned | {c["lemma"] for c in found})
        right.download_button("下載更新後的已學單字", "\n".join(updated) + "\n", "learned_words.txt")
    elif right.button("把這些記為已學"):
        added = append_learned_words(found, DEFAULT_LEARNED_PATH)
        st.success(f"新增 {added} 個已學單字。查不到釋義的單字不會記入。")
