"""Text cleaning, sentence splitting, lemmatization, and multi-layer word filtering."""
#文字清理、斷句、詞形還原、以及多層次單字過濾s
from __future__ import annotations       #讓型別標註寫法在舊版 Python 也能用

from pathlib import Path            #用來找檔案、讀檔案
import re                           #用「規則」搜尋文字
from typing import Iterable         #表示「清單、集合這類可以逐一取出的資料」

import nltk                         #英文語言處理套件
from nltk.corpus import wordnet     #英文詞彙資料庫
from nltk.stem import WordNetLemmatizer     #把單字還原成原型
#from A import B 的意思是「從 A 工具箱拿出 B 來用」。

# Built-in fallback stopwords covering core functional words.
# 開頭是註解，意思是「內建的備用停用詞，包含常見的功能詞」。
#BUILTIN_STOPWORDS 是名稱，全大寫代表這是固定不改的常數。
#frozenset[str] 表示裡面裝的是不能修改、不重複的一堆文字。
#後面大括號裡是 the、and、to 這類太常見、不需要學的字。
BUILTIN_STOPWORDS: frozenset[str] = frozenset({
    "the",
    "and",
    "to",
    "of",
    "a",
    "in",
    "is",
    "that",
    "for",
    "it",
    "as",
    "was",
    "with",
    "on",
    "are",
    "this",
    "by",
    "be",
    "or",
    "from",
    "at",
    "an",
    "have",
    "not",
    "but",
    "what",
    "all",
    "were",
    "we",
    "when",
    "your",
    "can",
    "said",
    "there",
    "use",
    "each",
    "which",
    "she",
    "do",
    "how",
    "their",
    "if",
    "will",
    "up",
    "other",
    "about",
    "out",
    "many",
    "then",
    "them",
    "these",
    "those",
    "would",
    "could",
    "should",
    "into",
    "more",
    "also",
    "such",
    "than",
    "very",
    "just",
    "only",
    "some",
    "over",
    "after",
    "before",
    "between",
    "through",
    "during",
    "because",
    "while",
    "where",
    "being",
    "having",
})

# 定義 4 組文字比對規則（正則表達式）
_ALPHA_WORD_RE = re.compile(r"^[a-zA-Z]+$")     # 只匹配純英文字母組成的單字（過濾數字與特殊符號）
_TOKEN_RE = re.compile(r"[a-zA-Z0-9'-]+|[.,!?;:\"]")    # 將句子拆分成獨立單字與標點符號
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")       # 偵測句號、驚嘆號、問號後的空白，用來斷句
_LEADING_WORD_RE = re.compile(r"[a-zA-Z][a-zA-Z'-]*")   # 每行開頭的英文單字（忽略後方的音標與中文）

# 讀取輸入的英文文章檔案
def load_text(path: Path) -> str:
    """Read UTF-8 text from the given input article path."""
    if not path.exists():
        raise FileNotFoundError(f"找不到輸入語料檔案：{path}")
    return path.read_text(encoding="utf-8")

# 解析單字清單文字：跳過 # 註解行，每行只擷取最開頭的英文單字並轉成小寫
def parse_word_lines(text: str) -> set[str]:
    """Take the leading English word of each line, so "similar /ˈsɪmələ/ 相似" counts as "similar"."""
    words: set[str] = set()
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("#"):                 # 略過 # 開頭的註解行
            continue
        match = _LEADING_WORD_RE.match(line)
        if match:
            words.add(match.group().lower())     # 統一轉成小寫並加入集合
    return words

# 從檔案載入停用字表或已學單字表（若檔案不存在則回傳空集合，不報錯）
def load_word_list(path: Path) -> set[str]:
    """Load words from a file (one per line; extra text after the word is ignored)."""
    if not path.exists():
        return set()
    # utf-8-sig 可處理記事本的 BOM；errors="replace" 讓編碼不同的中文不會造成當機
    return parse_word_lines(path.read_text(encoding="utf-8-sig", errors="replace"))

