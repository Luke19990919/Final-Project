# 壓力矩陣用的合成 spec（84 份）

7 種首頁骨架 × 4 種導覽 × 3 套風格，檔名是 `{archetype}__{nav}__{style}.design_spec.json`。
清單在 `manifest.json`：每份的頁數、用到的元件型別、invariants 補了什麼（fixed）、剩下什麼（left，全部是空的）。

- archetype：catalog、chat_first、dashboard、feed、calendar、map_list、wizard
- nav：top、bottom_tabs、sidebar、none
- style：clean、young、warm（風格是 pen.dev 配色那三套）

## 每份都有什麼

- #2 會用到的 25 種元件全部都有：navbar、hero、chat_home、form、voice_input、photo_capture、ai_result（chat＋語音＋台語）、ai_lookup、search、filter、card_grid、list、tag_editor、detail（選項＋數量＋加入購物車）、cart、kpi、chart（donut／bar／line）、threshold_alert、export_download、copy_button、action_button、button、custom、section_title、text。
- 極端內容：
  - 60 字長標題（首頁 hero、一筆資料、一個頁名）
  - 空集合：`chats`，要出現空白狀態
  - 30 筆資料：`records`
  - 缺選填欄位：`note` 只有部分列有
  - 大數字：123456789、999999999
  - 全 emoji 標題
  - 中英混排
  - 空的 tags
- 首頁照 #2 真的骨架規則排：lead 元件、表單收進抽屜、hero 拿掉、重複導覽的按鈕拿掉。抽屜截圖請加 `?drawer=closed`。
- kpi／chart 都有 `demo_label:"示範資料"`。
- `lookup_plan` 已依架構師 12/20 的格式（domain、subject_field）寫好。

## 怎麼重產

```
backend/.venv/bin/python -m backend.agents.uiux.eval.stress_specs
```

不呼叫模型。只要有一份 invariants 沒過，程式就失敗，不會寫出有問題的樣本。測試在 `backend/agents/uiux/tests/test_invariants.py::test_all_84_stress_specs_pass`。
