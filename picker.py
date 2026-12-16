"""單字勾選清單：支援全選、全取消，以及 Shift 連續選取。"""

from __future__ import annotations  #新語法支援，避免因為語法版本不同而報錯。

import hashlib             #用來辨識「這是不是同一批單字」

import streamlit as st     #Streamlit 是一個專為 Python 設計的開源網頁框架，把它簡寫成st稱呼，匯入網頁框架 Streamlit。

#網頁的「骨架」
HTML = """      
<p class="hint">點一下勾選或取消。按住 Shift 再點另一列，或按 Shift + ↑↓，可一次處理連續範圍。</p>

 <!--建立「全選」和「全取消」兩個按鈕。 -->
<button type="button" id="all">全選</button> <button type="button" id="none">全取消</button>

<!--用來即時顯示「已選 X / 總共 Y 個」的計數器。-->
<span id="count" aria-live="polite"></span>

<!--建立表格，並設定好四個標題欄位：選取、單字、原文詞形、例句。-->
<div class="box"><table role="grid" aria-multiselectable="true">
<thead><tr><th>選取</th><th>單字</th><th>原文詞形</th><th>例句</th></tr></thead><tbody></tbody>
</table></div>
"""

#網頁的「外觀美化」
CSS = """
 /*直接套用 Streamlit 網頁目前的文字顏色和字型*/
:host{color:var(--st-text-color);font-family:var(--st-font)}

 /*background:背景設為透明，文字直接繼承外層的顏色;
border:幫按鈕加上一圈淡淡的半透明灰色細框線，並把四個角磨成 6px 的圓角;
padding:設定按鈕內部的留白（上下 6px、左右 16px），讓按鈕看起來大小適中、好點擊。*/
button{background:transparent;color:inherit;border:1px solid #8886;border-radius:6px;padding:6px 16px;cursor:pointer}

 /*將文字透明度設為 75%，並在文字正下方留出 8px 的間距（margin:0 0 8px），避免跟底下的按鈕貼太近。*/
.hint{opacity:.75;margin:0 0 8px}

 /*在它的左邊留出 8px 的空白間距（margin-left:8px），讓這排字不會直接黏在「全取消」按鈕的右邊。*/
#count{margin-left:8px}

/*限制表格最高只有 420px（max-height:420px），單字超過高度時會自動出現捲軸（overflow:auto）；
外圍加上半透明灰色細框線和圓角，並在上方留出 8px 間距，避免跟「全選」按鈕黏在一起。*/
.box{max-height:420px;overflow:auto;border:1px solid #8886;border-radius:6px;margin-top:8px}
     
/*讓表格寬度填滿整個外框（width:100%），把儲存格之間的雙重邊框合併成單一細線（border-collapse:collapse）；
最重要的 user-select:none 是禁止滑鼠反白選取文字，當按住 Shift 鍵連續點擊多行單字時，不會把整片網頁文字反白成藍色。*/    
table{width:100%;border-collapse:collapse;user-select:none}

/*文字統一靠左對齊（text-align:left），每個格子內部留出上下 6px、左右 10px 的空間（padding），
並在每一列下方畫一條極淡的底線（border-bottom）做分隔。*/
th,td{text-align:left;padding:6px 10px;border-bottom:1px solid #8883}
      
/*使用 position:sticky; top:0 把標題列「釘選」在框框最頂端，往下滑動看幾百個單字時標題永遠不會消失；
背景色自動套用 Streamlit 的網頁底色（--st-background-color），避免滑動時底下的單字透出來重疊；
white-space:nowrap 則確保標題文字不會因為視窗變窄而斷行。*/ 
th{position:sticky;top:0;background:var(--st-background-color);white-space:nowrap}

/*滑鼠移過去時變成小手掌圖示（cursor:pointer），暗示整列都可以點擊；
scroll-margin-top:40px 則是在你用鍵盤上下鍵捲動表格時，預留上方 40px 的緩衝空間，避免選中的那一列被釘選的表頭擋住。*/ 
tbody tr{cursor:pointer;scroll-margin-top:40px}

/*整列背景自動染上淡淡的半透明紅色，讓你一眼就能分辨哪些單字有被選中*/ 
tbody tr[aria-selected=true]{background:#d6455026}
                             
/*在那一列的內側畫一圈 2px 的藍色外框線，讓你在用鍵盤 ↑、↓ 鍵移動時清楚知道光標目前停在哪一行。*/                            
tbody tr:focus{outline:2px solid #3b6fd4;outline-offset:-2px}

/*最左邊的小勾選框*/   
input{pointer-events:none}
"""

