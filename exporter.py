"""TSV flashcard exporter and learned-word persistence."""

from __future__ import annotations

import csv                      # 匯入 CSV/TSV 表格讀寫工具
import io                       # 匯入記憶體文字流工具（後半段匯出下載用）
from pathlib import Path        # 匯入檔案路徑工具
import re                       # 匯入正則表達式工具（用來清理多餘空白與換行）
import tempfile                 # 匯入暫存檔工具（後半段安全存檔用）

from cleaner import load_word_list

# 定義要過濾的特殊空白符號（Tab 鍵、換行符號），避免破壞 TSV 表格格式
_WHITESPACE_CONTROL_RE = re.compile(r"[\t\r\n]+")

# 清理文字：把內文中的換行與 Tab 換成普通空格，並把連續空白縮成一格
def sanitize_field(value: str) -> str:
    """Remove residual tabs and newlines so every card remains on a single TSV line."""
    cleaned = _WHITESPACE_CONTROL_RE.sub(" ", value)
    return re.sub(r" {2,}", " ", cleaned).strip()

# 字卡排版：將單字資料組裝成「正面 (front)」與「背面 (back)」兩個欄位
def format_card_fields(card: dict[str, str]) -> tuple[str, str]:
    """Format a flashcard dictionary into (front, back) TSV columns."""

    # 先把所有欄位文字清理乾淨
    lemma = sanitize_field(card.get("lemma", ""))
    phonetic = sanitize_field(card.get("phonetic", ""))
    pos = sanitize_field(card.get("pos", ""))
    zh_definition = sanitize_field(card.get("zh_definition", ""))
    en_definition = sanitize_field(card.get("en_definition", ""))
    example = sanitize_field(card.get("example", ""))

    # 1. 組裝字卡正面：單字原形 + 音標（若無音標就只放單字）
    front = f"{lemma} {phonetic}" if phonetic else lemma

    # 2. 組裝字卡背面：詞性 + 中英文釋義 + 例句
    pos_prefix = f"({pos}) " if pos else ""
    if zh_definition and en_definition:
        meaning = f"{zh_definition} — {en_definition}"
    elif en_definition:
        meaning = en_definition
    elif zh_definition:
        meaning = zh_definition
    else:
        meaning = "[查無字典釋義]"

    back = f"{pos_prefix}{meaning} | 例句：{example}"
    return sanitize_field(front), sanitize_field(back)

# 將所有字卡匯出成 TSV 檔案（使用 utf-8-sig 編碼，確保 Excel 直接打開不亂碼）
def export_to_tsv(cards: list[dict[str, str]], output_path: Path) -> Path:
    """Export enriched cards to a UTF-8-SIG TSV file with LF line endings."""
    output_path.parent.mkdir(parents=True, exist_ok=True)   # 若輸出資料夾不存在則自動建立

    with output_path.open(mode="w", encoding="utf-8-sig", newline="") as file_obj:
        writer = csv.writer(file_obj, delimiter="\t", lineterminator="\n")  # 設定用 Tab 分隔欄位
        for card in cards:
            front, back = format_card_fields(card)
            writer.writerow([front, back])  # 逐行寫入「正面」與「背面」

    return output_path

# 定義匯出表格的中文標題、對應資料欄位鍵值，以及網頁支援的 4 種下載格式
EXPORT_HEADERS = ["單字", "音標", "詞性", "中文詞義", "英文解釋", "例句", "原文詞形"]
EXPORT_KEYS = ["lemma", "phonetic", "pos", "zh_definition", "en_definition", "example", "original_word"]
EXPORT_FORMATS = {
    "tsv": "TSV（Quizlet / Anki）",
    "csv": "CSV（可用 Excel 開啟）",
    "xlsx": "Excel（.xlsx）",
    "txt": "純文字（.txt）",
}