# 將整篇文章整理並切分成一句一句乾淨的單行英文句子
def split_sentences(text: str) -> list[str]:
    """Split text into clean single-line sentences preserving original punctuation."""
    paragraphs = re.split(r"\n\s*\n", text.strip())     # 先依空行分段
    sentences: list[str] = []

    for paragraph in paragraphs:
        normalized = re.sub(r"\s+", " ", paragraph).strip()   # 把段落內的換行與多餘空白合併成單一空格
        if not normalized:
            continue
        for raw_sentence in _SENTENCE_SPLIT_RE.split(normalized):   # 依標點符號切分成獨立句子
            clean = raw_sentence.strip()
            if clean:
                sentences.append(clean)
    return sentences

# 詞性代碼轉換器：將細分的詞性標籤 (Penn Treebank) 轉成 WordNet 認得的四大詞性
def _penn_to_wordnet_pos(penn_tag: str) -> str:
    """Map Penn Treebank POS tags to WordNet POS constants."""
    if penn_tag.startswith("J"):
        return wordnet.ADJ          # J 開頭 -> 形容詞 (Adjective)
    if penn_tag.startswith("V"):
        return wordnet.VERB         # V 開頭 -> 動詞 (Verb)
    if penn_tag.startswith("R"):
        return wordnet.ADV          # R 開頭 -> 副詞 (Adverb)
    return wordnet.NOUN             # 其他預設 -> 名詞 (Noun)

# 檢查本機電腦是否已經下載過指定的 NLTK 語料庫資源
def _has_nltk_resource(*resource_paths: str) -> bool:
    for resource_path in resource_paths:
        try:
            nltk.data.find(resource_path)
            return True
        except LookupError:
            continue
    return False

# 確保詞形還原 (WordNet) 與詞性標註 (Tagger) 資料庫已就緒，若本機沒有則自動在背景下載
def _ensure_nltk_resources() -> tuple[bool, bool]:
    """Ensure WordNet and POS tagger resources are available if possible."""

    # 1. 檢查並下載 WordNet（用來將過去式、複數等變化形還原成單字原形）
    has_wordnet = _has_nltk_resource("corpora/wordnet", "corpora/wordnet.zip")
    if not has_wordnet:
        try:
            nltk.download("wordnet", quiet=True)
            nltk.download("omw-1.4", quiet=True)
            has_wordnet = _has_nltk_resource("corpora/wordnet", "corpora/wordnet.zip")
        except Exception:
            has_wordnet = False

    # 2. 檢查並下載詞性判斷器（用來分辨單字在句子裡是動詞還是名詞）
    has_tagger = _has_nltk_resource(
        "taggers/averaged_perceptron_tagger_eng",
        "taggers/averaged_perceptron_tagger_eng.zip",
        "taggers/averaged_perceptron_tagger",
        "taggers/averaged_perceptron_tagger.zip",
    )
    if not has_tagger:
        try:
            nltk.download("averaged_perceptron_tagger_eng", quiet=True)
            has_tagger = _has_nltk_resource(
                "taggers/averaged_perceptron_tagger_eng",
                "taggers/averaged_perceptron_tagger_eng.zip",
            )
        except Exception:
            has_tagger = False

    return has_wordnet, has_tagger          # 回傳兩項資源是否皆可正常使用


