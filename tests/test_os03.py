import unittest
from pathlib import Path
from abstract.runtime import Interpreter


class VirtualOSTest(unittest.TestCase):
    def test_shell_owns_state_and_releases_allocations(self):
        commands=iter(["編輯 記事 一段 文字","讀取 記事","執行 文字 20","記憶體","終止 1","記憶體",
                       "計算 5 * 8","安裝 序列","套件","猜數 4","終止","計算 錯 + 1","離開"])
        out=[]
        Interpreter(clock=False,output=out.append,input_fn=lambda _:next(commands)).run(
            Path("virtual-os/shell.抽").read_text(encoding="utf-8"))
        self.assertEqual(out[1:],["已儲存至虛擬檔案\n","一段 文字\n","1\n","20 / 64\n","0 / 64\n","40\n",
                                  "已記錄虛擬套件\n","序列\n","猜對了\n","參數不足\n","請輸入十進位整數\n"])