# 依照 EXPORT_KEYS 的順序，把字卡字典轉換成整齊的二維表格清單
def _card_rows(cards: list[dict[str, str]]) -> list[list[str]]:
    return [[sanitize_field(card.get(key, "")) for key in EXPORT_KEYS] for card in cards]

# 在記憶體中將字卡打包成指定格式 (tsv/csv/xlsx/txt) 的二進位檔案，供網頁直接下載
def export_to_bytes(cards: list[dict[str, str]], fmt: str) -> bytes:
    """Return the cards as file content in one of EXPORT_FORMATS (tsv, csv, xlsx, txt)."""

     # 1. TSV 格式：利用暫存資料夾呼叫 export_to_tsv 產生後讀取出來
    if fmt == "tsv":
        with tempfile.TemporaryDirectory() as folder:
            return export_to_tsv(cards, Path(folder) / "cards.tsv").read_bytes()

    rows = _card_rows(cards)

    # 2. CSV 格式：加上 utf-8-sig 編碼，讓 Windows Excel 直接打開不亂碼
    if fmt == "csv":
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(EXPORT_HEADERS)
        writer.writerows(rows)
        return buffer.getvalue().encode("utf-8-sig")  # BOM 讓 Excel 正確顯示中文

    # 3. TXT 純文字格式：排版成條列式閱讀筆記
    if fmt == "txt":
        blocks = [
            f"{r[0]} {r[1]} ({r[2]})".replace("  ", " ").replace(" ()", "")
            + f"\n中文：{r[3]}\n英文：{r[4]}\n例句：{r[5]}\n"
            for r in rows
        ]
        return "\n".join(blocks).encode("utf-8")

    # 4. Excel (.xlsx) 格式：自動設定標題粗體、欄寬、自動換行與凍結第一列
    if fmt == "xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font

        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "單字卡"
        sheet.append(EXPORT_HEADERS)
        for row in rows:
            sheet.append(row)
        for cell in sheet[1]:
            cell.font = Font(bold=True)                                     # 第一列標題設為粗體
        for column, width in zip("ABCDEFG", (16, 18, 10, 18, 50, 60, 14)):
            sheet.column_dimensions[column].width = width                   # 設定 A~G 欄寬度
        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")  # 內容自動換行並靠上對齊
        sheet.freeze_panes = "A2"          # 凍結首列標題，往下滑不會消失
        buffer = io.BytesIO()
        workbook.save(buffer)
        return buffer.getvalue()
    raise ValueError(f"不支援的匯出格式：{fmt}")

# 將本次匯出的新單字原形寫入 learned_words.txt（自動排除重複，並回傳新增數量）
def append_learned_words(cards: list[dict[str, str]], learned_path: Path) -> int:
    """Append newly exported card lemmas to learned_words.txt without duplicates."""
    if not cards:
        return 0

    learned_path.parent.mkdir(parents=True, exist_ok=True)
    existing_words = load_word_list(learned_path)         # 讀取目前已學過的單字清單

    # 挑出還沒記錄過、且不重複的新單字原形（統一轉小寫）
    new_lemmas: list[str] = []
    for card in cards:
        lemma = sanitize_field(card.get("lemma", "")).lower()
        if lemma and lemma not in existing_words and lemma not in new_lemmas:
            new_lemmas.append(lemma)

    if not new_lemmas:
        return 0

    # 檢查原檔案最後一行有沒有換行符號，避免新單字直接黏在舊單字後面
    needs_leading_newline = False
    if learned_path.exists():
        content = learned_path.read_text(encoding="utf-8")
        needs_leading_newline = bool(content) and not content.endswith("\n")

    # 以「附加模式 (a)」將新單字逐行寫入檔案最末端
    with learned_path.open(mode="a", encoding="utf-8", newline="\n") as file_obj:
        if needs_leading_newline:
            file_obj.write("\n")
        for lemma in new_lemmas:
            file_obj.write(f"{lemma}\n")

    return len(new_lemmas)
