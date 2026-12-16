# 檔案說明：這支程式是什麼、怎麼執行
"""網頁版介面（Streamlit）。執行方式：streamlit run web.py"""

# 讓型別標註（如 dict[str, str]）在舊版 Python 也能用
from __future__ import annotations

# escape：把 < > 等符號轉成純文字，避免文章內容破壞網頁
from html import escape
# Path：用來處理檔案路徑
from pathlib import Path
import re

# Streamlit：用 Python 做網頁的套件，簡稱 st
import streamlit as st

# 組內的 cleaner.py：篩選單字、讀文章、讀單字清單
from cleaner import extract_candidates, load_text, load_word_list, parse_word_lines
# enricher.py：查字典和翻譯；NOT_FOUND_DEFINITION 是「查無釋義」的文字
from enricher import NOT_FOUND_DEFINITION, enrich_candidates
# exporter.py：匯出多種格式、記錄已學單字
from exporter import EXPORT_FORMATS, append_learned_words, export_to_bytes
# 沿用 main.py 設定好的三個檔案路徑
from main import DEFAULT_INPUT_PATH, DEFAULT_LEARNED_PATH, DEFAULT_STOPWORDS_PATH
# picker.py：支援全選和 Shift 選取的清單
from picker import word_picker

# 單字卡的外觀設定（CSS）。.vc 是卡片的類別名稱
# 第1行：拿掉預設三角形、滑鼠變手指、設定內距和字型
# 第2行：同樣是拿掉三角形（給 Chrome、Safari）
# 第3、4行：底色、文字色、邊框、上方紅線、圓角、卡片間距、長字換行
# 下一行：音標小字的樣式
# 再下一行：背面區塊的內距和分隔線
# 最後：用鍵盤選到卡片時顯示藍框
CARD_CSS = """<style>
.vc summary{list-style:none;cursor:pointer;padding:18px 20px;font:600 1.5rem Georgia,serif}
.vc summary::-webkit-details-marker{display:none}
.vc{background:#fffdf5;color:#1f2a44;border:1px solid #c9d3e6;border-top:6px solid #d64550;
    border-radius:6px;margin-bottom:14px;overflow-wrap:anywhere}
.vc small{display:block;font:400 .9rem sans-serif;color:#5b6784}
.vc div{padding:0 20px 16px;border-top:1px solid #9fb4dd}
.vc summary:focus-visible{outline:3px solid #3b6fd4}
</style>"""


# 把上傳的檔案轉成文字
def read_upload(file) -> str:
    # utf-8-sig 可以處理記事本存檔時多加的標記
    return file.getvalue().decode("utf-8-sig", errors="replace")


# 把上傳的單字表轉成不重複的集合
def upload_words(file) -> set[str]:
    # 每行取開頭的英文單字，忽略後面的音標和中文
    return parse_word_lines(read_upload(file))


# 讀取 data/fixes.txt 裡的人工修正
def load_fixes() -> dict[str, list[str]]:
    """讀取人工修正，每行格式：單字=中文詞義|/音標/（兩項都可單獨填）"""
    # fixes.txt 和已學清單放在同一個資料夾
    path = DEFAULT_LEARNED_PATH.with_name("fixes.txt")
    # 沒有這個檔案就不修正
    if not path.exists():
        return {}
    # 準備一個字典：單字 → 修正內容
    fixes = {}
    # 一行一行讀
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.replace("＝", "=").replace("｜", "|")  # 全形符號也接受
        # 只處理有等號、不是註解的行
        if "=" in line and not line.startswith("#"):
            # 等號左邊是單字，右邊是中文
            word, value = line.split("=", 1)
            # 用 | 分開中文詞義和音標
            fixes[word.strip().lower()] = [part.strip() for part in value.split("|")]
    # 回傳整理好的修正表
    return fixes


# 詞性對應到字典裡的縮寫
# 把字典網站的詞性名稱對應到離線字典的縮寫
POS_TAGS = {"noun": ("n.",), "verb": ("v.", "vt.", "vi."), "adjective": ("a.", "adj."), "adverb": ("ad.", "adv.")}


# 讓字典只讀一次，之後重複使用
@st.cache_data
# 讀取離線英漢字典
def load_dictionary() -> dict[str, list[str]]:
    """讀取離線英漢字典 data/dict.tsv（資料來自開源的 ECDICT）"""
    # 字典檔位置
    path = DEFAULT_LEARNED_PATH.with_name("dict.tsv")
    # 找不到檔案就回傳空字典
    if not path.exists():
        return {}
    # 單字 → 多行解釋
    entries = {}
    # 一行一個單字
    for line in path.read_text(encoding="utf-8").splitlines():
        # Tab 左邊是單字，右邊是解釋
        word, meanings = line.split("\t", 1)
        # 用 | 分開不同詞性
        entries[word] = meanings.split("|")
    # 回傳整本字典
    return entries