# 單字清理與詞形還原核心類別
class VocabularyCleaner:
    """Clean English corpus text, lemmatize tokens, and filter candidate words."""

    # 初始化：確認 NLTK 字典與詞性資料庫是否就緒，並準備詞形還原工具
    def __init__(self) -> None:
        self._has_wordnet, self._has_tagger = _ensure_nltk_resources()
        self._lemmatizer = WordNetLemmatizer() if self._has_wordnet else None

    # 處理單一句子：拆詞 -> 判斷詞性 -> 過濾標點符號 -> 回傳「(原文詞形, 字典原形)」配對清單
    def lemmatize_sentence_tokens(self, sentence: str) -> list[tuple[str, str]]:
        """Extract pure alphabetic words in a sentence as (original_word, lemma) pairs."""
        raw_tokens = _TOKEN_RE.findall(sentence)
        if not raw_tokens:
            return []

        # 使用 NLTK 判斷每個詞在句子裡的詞性（若無詞性庫則預設全當成名詞 NN）
        if self._has_tagger:
            try:
                tagged_tokens = nltk.pos_tag(raw_tokens)
            except LookupError:
                tagged_tokens = [(tok, "NN") for tok in raw_tokens]
        else:
            tagged_tokens = [(tok, "NN") for tok in raw_tokens]

        results: list[tuple[str, str]] = []
        for token, penn_tag in tagged_tokens:
            if not _ALPHA_WORD_RE.fullmatch(token):     # 略過標點符號、數字或含特殊符號的字
                continue
            lower_word = token.lower()
            lemma = self._lemmatize_word(lower_word, penn_tag)  # 還原成單字原形
            results.append((token, lemma))
        return results

    # 單字詞形還原（例如將 running -> run, apples -> apple）
    def _lemmatize_word(self, lower_word: str, penn_tag: str) -> str:
        if not self._lemmatizer:
            return lower_word
        try:
            wn_pos = _penn_to_wordnet_pos(penn_tag)
            lemma = self._lemmatizer.lemmatize(lower_word, pos=wn_pos)

            # 雙重保險：若被誤判為名詞導致還原失敗（且名詞庫查無此字），改用「動詞」再試一次還原
            if (
                lemma == lower_word
                and wn_pos == wordnet.NOUN
                and not wordnet.synsets(lower_word, pos=wordnet.NOUN)
            ):
                verb_lemma = self._lemmatizer.lemmatize(lower_word, pos=wordnet.VERB)
                if verb_lemma != lower_word:
                    return verb_lemma
            return lemma
        except LookupError:
            return lower_word

# 從整篇文章中篩選出不重複的候選生字，並保留每個單字第一次出現的句子當作例句
def extract_candidates(
    text: str,
    min_length: int = 6,
    stopwords: Iterable[str] | None = None,
    learned_words: Iterable[str] | None = None,
    cleaner: VocabularyCleaner | None = None,
) -> list[dict[str, str]]:

    #擷取不重複的候選單字原形，並保留它們第一次出現的句子當作例句。
        # 過濾順序（4 道關卡）：
         # 1. 單字原形長度小於最小門檻 (min_length)
         #2. 內建或自訂的停用字表 (stopwords)
         # 3. 歷史已學單字表 (learned_words)
         #4. 本篇文章內去重複（只保留第一次出現的那一句）
    """Extract unique candidate lemmas with their first-seen sentence context.
    Filtering order (FR-04):
    1. Lemma character length < min_length
    2. Built-in or custom stopwords
    3. Historical learned words
    4. Deduplication within the current corpus (keep first appearance)
    """

    # 1. 合併「內建停用字」與「自訂停用字表 (stopwords.txt)」
    stopword_set = set(BUILTIN_STOPWORDS)
    if stopwords is not None:
        stopword_set.update(word.strip().lower() for word in stopwords if word.strip())

    # 2. 整理「歷史已學單字表 (learned_words.txt)」
    learned_set = (
        {word.strip().lower() for word in learned_words if word.strip()}
        if learned_words is not None
        else set()
    )

    active_cleaner = cleaner or VocabularyCleaner()
    seen_lemmas: set[str] = set()                    # 用來記錄本篇文章已經抓過的單字，避免重複
    candidates: list[dict[str, str]] = []            # 存放最終通過篩選的候選生字清單

    # 3. 逐句拆解單字，並依序通過 4 道過濾關卡
    for sentence in split_sentences(text):
        for original_word, lemma in active_cleaner.lemmatize_sentence_tokens(sentence):
            lower_original = original_word.lower()

            if len(lemma) < min_length:         # 關卡 1：過濾字數太短的單字
                continue
            if lemma in stopword_set or lower_original in stopword_set:     # 關卡 2：過濾常見停用字
                continue
            if lemma in learned_set:            # 關卡 3：過濾以前已經學會的單字
                continue
            if lemma in seen_lemmas:            # 關卡 4：同一篇文章只保留第一次出現的例句
                continue

            # 通過所有關卡，加入已見清單並打包成候選單字資料
            seen_lemmas.add(lemma)
            candidates.append(
                {
                    "lemma": lemma,
                    "original_word": original_word,
                    "example": sentence,
                }
            )

    return candidates