JS = """

/*宣告這是這個元件預設的主要執行程式，並從 Streamlit 系統接收 3 個核心工具
data：Python 傳過來的資料包裹（清單編號 id、單字列表 rows、以及預設勾選狀態 selected）。
parentElement：在網頁上專屬地盤裡，只會搜尋到表格裡的按鈕和文字，不會誤動到網頁其他地方。
setStateValue：一個「回報專用對講機」，用來把你最新的勾選結果傳回給 Python。*/
export default function ({ data, parentElement, setStateValue }) {

/*檢查傳進來的單字清單編號，是不是跟上次記在地盤上的編號一模一樣。
如果是同一批單字，就直接提早結束、不做任何動作。*/
  if (parentElement.pickerId === data.id) return;  // 重新執行時保留目前的勾選

   /*發現是新的一批單字，就把新的清單編號貼在地盤上做記號，方便下次比對。*/
  parentElement.pickerId = data.id;

  /*自製一個叫做 find 的簡短搜尋工具。
  原本要在網頁裡找東西都要寫很長的 parentElement.querySelector(...)，
  現在只要寫 find(...) 就能快速找到地盤裡的任何元件。*/
  const find = (selector) => parentElement.querySelector(selector);

  /*立刻使用剛剛做好的 find 工具，把 HTML 裡那個空白的 <tbody></tbody>（表格身體）抓出來，
  取名叫 body，準備在下一段把單字一列一列塞進去。*/
  const body = find("tbody");

  let checked = data.rows.map((_, i) => data.selected.includes(i)); // 紀錄每一列有沒有打勾 (true/false)
  let base = checked.slice();  // 備份按住 Shift 前的勾選狀態，Shift 選取開始前的狀態
  let anchor = 0;              // 記住Shift 連續選取的起點是哪一列
  let current = 0;             // 記住鍵盤目前停在哪一列

  // 把 Python 傳來的單字資料，一列一列變成表格並加上勾選框
  body.replaceChildren(...data.rows.map((row) => {
    const tr = document.createElement("tr");        // 建立新的一列
    const box = document.createElement("input");   // 建立小勾選框
    box.type = "checkbox";
    box.tabIndex = -1;             // 讓鍵盤焦點留在整列，不單獨停在方框上

    tr.insertCell().append(box);
    for (const value of row) tr.insertCell().textContent = value;    // 依序填入單字、原文詞形、例句
    return tr;
  }));
  const trs = [...body.rows];     // 把所有生出來的表格列存成清單，方便後面控制

  // 根據最新紀錄刷新網頁畫面（打勾、變色、更新已選數量）
  function draw() {
    trs.forEach((tr, i) => {
      tr.querySelector("input").checked = checked[i];    // 同步小方框的打勾狀態
      tr.setAttribute("aria-selected", checked[i]);     // 讓打勾的那一列變淡紅色
      tr.tabIndex = i === current ? 0 : -1;             // 設定鍵盤焦點停在目前那一列
    });
    find("#count").textContent = `已選 ${checked.filter(Boolean).length} / ${trs.length}`;    // 更新「已選 X / Y」文字
  }

  // 更新畫面，並把打勾的單字編號回傳給 Python
  function send() {
    draw();
    setStateValue("selected", checked.flatMap((on, i) => (on ? [i] : [])));
  }

   // 把第 i 列設為新的「Shift 選取起點」，並備份當下狀態
  function setAnchor(i) {
    anchor = current = i;
    base = checked.slice();
  }

  // 單點切換第 i 列的勾選狀態（沒勾變有勾，有勾變沒勾）
  function toggle(i) {
    checked[i] = !checked[i];
    setAnchor(i);
    send();
  }

 // Shift 連續選取：把起點 (anchor) 到第 i 列之間，全部設成和起點一樣的勾選狀態
  function extend(i) {
    current = i;
    checked = base.slice();    // 先還原成按 Shift 前的快照狀態
    for (let j = Math.min(anchor, i); j <= Math.max(anchor, i); j++) checked[j] = checked[anchor];
    send();
  }

  // 全選 (true) 或全取消 (false)
  function setAll(value) {
    checked = checked.map(() => value);
    setAnchor(current);
    send();
  }

 // 為每一列綁定滑鼠點擊事件
  trs.forEach((tr, i) => {
    tr.onmousedown = (e) => { if (e.shiftKey) e.preventDefault(); };    // 按住 Shift 時防止網頁反白選取文字
    tr.onclick = (e) => {
      if (e.shiftKey) extend(i); else toggle(i);    // 有按 Shift 就連續選取，沒按就單點切換
      tr.focus();
    };
  });

  // 綁定鍵盤操作（方向鍵移動、Shift+方向鍵連選、空白鍵打勾）
  body.onkeydown = (e) => {
    const moves = { ArrowUp: current - 1, ArrowDown: current + 1, Home: 0, End: trs.length - 1 };
    if (e.key in moves) {
      e.preventDefault();   // 防止方向鍵直接捲動整個外層網頁
      const i = Math.max(0, Math.min(trs.length - 1, moves[e.key]));    // 確保移動範圍不超出第一列和最後一列
      if (e.shiftKey) extend(i);
      else { setAnchor(i); draw(); }
      trs[i].focus();
    } else if (e.key === " ") {
      e.preventDefault();   // 防止按空白鍵時網頁往下跳一頁
      toggle(current);
    }
  };

  find("#all").onclick = () => setAll(true);      // 綁定「全選」按鈕
  find("#none").onclick = () => setAll(false);    // 綁定「全取消」按鈕
  draw();      // 網頁剛載入時，先畫出初始畫面                  
}
"""

