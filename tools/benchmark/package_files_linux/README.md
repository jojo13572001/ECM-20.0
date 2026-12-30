# ECM DIMD benchmark 部署包（Linux 工作站）

Linux 不能用 Windows 的 exe，所以這個包帶的是 ECM 原始碼，到工作站上先用 `0_build.sh` 編一次，之後的步驟和 Windows 版相同。

| 內容 | 說明 |
|---|---|
| `ecm_src/` | ECM-20.0 加上 DIMD 修改的原始碼（commit 見 `VERSION.txt`），cfg 也在裡面 |
| `0_build.sh` | 編出 4 組到 `bins/anchor`、`bins/B`、`bins/C`、`bins/D` |
| `bench/` | 主程式 `ecm_bench.py`、`bdrate.py`、CTC 序列清單 |
| `bench.json` | 路徑和平行數。路徑是相對於這個資料夾的位置 |
| `settings.sh` | 要跑哪些配置、類別、幾幀。`3_run.sh` 和 `4_report.sh` 都讀這個檔 |
| `1_check.sh` ~ `4_report.sh` | 依序執行 |
| `yuv/` | 放 CTC 的 YUV 序列（也可以在 `bench.json` 改成別的資料夾） |

4 組分別是：anchor 為原版 ECM-20.0；B 為模板 step 2；C 為強制 2x2；D 為 2x2 加 step 2。三組 test 共用同一個 anchor，anchor 只跑一次。

## 步驟

### 1. 確認工具（只要做一次）

需要 g++ 9 以上、cmake 3.5 以上、make、python3。沒有的話請管理員安裝：

```bash
# Ubuntu / Debian
sudo apt install build-essential cmake python3
# RHEL / Rocky / CentOS Stream
sudo dnf install gcc-c++ make cmake python3
```

python3 不需要安裝任何套件。

### 2. 複製並解壓縮

```bash
scp ECM_bench_linux.tar.gz 使用者@工作站:~/
ssh 使用者@工作站
tar xzf ECM_bench_linux.tar.gz
cd ECM_bench_linux
```

### 3. 編譯：`./0_build.sh`（約 10-20 分鐘）

4 組會依序編譯，最後一行是 `全部編好了`。編譯失敗時會印出 log 的最後幾行。

### 4. 放 YUV

把 CTC 的 YUV 放進 `yuv/`，可以放在子資料夾裡，檔名要和 `ecm_src/cfg/per-sequence/*.cfg` 裡的 `InputFile` 一樣。

- YUV 如果已經在共用磁碟上，就改 `bench.json` 的 `"seq_dir"`，例如 `"seq_dir": "/data/JVET_CTC"`，或者直接建一個連結：`rm -r yuv && ln -s /data/JVET_CTC yuv`。
- 預設的快速版（AI、Class C 和 D）只需要 8 支序列，約 1.3 GB。

### 5. 檢查：`./1_check.sh`

它會檢查 4 組執行檔能不能跑、cfg 在不在，並列出目前設定需要的 YUV（`MISSING` 表示找不到）。最後一行要是 `check OK`。

### 6. 冒煙測試：`./2_smoke_test.sh`（約 10-20 分鐘）

用 BasketballPass 跑 1 幀，anchor/B/C/D 各 4 個 QP，確認整個流程能跑完並產生報告。需要 `BasketballPass_416x240_50.yuv`。

### 7. 正式執行：改 `settings.sh`，然後 `./3_run.sh`

```bash
CFGS=AI
CLASSES=C,D
FRAMES=17
TAG=AI_CD_17f
```

| 參數 | 意思 |
|---|---|
| `CFGS` | 配置：`AI`，或 `AI,RA,LB` |
| `CLASSES` | 類別，例如 `C,D` 或 `B,C,D,E`。留空就跑該配置的全部 CTC 類別 |
| `FRAMES` | 每支序列讀前幾幀；AI 每 8 幀取 1 幀編，所以 `17` 會編 3 幀。留空就是完整 CTC 長度 |
| `TAG` | 結果放在 `results/<TAG>`。換設定時請換一個 TAG |

