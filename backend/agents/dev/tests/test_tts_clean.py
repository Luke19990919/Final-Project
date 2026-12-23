"""聯發科朗讀前的文字整理（使用者實測：「AI 模擬｜降血壓藥衝突清單：…」退回瀏覽器聲音）：整類——英文詞、字母、符號、標籤前綴、emoji 都在送去念之前轉成中文或拿掉。"""
import sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from pocrt.tts_text import prepare, clean, WORDS


class Clean(unittest.TestCase):
    def spoken(self, t):
        s, ok = prepare(t)
        self.assertTrue(ok, (t, s))
        self.assertNotRegex(s, r"[A-Za-z]", t)                  # whatever came in, no Latin letter reaches the model
        return s

    def test_the_reported_sentence(self):
        self.assertEqual(self.spoken("AI 模擬｜降血壓藥衝突清單：葡萄柚汁、高鉀代鹽、部分止痛藥。請向藥師確認。"), "降血壓藥衝突清單：葡萄柚汁、高鉀代鹽、部分止痛藥。請向藥師確認。")

    def test_label_prefixes_of_any_wording_are_not_read(self):
        for t, want in (("AI 模擬｜好了", "好了"), ("提醒|該吃藥了", "該吃藥了"), ("Demo｜今天天氣好", "今天天氣好")):
            self.assertEqual(self.spoken(t), want)
        self.assertEqual(self.spoken("先吃藥，再吃飯｜好了"), "先吃藥，再吃飯，好了")                     # control: a bar later in the sentence is a pause, not a prefix
        long_head = "這是一段很長很長很長的開頭文字｜後面"
        self.assertIn("這是一段很長很長很長的開頭文字", self.spoken(long_head))              # control: a long head before the bar is real text, kept

    def test_common_words_get_their_chinese_reading(self):
        for k, v in WORDS.items():
            self.assertEqual(self.spoken(f"請用{k}"), "請用" + v) if k not in ("wi-fi", "e-mail") else None
        self.assertEqual(self.spoken("OK！AI 和 App 和 LINE"), "好！人工智慧和應用程式和賴")
        self.assertEqual(self.spoken("每天吃 5mg、喝 200ml"), "每天吃五毫克、喝兩百毫升")

    def test_other_letters_are_spelled_and_very_long_words_dropped(self):
        self.assertEqual(self.spoken("血型 AB"), "血型欸比")
        self.assertEqual(self.spoken("帶 Pneumonoultramicroscopic 來"), "帶來")

    def test_symbols_and_emoji_are_not_read(self):
        self.assertEqual(self.spoken("已記下 ✓ 🔊 ★重要★"), "已記下重要")

    def test_plain_chinese_is_untouched(self):                                              # negative control: nothing to convert, nothing changes
        for t in ("今天早上八點吃藥。", "請向藥師確認，謝謝！", "一顆、兩顆"):
            self.assertEqual(prepare(t), (t, True))

    def test_nothing_readable_left_is_reported(self):
        self.assertEqual(prepare("｜✓ ★")[1], False)
        self.assertEqual(prepare("")[1], False)


if __name__ == "__main__":
    unittest.main()
