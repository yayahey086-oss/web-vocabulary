"""External dictionary enrichment and Traditional Chinese translation."""       #連線到免費的線上英英字典 API

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError  # 用來限制翻譯超時，避免程式卡死
import time                             # 匯入時間控制工具（用來設定查詢間隔休息）
from typing import Any, Callable        # 匯入型別提示工具

from deep_translator import GoogleTranslator, MyMemoryTranslator   # 匯入 Google 與 MyMemory 雙翻譯引擎
import requests              # 匯入網路請求工具（用來向字典網站抓資料）
from tqdm import tqdm        # 匯入終端機進度條顯示工具

# 設定免費英英字典 API 網址、預設網路參數與查無資料提示字
FREE_DICT_API_URL = "https://api.dictionaryapi.dev/api/v2/entries/en/{word}"    #免費英英字典的查詢網址
DEFAULT_TIMEOUT = 5.0                        # 單次網路請求最長等待秒數
DEFAULT_DELAY = 0.3                          # 每次查詢單字的間隔休息秒數（避免請求太快被封鎖）
NOT_FOUND_DEFINITION = "[查無字典釋義]"       # 字典查不到單字時的預設顯示文字

# 1. 從字典回傳資料中提取「音標」
def _extract_phonetic(entry: dict[str, Any]) -> str:

    # 先檢查外層有沒有直接附帶音標
    direct = entry.get("phonetic")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()

    # 若外層沒有，就去 phonetics 發音清單裡面逐一尋找第一個有效音標
    phonetics = entry.get("phonetics")
    if isinstance(phonetics, list):
        for item in phonetics:
            if isinstance(item, dict):
                text = item.get("text")
                if isinstance(text, str) and text.strip():
                    return text.strip()
    return ""

# 2. 從字典回傳資料中提取第一組有效的「詞性」與「英文解釋」
def _extract_meaning(entry: dict[str, Any]) -> tuple[str, str]:
    meanings = entry.get("meanings")
    if not isinstance(meanings, list):
        return "", NOT_FOUND_DEFINITION

    # 依序掃描各個詞性與釋義清單，抓到第一個有文字的英文解釋就回傳
    for meaning in meanings:
        if not isinstance(meaning, dict):
            continue
        pos = str(meaning.get("partOfSpeech") or "").strip()
        definitions = meaning.get("definitions")
        if not isinstance(definitions, list):
            continue
        for item in definitions:
            if isinstance(item, dict):
                definition = str(item.get("definition") or "").strip()
                if definition:
                    return pos, definition

    return "", NOT_FOUND_DEFINITION

# 3. 從字典回傳資料中提取「例句」（優先拿第一個解釋的例句，沒有就拿整篇第一個出現的例句）
def _extract_example(entry: dict[str, Any]) -> str:
    """Return the example of the chosen definition, else the first example in the entry."""
    meanings = entry.get("meanings")
    if not isinstance(meanings, list):
        return ""

    first_example = ""
    chosen_seen = False
    for meaning in meanings:
        if not isinstance(meaning, dict) or not isinstance(meaning.get("definitions"), list):
            continue
        for item in meaning["definitions"]:
            if not isinstance(item, dict):
                continue
            example = str(item.get("example") or "").strip()
            has_definition = bool(str(item.get("definition") or "").strip())

            # 若第一個解釋本身就有附例句，直接優先採用
            if has_definition and not chosen_seen:
                chosen_seen = True
                if example:
                    return example

            # 否則先記下整篇遇到的第一個例句當備案
            if example and not first_example:
                first_example = example
    return first_example

