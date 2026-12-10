# 聖遺物統計工具（sywdatalab 本地端）

在《原神》遊戲畫面上辨識五星聖遺物的取得、強化、重塑與消耗，記錄在自己電腦裡，並可選擇上傳到 [sywdatalab.com](https://sywdatalab.com) 匯集統計。

這個儲存庫是**工具端（在玩家電腦上執行的部分）**的原始碼。伺服器端不開源；`server/` 裡只有工具也會用到的兩個共用檔：

- `server/client_lib.py`：裝置金鑰與簽章
- `server/app/rules.py`：紀錄格式與數值檢查（工具上傳前先用同一套規則檢查）

一般使用請到網站下載打包好的版本，不需要自己安裝 Python。

## 從原始碼執行

需要 Windows 與 Python 3.12。

```powershell
python -m pip install -r requirements.txt
python proto/fetch_sets.py
python tools/fetch_models.py
```

- `fetch_sets.py`：下載套裝資料與聖遺物圖示到 `proto/data/`
- `fetch_models.py`：下載繁中、英文等語言的辨識模型（簡中用內建模型）

然後雙擊 `啟動統計工具.bat`，或：

```powershell
python app/main.py
```

資料存在 `本地資料/`。測試時可以用環境變數 `STATS_DATA_DIR` 指到別的資料夾、`STATS_PORT` 換一個埠，不會動到正在用的資料。

## 測試

```powershell
python -m unittest discover -s tests
```

辨識畫面的測試需要遊戲截圖（`tests/fixtures/`），公開版不附，沒有截圖時會略過。

## 打包

```powershell
python tools/build_dist.py
```

輸出到 `dist/`。

## 授權

程式碼以 [MIT License](LICENSE) 釋出。

《原神》的遊戲名稱、圖示、畫面與文字等素材，版權屬於 HoYoverse／miHoYo，不在本授權範圍內。這個儲存庫不附這些素材。本專案與 HoYoverse 無關，也未經其認可。
