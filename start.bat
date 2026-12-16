::關閉指令回顯，只顯示程式運作的結果，簡潔的print出來。
@echo off  
:: 切換到當前路徑
cd /d "%~dp0"
::請 Python 使用 Streamlit 套件，以極簡的介面外觀，把 web.py 這個網頁程式啟動起來。
python -m streamlit run web.py --client.toolbarMode minimal
::防止黑框框視窗瞬間關閉
pause