# 上網查詢免費英英字典 API，取得音標、詞性、英文解釋與字典例句
def fetch_dictionary_entry(
    word: str,
    session: requests.Session | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> dict[str, str]:
    """Query Free Dictionary API for IPA phonetic, part of speech, and first definition."""
    effective_timeout = min(max(timeout, 0.1), DEFAULT_TIMEOUT) # 限制等待秒數在 0.1 ~ 5.0 秒之間
    url = FREE_DICT_API_URL.format(word=word)   # 將單字填入字典查詢網址
    client = session or requests                # 若有傳入連線池則重複使用，否則建立新連線

    try:
        response = client.get(url, timeout=effective_timeout)

        # 若網站回應不是 200 (成功)，或回傳內容為空，直接回傳「查無字典釋義」
        if response.status_code != 200:
            return {"phonetic": "", "pos": "", "en_definition": NOT_FOUND_DEFINITION}
        payload = response.json()
        if not isinstance(payload, list) or not payload:
            return {"phonetic": "", "pos": "", "en_definition": NOT_FOUND_DEFINITION}

        entry = payload[0]
        if not isinstance(entry, dict):
            return {"phonetic": "", "pos": "", "en_definition": NOT_FOUND_DEFINITION}

        # 第一筆沒有音標時，繼續找後面的資料
        found = (_extract_phonetic(e) for e in payload if isinstance(e, dict))
        phonetic = next((p for p in found if p), "")
        pos, en_definition = _extract_meaning(entry)    # 取得詞性與英文解釋
        result = {
            "phonetic": phonetic,
            "pos": pos,
            "en_definition": en_definition,
        }
        example = _extract_example(entry)
        if example:  # 字典有例句才附上
            result["example"] = example
        return result
    
    # 捕捉任何網路斷線、超時或解析錯誤，避免整個程式當機
    except (requests.RequestException, KeyError, IndexError, TypeError, ValueError):
        return {"phonetic": "", "pos": "", "en_definition": NOT_FOUND_DEFINITION}

# 建立繁體中文雙翻譯引擎（第 1 順位 Google 翻譯，第 2 順位 MyMemory 備援翻譯）
def _build_default_translators() -> list[Any]:
    return [
        GoogleTranslator(source="en", target="zh-TW"),
        MyMemoryTranslator(source="en-US", target="zh-TW"),
    ]

# 安全地將英文翻譯成繁體中文（內建超時中斷保護，以及多翻譯引擎自動切換備援）
def translate_to_zh_tw(
    text: str,
    timeout: float = DEFAULT_TIMEOUT,
    translator: Any = None,
    translators: list[Any] | None = None,
) -> str:
    """Translate an English word or phrase into Traditional Chinese (zh-TW) safely."""
    clean_text = text.strip()
    if not clean_text:
        return ""

    effective_timeout = min(max(timeout, 0.1), DEFAULT_TIMEOUT)     # 限制單次翻譯最長等待時間

    # 決定要嘗試的翻譯引擎清單（預設為 Google 翻譯 + MyMemory 翻譯）
    if translator is not None:
        candidates = [translator]
    elif translators is not None:
        candidates = translators
    else:
        candidates = _build_default_translators()

    # 依序嘗試清單中的翻譯引擎
    for idx, active_translator in enumerate(list(candidates)):
        def _run_translate(trans: Any = active_translator) -> str:
            result = trans.translate(clean_text)
            return result.strip() if isinstance(result, str) else ""

        # 開啟獨立背景執行緒進行翻譯，並設定超時倒數，防止網路卡住導致程式死當
        executor = ThreadPoolExecutor(max_workers=1)
        future = executor.submit(_run_translate)
        try:
            translated = future.result(timeout=effective_timeout)
        except (FuturesTimeoutError, Exception):
            translated = ""
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

        # 確認翻譯有結果，且不是原封不動吐回原本的英文單字
        if translated and translated.lower() != clean_text.lower():
            # Promote the working translator so subsequent calls skip a blocked one.
            # 若是由備援引擎 (idx > 0) 成功翻出，將它「升遷」排到第一位，讓後續單字直接優先使用
            if translators is not None and idx > 0:
                translators[:] = translators[idx:] + translators[:idx]
            return translated

    return ""       # 若所有引擎都翻譯失敗，回傳空字串

# 批次查詢總管：為所有候選單字同步查詢「英英字典」與「繁體中文翻譯」，並組裝成完整字卡
def enrich_candidates(
    candidates: list[dict[str, str]],
    *,
    delay: float = DEFAULT_DELAY,
    timeout: float = DEFAULT_TIMEOUT,
    enable_translation: bool = True,
    session: requests.Session | None = None,
    translator: Any = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    show_progress: bool = True,
    on_progress: Callable[[int, int, str], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> list[dict[str, str]]:
    """Enrich cleaned vocabulary candidates with dictionary data and zh-TW meanings."""
    if not candidates:
        return []

    # 建立共用的網路連線通道（重複利用連線可加快查詢速度），並準備翻譯引擎
    own_session = session is None
    active_session = session or requests.Session()
    effective_timeout = min(max(timeout, 0.1), DEFAULT_TIMEOUT)
    active_translators = (
        [translator]
        if translator is not None
        else (_build_default_translators() if enable_translation else [])
    )

    total = len(candidates)
    enriched_cards: list[dict[str, str]] = []

    # 派出 2 個背景工人雙管齊下（同時查字典與翻譯），並開啟終端機進度條
    with (
        ThreadPoolExecutor(max_workers=2) as pool,
        tqdm(
            candidates,
            desc="查詢單字釋義",
            unit="詞",
            disable=not show_progress,
        ) as progress,
    ):
        try:
            for index, candidate in enumerate(progress):

                # 檢查使用者是否在網頁上按了「取消」按鈕
                if should_cancel is not None and should_cancel():
                    break

                # 從第 2 個單字起，每次查詢前先休息一下，避免請求太快被網站封鎖
                if index > 0 and delay > 0:
                    sleep_fn(delay)
                    if should_cancel is not None and should_cancel():
                        break

                lemma = candidate["lemma"]
                progress.set_postfix_str(lemma)     # 在終端機進度條旁顯示目前正在查的單字

                # 工人 1：上網查英英字典（音標、詞性、英文解釋、字典例句）
                dict_future = pool.submit(
                    fetch_dictionary_entry,
                    lemma,
                    session=active_session,
                    timeout=effective_timeout,
                )

                # 工人 2：同時上網查繁體中文翻譯（若停用翻譯則為 None）
                zh_future = (
                    pool.submit(
                        translate_to_zh_tw,
                        lemma,
                        timeout=effective_timeout,
                        translators=active_translators,
                    )
                    if enable_translation
                    else None
                )

                # 等待兩位工人都完成工作並取出結果
                dict_info = dict_future.result()
                zh_definition = zh_future.result() if zh_future is not None else ""

                # 組裝成一張完整的單字卡並加入清單
                enriched_cards.append(
                    {
                        "lemma": lemma,
                        "original_word": candidate["original_word"],
                        "phonetic": dict_info["phonetic"],
                        "pos": dict_info["pos"],
                        "en_definition": dict_info["en_definition"],
                        "zh_definition": zh_definition,
                        # 網路字典的例句優先，沒有才用文章裡的句子
                        "example": dict_info.get("example") or candidate["example"],
                    }
                )
                # 向外部介面（例如網頁進度條）回報目前完成數量
                if on_progress is not None:
                    on_progress(len(enriched_cards), total, lemma)
        finally:
            # 無論正常跑完或中途取消，最後都要安全關閉網路連線通道
            if own_session:
                active_session.close()

    return enriched_cards