- **背景執行：** `3_run.sh` 會在背景跑，登出 SSH 也會繼續。
- **看進度：** `tail -f results/<TAG>.log`，結束時最後幾行是 `done, 0 failed` 和 BD-rate 總表。
- **停止：** `kill -- -$(cat results/<TAG>.pid)`，正在跑的編碼會一起停掉。
- **續跑：** 中斷或重開機以後，再執行一次 `./3_run.sh` 就會跳過已完成的部分，繼續跑。
- **前景執行：** 想在前景跑就用 `FG=1 ./3_run.sh`。

### 8. 看結果：`./4_report.sh`

跑到一半也可以執行，看已經完成的部分。

| 輸出 | 內容 |
|---|---|
| `results/<TAG>/report/summary.md` | 最上面是 B、C、D 對 anchor 的總表，下面是逐序列的 Y/U/V BD-rate、EncT、DecT |
| `results/<TAG>/report/bdrate_summary.csv` | 同上，可用 Excel 開 |
| `results/<TAG>/report/results_raw.csv` | 每組 × 序列 × QP 的 kbps、PSNR 和時間 |
| `results/<TAG>/report/paste_AI_<組>.tsv` | 貼 JVET Excel 範本用 |
| `results/<TAG>/<組>/AI/<序列>/QP??/` | 每次編碼的 `enc.log`、`dec.log`、`str.bin` |

## 要跑多久（粗估）

ECM 的 AI 編碼非常慢。以筆電實測（416x240 一幀約 500 秒，筆電滿載）粗估，16 個平行 slot，4 組合計：

| 設定 | 序列 | 粗估時間 |
|---|---|---|
| 冒煙測試 | 1 | 10-20 分鐘 |
| AI，Class C、D，`FRAMES=17`（預設） | 8 | 約半天 |
| AI，Class B、C、D、E，`FRAMES=17` | 15 | 約 2-3 天 |
| AI，全部類別，`FRAMES=17` | 22 | 約 1-2 週 |
| AI，完整 CTC 長度 | 22 | 數個月，不建議 |

工作站每核心通常比筆電快。先跑預設設定，看 log 裡每個工作花多少秒，再決定要不要加大。

## 平行數和記憶體

- `bench.json` 的 `"slots"` 是同時佔用的格數。每個工作依類別佔用 `weights` 的格數：A=4、B=2、其他=1。
- **核心數：** 用 `nproc` 看邏輯核心數，用 `lscpu` 看實體核心數。`slots` 建議不要超過實體核心數，否則 EncT/DecT 會不準。
- **記憶體：** 用 `free -g` 看。只跑 C、D、E 時每個工作只用 1-2 GB；跑 Class A（4K）時每個工作要很多記憶體，先用預設值，再看 `top` 的記憶體高峰調整。
- **共用的工作站：** 別人同時在跑重的工作時，時間比會不準，BD-rate 不受影響。編碼程序預設用 `nice -n 10` 降低優先權。

## 其他常用指令

```bash
python3 bench/ecm_bench.py list   --config bench.json --cfgs AI
python3 bench/ecm_bench.py run    --config bench.json --cfgs AI --seqs BQMall,PartyScene --frames 17 --tag test1
python3 bench/ecm_bench.py run    --config bench.json --cfgs AI --classes C --sides anchor,B --tag only_B
python3 bench/ecm_bench.py report --config bench.json --cfgs AI --seqs BQMall,PartyScene --frames 17 --tag test1
```

- **`--sides anchor,B`：** 只跑指定的組。
- **`--dry-run`：** 只印出指令，不執行。
- **`--force`：** 已完成的也重跑。
- **report 的參數：** `--seqs`、`--classes`、`--frames`、`--tag` 要和 run 時一樣。

## 問題排除

| 狀況 | 處理 |
|---|---|
| `Permission denied` | `chmod +x *.sh` |
| `/usr/bin/env: 'bash\r'` | 檔案被轉成 Windows 換行了，執行 `sed -i 's/\r$//' *.sh` |
| cmake 版本太舊、或編譯錯誤提到 C++17 | 需要較新的 gcc（9 以上），請管理員安裝，或用 `module load gcc` 之類的方式載入 |
| `MISSING`（YUV） | 檢查 `bench.json` 的 `seq_dir` 和檔名（大小寫不拘） |
| `ENCODE FAILED` | 打開訊息裡提到的 `enc.log`，看最後幾行 |