# 查一個單字的中文
def offline_zh(word: str, pos: str) -> str:
    """優先挑和詞性相同的那一行，取前兩個中文意思"""
    lines = load_dictionary().get(word.lower())
    # 查不到回傳空字串
    if not lines:
        return ""
    # 挑詞性相同的那行，沒有就用第一行
    line = next((x for x in lines if x.startswith(POS_TAGS.get(pos, ()))), lines[0])
    # 刪掉括號裡的補充說明
    meaning = re.sub(r"\(.*?\)|（.*?）|\[.*?\]|<.*?>", "", line.split(".", 1)[1])
    # 用逗號或分號切開各個意思
    parts = [p.strip() for p in re.split(r"[,，;；]", meaning) if p.strip()]
    # 取前兩個，用頓號連接
    return "、".join(parts[:2])


# 函式：把一張卡片的資料轉成網頁語法（HTML）
def card_html(card: dict[str, str]) -> str:
    # 例句的來源：網路字典或文章
    source = card.get("example_source", "文章")
    # 每個欄位都先做 escape
    c = {k: escape(v) for k, v in card.items()}
    # details/summary 是 HTML 內建的展開功能：summary 是正面，點了才顯示背面
    # 依序放單字、音標、中文釋義、詞性、英文釋義、例句
    return (
        f"<details class='vc'><summary>{c['lemma']}<small>{c['phonetic']}　{c['zh_definition']}</small></summary>"
        f"<div><p><i>{c['pos']}</i></p><p>原文詞形：{c['original_word']}</p>"
        f"<p>{c['en_definition']}</p><p>例句（{escape(source)}）：{c['example']}</p></div></details>"
    )


# 設定瀏覽器分頁標題、圖示，版面用寬版
st.set_page_config(page_title="VocabCard 單字卡產生器", page_icon="📇", layout="wide")
# 把 CSS 放進網頁；unsafe_allow_html 代表允許使用 HTML
st.markdown(CARD_CSS, unsafe_allow_html=True)
# 網頁大標題
st.title("📇 VocabCard 單字卡產生器")
# 標題下方的說明文字
st.write("貼上英文文章，挑出生字，做成單字卡。")

# 如果範例文章存在就讀進來，否則留空白
default_text = load_text(DEFAULT_INPUT_PATH) if DEFAULT_INPUT_PATH.exists() else ""
# 上傳文章的按鈕
article_file = st.file_uploader("上傳文章（.txt），或直接在下面貼上", type="txt")
# 有上傳檔案的話
if article_file:
    # 用檔案內容取代預設文章
    default_text = read_upload(article_file)
# 文章輸入框，使用者輸入的內容存在 text
text = st.text_area("英文文章", default_text, height=220)

# 以下縮排的元件放在左側欄
with st.sidebar:
    # 側欄標題
    st.header("設定")
    # 拉桿：範圍 3 到 12，預設 6
    min_length = st.slider("單字最短字母數", 3, 12, 6)
    # 開關：要不要中文翻譯，預設開
    translate = st.toggle("中文詞義", True)
    # 開關：要不要略過已學單字，預設開
    skip_learned = st.toggle("略過已學過的單字", True)
    # 上傳停用詞表
    stop_file = st.file_uploader("停用詞表（沒上傳就用內建檔案）", type="txt")
    # 上傳已學單字表
    learned_file = st.file_uploader("已學單字（沒上傳就用內建檔案）", type="txt")
    # 每次查詢之間等幾秒
    delay = st.slider("API 間隔（秒）", 0.0, 2.0, 0.3, 0.1)
    # 一次查詢最多等幾秒
    timeout = st.slider("超時（秒）", 1.0, 5.0, 5.0, 0.5)
    # 下拉選單：選匯出格式
    export_format = st.selectbox("匯出格式", list(EXPORT_FORMATS), format_func=EXPORT_FORMATS.get)
    # 檔名，副檔名由格式決定
    file_name = st.text_input("匯出檔名（不用打副檔名）", "flashcards")
    if not load_dictionary():
        st.error("找不到 data/dict.tsv，中文詞義無法顯示")
    st.caption(f"fixes.txt 已讀到 {len(load_fixes())} 個單字")

# 有上傳就用上傳的停用詞，否則用 data/ 裡的
stopwords = upload_words(stop_file) if stop_file else load_word_list(DEFAULT_STOPWORDS_PATH)
# 已學單字也是一樣
learned = upload_words(learned_file) if learned_file else load_word_list(DEFAULT_LEARNED_PATH)

# 按下按鈕時，才執行下面縮排的程式
if st.button("找出生字", type="primary"):
    # 彎引號先轉成直引號，避免 couldn’t 被切出假單字
    # 篩出生字並存進 session_state。
    # Streamlit 每次操作都會從頭執行整支程式，要保留的資料必須存在這裡
    st.session_state.candidates = extract_candidates(
        # 先把彎引號換成直引號
        text.replace("’", "'"),
        # 傳入最短字母數
        min_length=min_length,
        # 傳入停用詞（太常見、不用學的字）
        stopwords=stopwords,
        # 開關打開才傳入已學清單，否則傳 None（不過濾）
        learned_words=learned if skip_learned else None,
    )
    # 換了新的生字清單，就清掉舊的單字卡
    st.session_state.pop("cards", None)
