# 測試者指南

謝謝你幫忙測試 **Idea → POC**！你輸入一個產品點子，4 個 AI Agent 會分工把它做成一個可以點的原型（POC）。

這份指南會帶你在**自己的電腦**上跑起來，大約需要 15 分鐘。用的是你自己申請的免費 Gemini 金鑰，不需要付費。

---

## 1. 準備

| 項目 | 說明 |
| --- | --- |
| 電腦 | **macOS 或 Linux**。Windows 請先安裝 [WSL](https://learn.microsoft.com/windows/wsl/install)，在 WSL 裡操作 |
| Node.js | 18 以上，從 [nodejs.org](https://nodejs.org) 下載 LTS 版本 |
| uv | Python 套件工具，安裝指令：`curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| Gemini 金鑰 | 到 [Google AI Studio](https://aistudio.google.com/apikey) 登入 Google 帳號，按「Create API key」，免費 |

> 金鑰是你個人的，不要貼到群組或公開的地方。

## 2. 下載與安裝

```bash
git clone https://github.com/Luke19990919/Final-Project.git
cd Final-Project

cd frontend && npm install && cd ..
cd poc-runtime/screenshot && npm install && npx playwright install chromium && cd ../..
```

沒有 git 的話，可以在 GitHub 頁面按綠色的「Code → Download ZIP」，解壓縮後在終端機 `cd` 進資料夾，再執行後面兩行。

## 3. 放入金鑰

```bash
cp backend/agents/common/.env.example .env
```

用文字編輯器打開資料夾裡的 `.env`，在 `GEMINI_API_KEY=` 後面貼上你的金鑰，存檔。

## 4. 啟動

```bash
MODE=live ./backend/demo_up.sh
```

- 第一次啟動會安裝依賴，需要等一兩分鐘。
- 看到「**Demo 已就緒**」後，用 Chrome 打開 <http://localhost:5173>。打不開的話改用 <http://127.0.0.1:5173>。
- **想用語音輸入，請用 Chrome 或 Edge。** 其他瀏覽器（包括編輯器內建的瀏覽器）不支援語音辨識，麥克風按鈕會自動隱藏，只能打字。
- 測完在終端機按 `Ctrl-C` 關閉。

**還沒申請金鑰也能看：**
- `./backend/demo_up.sh`：只看 3 個預錄好的專案。
- `LLM_MOCK=1 MODE=live ./backend/demo_up.sh`：用模擬的 AI 回應走完整流程，Agent 的回答是固定內容。

## 5. 請幫我們測這些

1. 在首頁輸入**你自己的點子**（一兩句話就好），按「開始」。可以打字，也可以按 🎤 用說的。
2. 回答 PM Agent 的問題。選項都不合適時，點「其他（自己輸入）」，用打字或 🎤 自己回答。
3. 在 4 個把關點做選擇：確認需求、選功能範圍、選風格、試用 POC。
4. **實際點點看最後的 POC**：每個按鈕、表單、搜尋是不是都能用？
5. 如果有不滿意的地方，在試用時選「要調整」並寫下原因（也可以用 🎤 說），看系統怎麼修。
6. 交付後按「**下載完整成果（ZIP）**」，看看裡面的需求書、驗收報告和 POC 原始碼；照 ZIP 裡 README 的步驟可以在自己電腦打開 POC。

**使用 🎤 麥克風：**
- 按一次開始聽，說完**再按一次**停止。說的內容會接在原本的文字後面。
- 第一次使用時，Chrome 會詢問能不能使用麥克風，請按「允許」。
- 語音由瀏覽器送到 Google 辨識，需要連網。

一個點子從頭到交付大約 5～25 分鐘，視你退回修改幾次而定。

**特別想知道：**
- 哪一步卡住、等太久，或看不懂要做什麼？
- PM Agent 問的問題合不合理？需求摘要有沒有抓對你的意思？
- 最後的 POC 像不像你想要的東西？哪個功能點了沒反應？
- 驗收報告說「通過」的項目，你實際試用時真的能用嗎？
- 試用畫面列的「可用功能 N/M」和「尚未實作」清單準不準？有沒有點了沒反應卻沒被列出來的功能？
- 選「要調整」之後，下一張試用卡的「上次回饋的處理結果」有沒有說清楚系統改了什麼、哪些沒改到？
- 需求書的必要功能，是不是用你的說法寫出你想要的東西？

## 6. 已知限制

- **POC 裡的 AI 對話**：可以「按住麥克風說話、放開就結束」，也可以「點一下開始、再點一下結束」；AI 的回覆是預先寫好的示範內容（標示「模擬」），會用瀏覽器內建語音念出來，可按「重新播放」「停止」。
- **POC 裡的匯出、複製與 AI 分析**：匯出會真的下載檔案；「AI 分析結果」是標示「模擬 AI」的示範回覆，不是真的 AI。畫面上紅色虛線框「此功能尚未實作」代表這次 POC 沒做這個功能，試用畫面也會先列出來。
- **POC 裡的語音與拍照**：在預覽框內就能真的用麥克風說話、用相機拍照，第一次使用時 Chrome 會詢問是否允許。不允許、沒有裝置，或幾秒內沒聽到聲音時，會改填示範文字並說明原因。拍照是真的拍，但「辨識結果」是模擬的示範資料，畫面會標示。
- **推播通知、瀏覽器右鍵選單、讀取健保卡等**：前端 POC 做不到，PM 會在需求書標示為「以模擬方式呈現」或移到加分功能。
- **POC 裡不要輸入真實的個人資料**：所有 POC 共用同一個預覽網址，在瀏覽器裡的暫存資料彼此看得到。
- **Gemini 免費額度**：每天約 500 次呼叫，一個點子大約用 40～60 次，正常測試不會用完。
- **雲端模型偶爾過載**：畫面出現「雲端模型暫時過載」時，等一兩分鐘再按「重試」。
- POC 只在你的電腦上執行，資料不會上傳到我們這裡。

## 7. 回報問題

**方式一：GitHub Issue（推薦）**

到 <https://github.com/Luke19990919/Final-Project/issues/new/choose>，選「測試回饋」，照表單填寫。需要 GitHub 帳號。

**方式二：直接傳給專案負責人**

請附上：
1. 你輸入的點子
2. 卡在哪一步、看到什麼（**截圖最好**）
3. 你的作業系統（macOS／Linux／Windows WSL）

**想讓我們看完整過程？** 可以把你的測試專案匯出成一個檔案附上。專案編號（`prj_` 開頭）可以在專案頁面的網址列找到：

```bash
PYTHONPATH=. IDEA2POC_DB=backend/data/demo.db uv run --project backend python -m backend.app.bundle export prj_你的專案編號 -o my_test.i2p.zip
```

匯出時會自動排除金鑰，但會包含你輸入的點子和對話內容。
