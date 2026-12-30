# ECM DIMD benchmark 部署包（Windows 工作站）

這個資料夾可以直接複製到任何一台 Windows x64 電腦上執行，不需要 Visual Studio，也不需要重新編譯 ECM。

| 內容 | 說明 |
|---|---|
| `bins\anchor`、`bins\B`、`bins\C`、`bins\D` | 4 組 EncoderApp／DecoderApp。VC++ 執行階段 DLL 已經放在同一個資料夾裡 |
| `cfg\` | ECM-20.0 的 cfg（4 組共用） |
| `bench\` | 主程式 `ecm_bench.py`、`bdrate.py`、CTC 序列清單 |
| `bench.json` | 路徑和平行數。路徑是相對於這個資料夾的位置 |
| `settings.bat` | 要跑哪些配置、類別、幾幀。`3_run.bat` 和 `4_report.bat` 都讀這個檔 |
| `1_check.bat` ~ `4_report.bat` | 依序雙擊執行 |
| `yuv\` | 放 CTC 的 YUV 序列（也可以在 `bench.json` 改成別的資料夾） |
| `VERSION.txt` | 這個包是用哪個 commit、哪些 define 編出來的 |

4 組分別是：anchor 為原版 ECM-20.0；B 為模板 step 2；C 為強制 2x2；D 為 2x2 加 step 2。三組 test 共用同一個 anchor，anchor 只跑一次。

## 步驟

### 1. 安裝 Python（只要做一次）

1. 到 <https://www.python.org/downloads/windows/> 下載 Python 3（3.8 以上都可以）。
2. 安裝時勾選 **Add python.exe to PATH**。
3. 不需要安裝任何套件。

### 2. 複製檔案

1. 把整個資料夾（或 zip 解壓縮後的資料夾）放到工作站上，例如 `D:\ECM_bench_pkg`。路徑裡最好不要有空格。
2. 把 CTC 的 YUV 放進 `yuv\`，可以放在子資料夾裡，檔名要和 `cfg\per-sequence\*.cfg` 裡的 `InputFile` 一樣。
   - YUV 如果已經放在別的地方，就改 `bench.json` 的 `"seq_dir"`，例如 `"seq_dir": "E:/JVET_CTC"`。斜線用 `/`，或寫成 `\\`。
   - 預設的快速版（AI、Class C 和 D）只需要 8 支序列，約 1.3 GB。

### 3. 雙擊 `1_check.bat`

它會檢查 4 組 exe 能不能執行、cfg 在不在，並列出目前設定需要的 YUV（`found` 欄會顯示 `MISSING` 或找到的路徑）。最後一行要是 `check OK`。

### 4. 雙擊 `2_smoke_test.bat`（約 10-20 分鐘）

用 BasketballPass 跑 1 幀，anchor/B/C/D 各 4 個 QP，確認整個流程能跑完並產生報告。需要 `BasketballPass_416x240_50.yuv`。BD-rate 只有 1 幀，不代表結果。

### 5. 設定 `settings.bat`，然後雙擊 `3_run.bat`

用記事本打開 `settings.bat` 改設定，存檔後再雙擊 `3_run.bat`：

```bat
set CFGS=AI
set CLASSES=C,D
set FRAMES=17
set TAG=AI_CD_17f
```

| 參數 | 意思 |
|---|---|
| `CFGS` | 配置：`AI`，或 `AI,RA,LB` |
| `CLASSES` | 類別，例如 `C,D` 或 `B,C,D,E`。留空就跑該配置的全部 CTC 類別 |
| `FRAMES` | 每支序列讀前幾幀；AI 每 8 幀取 1 幀編，所以 `17` 會編 3 幀。留空就是完整 CTC 長度 |
| `TAG` | 結果放在 `results\<TAG>`。換設定時請換一個 TAG，不同實驗才不會混在一起 |

- **中斷後續跑：** 視窗關掉或重開機都沒關係，再雙擊一次 `3_run.bat` 就會跳過已完成的部分，繼續跑。
- **結束時：** 跑完會自動產生報告，最後一行是 `done, 0 failed`。

### 6. 看結果：雙擊 `4_report.bat`

跑到一半也可以執行，看已經完成的部分。

| 輸出 | 內容 |
|---|---|
| `results\<TAG>\report\summary.md` | 最上面是 B、C、D 對 anchor 的總表，下面是逐序列的 Y/U/V BD-rate、EncT、DecT |
| `results\<TAG>\report\bdrate_summary.csv` | 同上，可用 Excel 開 |
| `results\<TAG>\report\results_raw.csv` | 每組 × 序列 × QP 的 kbps、PSNR 和時間 |
| `results\<TAG>\report\paste_AI_<組>.tsv` | 貼 JVET Excel 範本用 |
| `results\<TAG>\<組>\AI\<序列>\QP??\` | 每次編碼的 `enc.log`、`dec.log`、`str.bin` |

## 要跑多久（粗估）

ECM 的 AI 編碼非常慢。用筆電上的實測（416x240 一幀約 500 秒，筆電滿載）粗估，這台工作站（Threadripper PRO 5965WX，24 核 48 執行緒，64 GB）用 16 個平行 slot，4 組合計：

| 設定 | 序列 | 粗估時間 |
|---|---|---|
| 冒煙測試（`2_smoke_test.bat`） | 1 | 10-20 分鐘 |
| AI，Class C、D，`FRAMES=17`（預設） | 8 | 約半天 |
| AI，Class B、C、D、E，`FRAMES=17` | 15 | 約 2-3 天 |
| AI，全部類別，`FRAMES=17` | 22 | 約 1-2 週 |
| AI，完整 CTC 長度（`CLASSES`、`FRAMES` 都留空） | 22 | 數個月，不建議 |

工作站每核心應該比筆電快，實際時間可能短一些。先跑預設設定，看 `3_run.bat` 視窗裡每個工作花多少秒，再決定要不要加大。

## 平行數和記憶體

- `bench.json` 的 `"slots": 16` 是同時佔用的格數。每個工作依類別佔用 `weights` 的格數：A=4、B=2、其他=1。
- **只跑 C、D、E 時：** 每個工作只用 1-2 GB，可以把 `slots` 加到 20-24。
- **建議上限：** 不要超過實體核心數 24。超過以後工作會互相拖慢，EncT/DecT 就不準了。
- **跑 Class A（4K）時：** 每個工作要很多記憶體。先用預設值，看工作管理員的記憶體高峰再調。
- **時間比要準：** 跑的期間不要在這台電腦做其他重的工作。anchor 和 test 是交錯跑的，所以負載變化對兩邊的影響差不多。
- **低優先權：** 編碼程序預設是「低於標準」優先權，電腦還能正常操作。

## 其他常用指令

在這個資料夾開「命令提示字元」，可以直接下指令：

```bat
py -3 bench\ecm_bench.py list --config bench.json --cfgs AI
py -3 bench\ecm_bench.py run  --config bench.json --cfgs AI --seqs BQMall,PartyScene --frames 17 --tag test1
py -3 bench\ecm_bench.py run  --config bench.json --cfgs AI --classes C --sides anchor,B --tag only_B
py -3 bench\ecm_bench.py report --config bench.json --cfgs AI --seqs BQMall,PartyScene --frames 17 --tag test1
```

- **`--sides anchor,B`：** 只跑指定的組。
- **`--dry-run`：** 只印出指令，不執行。
- **`--force`：** 已完成的也重跑。
- **report 的參數：** `--seqs`、`--classes`、`--frames`、`--tag` 要和 run 時一樣。

## 問題排除

| 狀況 | 處理 |
|---|---|
| `找不到 Python 3` | 重新安裝 Python，勾選 Add to PATH，然後重開視窗 |
| `CANNOT RUN` 或 exe 一執行就結束 | 安裝 Microsoft 的 `vc_redist.x64.exe`（Visual C++ 可轉散發套件） |
| `MISSING`（YUV） | 檢查 `bench.json` 的 `seq_dir` 和檔名 |
| `ENCODE FAILED` | 打開訊息裡提到的 `enc.log`，看最後幾行 |
| 中文顯示成亂碼 | 不影響執行；可以改用 Windows Terminal 開啟 |
