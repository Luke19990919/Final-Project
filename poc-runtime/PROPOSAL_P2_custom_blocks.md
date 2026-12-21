# 評估：受限的自訂區塊（custom_block）

結論：**可行，但建議 Demo（1/10）之後再做**。現在的版面原型＋變體已能讓三個點子明顯不同；自訂區塊多出來的價值是「模板沒有的元件」，風險與工時都比前者高。

## 做法（若要做）
1. spec 新增元件 `{type:"custom_block", name, description, jsx}`。`jsx` 由 #3 的模型依描述寫成一個 React 函式元件（只用 Tailwind class、`lib/ui.jsx`／`lib/store.jsx` 已匯出的元件與 hook）。
2. **靜態檢查（先於 build）**：只允許 `import` react、react-router-dom、`../lib/*`；禁止 `eval`、`Function(`、`import(`、`fetch`、`XMLHttpRequest`、`WebSocket`、`navigator.sendBeacon`、`document.cookie`、`localStorage`、`window.open`、`dangerouslySetInnerHTML`、`<script`、`<iframe`、任何 `http(s)://`、字串型事件屬性；className 只允許 Tailwind 字元；大小上限（例如 6 KB）。不過就退回。
3. **build 驗證**：寫進該版本的 `src/generated/custom/<name>.jsx`，整個 POC 照常 `vite build`；失敗就把該元件換成 `CustomPlaceholder`（現行的誠實占位），其他元件不受影響。
4. **巡檢**：build 後照現有 audit 跑；該區塊的控制項若出現 `error`／`no_effect`，視為失敗，退回模板元件再 build 一次。
5. 結果記在 `poc_meta.json`（哪些區塊採用、哪些退回、原因），known_limitations 如實寫。

## 安全
- 執行期本來就被 CSP 擋住：`script-src 'self'`（沒有 `unsafe-eval`，所以 eval／Function 本來就跑不起來）、`connect-src 'self'`（不能連外）、`img-src 'self' data:`。靜態檢查是第一道，CSP 是第二道。
- 模型輸出視為不可信：只在 build 沙盒的暫存目錄寫檔，不執行任何 shell 指令。

## 成本與風險
- 工時：約 4–6 小時（檢查器 1.5、codegen／退回流程 1.5、測試與惡意樣本 1.5、audit 整合 1）。
- 每次 build 多 1 次模型呼叫（lite）＋約 5–10 秒 build；失敗退回再 build 一次，最壞再多 10 秒。
- 風險：模型寫的 JSX 常有細節錯（hook 用法、拼字），退回率會偏高；外觀一致性（用了主題變數之外的色彩）需要在 prompt 規定只用 `bg-primary`、`text-ink` 等語意 class。
- 與 Demo 的取捨：Demo 要穩，建議先把版面原型＋變體＋chat_home 打磨好，自訂區塊列為 Demo 後的第二階段。