# 取出生字清單；還沒按過按鈕時是 None
candidates = st.session_state.get("candidates")
# 有找過但結果是 0 個
if candidates == []:
    # 顯示提示，告訴使用者怎麼辦
    st.info("沒有找到新單字。可以換一篇文章，或在左側關掉「略過已學過的單字」，再按一次「找出生字」。")
# 有找到單字
elif candidates:
    # 小標題，顯示找到幾個
    st.subheader(f"找到 {len(candidates)} 個單字，取消勾選不需要的")
    # 顯示勾選清單（寫在 picker.py），回傳有打勾的單字
    chosen = word_picker(candidates)
    # 產生按鈕；一個都沒勾時不能按
    if st.button(f"產生 {len(chosen)} 張單字卡", disabled=not chosen):
        # 建立進度條
        bar = st.progress(0.0, "查詢中")
        # 逐一查字典和翻譯，結果存起來
        st.session_state.cards = enrich_candidates(
            # 要查的單字
            chosen,
            # 查詢間隔
            delay=delay,
            # 超時秒數
            timeout=timeout,
            # 這裡先不翻譯，改由 cached_zh 處理
            enable_translation=False,  # 中文改查離線字典
            # 關掉終端機裡的進度條
            show_progress=False,
            # 每查完一個字就更新網頁進度條（lambda 是簡短的匿名函式）
            on_progress=lambda done, total, word: bar.progress(done / total, f"查詢中：{word}"),
        )
        # 有開翻譯才查中文
        if translate:
            # 一張一張處理
            for card in st.session_state.cards:
                # 填入中文詞義
                card["zh_definition"] = offline_zh(card["lemma"], card["pos"])
        # 每個單字在文章裡的原句
        article_example = {c["lemma"]: c["example"] for c in chosen}
        # 逐張檢查
        for card in st.session_state.cards:
            # 和文章原句一樣就標「文章」，否則是「網路字典」
            card["example_source"] = "文章" if card["example"] == article_example[card["lemma"]] else "網路字典"
        # 查完後移除進度條
        bar.empty()

# 取出單字卡
cards = st.session_state.get("cards")
# 有卡片才顯示下面的內容
if cards:
    # 載入人工修正
    fixes = load_fixes()
    # 複製一份，避免改到原始查詢結果
    cards = [dict(card) for card in cards]
    # 逐張檢查
    for card in cards:
        # 這個字有沒有修正
        fix = fixes.get(card["lemma"])
        # 有的話就套用
        if fix:
            # 有填中文才換
            if fix[0]:
                # 換掉中文詞義
                card["zh_definition"] = fix[0]
            # 第二欄是 / 開頭才當成音標
            if len(fix) > 1 and fix[1].startswith("/"):
                # 換掉音標
                card["phonetic"] = fix[1]
    # 小標題
    st.subheader("你的單字卡")
    # 版面分成 3 欄
    columns = st.columns(3)
    # 一張一張處理，i 是第幾張（從 0 開始）
    for i, card in enumerate(cards):
        # i % 3 是除以 3 的餘數，讓卡片輪流放進三欄
        columns[i % 3].markdown(card_html(card), unsafe_allow_html=True)

    # 嘗試轉成選定的格式
    try:
        # 轉成選定格式的檔案內容
        data = export_to_bytes(cards, export_format)
    # 缺少套件時
    except ImportError as error:
        # 取出缺少的套件名稱
        name = error.name or "openpyxl"
        # 顯示安裝指令，不讓網頁直接當掉
        st.error(f"缺少套件 {name}，請在專案資料夾的 cmd 執行：python -m pip install {name}")
        # 停止往下執行
        st.stop()
    # 再分成左右兩欄放按鈕
    left, right = st.columns(2)
    # 下載按鈕：顯示格式名稱、內容、檔名（副檔名依格式）
    left.download_button(f"下載 {EXPORT_FORMATS[export_format]}", data, f"{Path(file_name).stem}.{export_format}")
    # 只留下有查到英文釋義的卡片
    found = [c for c in cards if c["en_definition"] != NOT_FOUND_DEFINITION]
    # 如果已學單字是上傳的
    if learned_file:
        # 網頁無法改你電腦上的原檔，所以讓你下載更新後的清單
        # 舊清單加上這次的單字，再排序
        updated = sorted(learned | {c["lemma"] for c in found})
        # 下載更新後的清單
        right.download_button("下載更新後的已學單字", "\n".join(updated) + "\n", "learned_words.txt")
    # 否則按下按鈕就寫進 data/ 裡的清單
    elif right.button("把這些記為已學"):
        # 回傳新增幾個
        added = append_learned_words(found, DEFAULT_LEARNED_PATH)
        # 顯示成功訊息
        st.success(f"新增 {added} 個已學單字。查不到釋義的單字不會記入。")
