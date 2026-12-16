"""CLI entry point for VocabCard Generator."""

from __future__ import annotations

import argparse                 # 匯入命令列參數解析工具
from pathlib import Path        # 匯入檔案路徑處理工具
from typing import Sequence     # 匯入序列型別提示

# 匯入本專案的三個核心功能模組（清理單字、查詢豐富資料、匯出字卡）
from cleaner import extract_candidates, load_text, load_word_list
from enricher import DEFAULT_DELAY, DEFAULT_TIMEOUT, enrich_candidates
from exporter import append_learned_words, export_to_tsv

# 自動取得專案主資料夾路徑，並設定各項預設檔案的位置
BASE_DIR = Path(__file__).resolve().parent                      # 專案根目錄 (web-vocabulary)
DEFAULT_INPUT_PATH = BASE_DIR / "data" / "input_article.txt"    # 預設輸入的英文文章
DEFAULT_STOPWORDS_PATH = BASE_DIR / "data" / "stopwords.txt"    # 預設要過濾掉的停用字清單
DEFAULT_LEARNED_PATH = BASE_DIR / "data" / "learned_words.txt"  # 預設已學會的單字紀錄檔
DEFAULT_OUTPUT_PATH = BASE_DIR / "output" / "flashcards.tsv"    # 預設最終字卡的匯出檔案

# 建立終端機指令參數解析器（讓使用者可以自訂檔案路徑、字長門檻與翻譯開關）
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="個人化單字與語料學習卡片產生器（VocabCard Generator）"
    )

    # 設定輸入文章路徑（沒填就用預設的 data/input_article.txt）
    parser.add_argument(
        "--input",
        type=Path,
        default=DEFAULT_INPUT_PATH,
        help="輸入英文純文字語料路徑（預設：data/input_article.txt）",
    )

    # 設定停用字表路徑（過濾掉 the, is 等常見字）
    parser.add_argument(
        "--stopwords",
        type=Path,
        default=DEFAULT_STOPWORDS_PATH,
        help="停用詞表路徑（預設：data/stopwords.txt）",
    )

    # 設定已學會的單字表路徑（避免重複製作字卡）
    parser.add_argument(
        "--learned",
        type=Path,
        default=DEFAULT_LEARNED_PATH,
        help="歷史已學單字表路徑（預設：data/learned_words.txt）",
    )

    # 設定最終字卡的匯出位置
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help="輸出 TSV 檔案路徑（預設：output/flashcards.tsv）",
    )

    # 設定單字最小字母數（預設只抓 6 個字母以上的單字）
    parser.add_argument(
        "--min-length",
        type=int,
        default=6,
        help="單字最小長度門檻（預設：6）",
    )

    # 設定每次上網查字典的間隔秒數（避免請求太快被封鎖）
    parser.add_argument(
        "--delay",
        type=float,
        default=DEFAULT_DELAY,
        help="外部 API 每次請求間隔秒數（預設：0.3）",
    )

    # 設定每次上網查字典的最長等待秒數
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help="外部 API 請求超時秒數，上限 5 秒（預設：5.0）",
    )

    # 純開關參數：加上 --no-translate 就不抓中文翻譯，只留英文解釋
    parser.add_argument(
        "--no-translate",
        action="store_true",
        help="停用繁體中文翻譯，僅補齊英文字典釋義",
    )
    #parser.add_argument(
    #    "--gui",
    #    action="store_true",
    #    help="啟動 Tkinter 圖形使用者介面",
    #)
    return parser

# 核心自動化流水線：從讀取文章、篩選單字、上網查翻譯，到最後匯出字卡的完整流程
def run_pipeline(
    *,      # 強制呼叫時必須寫出參數名稱，避免傳錯順序
    input_path: Path = DEFAULT_INPUT_PATH,
    stopwords_path: Path = DEFAULT_STOPWORDS_PATH,
    learned_path: Path = DEFAULT_LEARNED_PATH,
    output_path: Path = DEFAULT_OUTPUT_PATH,
    min_length: int = 6,
    delay: float = DEFAULT_DELAY,
    timeout: float = DEFAULT_TIMEOUT,
    enable_translation: bool = True,
    show_progress: bool = True,
) -> list[dict[str, str]]:
    """Execute the end-to-end vocabulary extraction, enrichment, and export pipeline."""

    # 限制網路逾時秒數在 0.1 ~ 5.0 秒之間，避免設定不合理導致卡死
    effective_timeout = min(max(timeout, 0.1), DEFAULT_TIMEOUT)

    # 1. 讀取英文文章、停用字表、歷史已學單字表
    text = load_text(input_path)
    stopwords = load_word_list(stopwords_path)
    learned_words = load_word_list(learned_path)

    # 2. 從文章中篩選出符合條件的候選生字
    candidates = extract_candidates(
        text,
        min_length=min_length,
        stopwords=stopwords,
        learned_words=learned_words,
    )

    # 如果沒有找到任何新單字，就匯出空白檔案並提早結束
    if not candidates:
        export_to_tsv([], output_path)
        return []

    # 3. 上網查詢單字定義、音標、翻譯與例句，製作成完整字卡
    cards = enrich_candidates(
        candidates,
        delay=delay,
        timeout=effective_timeout,
        enable_translation=enable_translation,
        show_progress=show_progress,
    )

    # 4. 將字卡匯出成 TSV 檔案，並把這批單字加入「已學單字表」
    export_to_tsv(cards, output_path)
    append_learned_words(cards, learned_path)
    return cards    # 回傳製作完成的字卡清單


# 終端機主程式總指揮：讀取指令參數 -> 執行流水線 -> 印出執行結果
def main(argv: Sequence[str] | None = None) -> int:

    # 1. 取得參數解析器，並讀取使用者在終端機輸入的選項設定
    parser = build_parser()
    args = parser.parse_args(argv)

    #if args.gui:
        #from gui import launch_gui
        #return launch_gui()

    # 2. 嘗試啟動核心流水線（若找不到輸入檔案，則捕捉錯誤並顯示友善提示）
    try:
        cards = run_pipeline(
            input_path=args.input,
            stopwords_path=args.stopwords,
            learned_path=args.learned,
            output_path=args.output,
            min_length=args.min_length,
            delay=args.delay,
            timeout=args.timeout,
            enable_translation=not args.no_translate,      # 若有加 --no-translate 就把翻譯設為 False
        )
    except FileNotFoundError as exc:
        print(f"錯誤：{exc}")
        return 1         # 回傳 1 代表程式因錯誤而異常結束

    # 3. 若篩選後沒有任何新單字，印出提示並結束
    if not cards:
        print(f"篩選出 0 個新單字，未新增學習卡片（已更新 {args.output}）。")
        return 0    # 回傳 0 代表程式正常結束

    # 4. 印出成功產生的字卡數量、存檔位置與單字明細清單
    print(f"成功產生 {len(cards)} 張學習卡片，已匯出至 {args.output}：")
    for card in cards:
        phonetic_part = f" {card['phonetic']}" if card["phonetic"] else ""  # 有音標才顯示音標
        print(f"  - {card['lemma']}{phonetic_part} ({card['original_word']})")
    return 0

# 程式啟動入口開關：當直接執行 main.py 時，從這裡開始跑 main() 函式
if __name__ == "__main__":
    raise SystemExit(main())