# 把前面寫好的 HTML、CSS、JS 組裝成 Streamlit 自訂網頁元件
_component = st.components.v2.component("word_picker", html=HTML, css=CSS, js=JS)


def word_picker(candidates: list[dict[str, str]]) -> list[dict[str, str]]:
    """顯示清單，回傳有勾選的單字"""

    # 抽出「單字原形、原文詞形、例句」三個欄位，整理成表格資料
    rows = [[c["lemma"], c["original_word"], c["example"]] for c in candidates]

    # 幫這份單字清單產生專屬指紋編號 (MD5)，用來記憶勾選狀態
    list_id = hashlib.md5(str(rows).encode()).hexdigest()

    # 產生所有列的編號清單，設定為「預設全選」
    everything = list(range(len(rows)))

    # 在網頁上顯示勾選器元件，並接收使用者勾選的結果
    result = _component(
        data={"id": list_id, "rows": rows, "selected": st.session_state.get(f"sel-{list_id}", everything)},
        default={"selected": everything},
        key=f"picker-{list_id}",
        on_selected_change=lambda: None,
    )
    # 將最新的勾選編號存進網頁記憶體，避免畫面刷新後狀態消失
    st.session_state[f"sel-{list_id}"] = list(result.selected)

    # 根據有打勾的編號，挑出對應的單字回傳給主程式
    return [candidates[i] for i in result.selected]
