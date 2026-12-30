# ECM benchmark：兩步驟

| 步驟 | Windows | Linux | 做什麼 |
|---|---|---|---|
| 1 | 雙擊 `build.bat` | `./build.sh` | 依 `bench.json` 編出每一組執行檔，放在 `bins/<組名>/` |
| 2 | 雙擊 `bench.bat` | `./bench.sh` | 先檢查，接著跑編解碼，最後算 BD-rate 並產生報告 |

換實驗時只改 `bench.json`，程式和步驟都一樣。

---

## 第一次安裝（每台電腦只做一次）

### Windows
1. **Python 3（3.8 以上）：** 從 https://www.python.org/downloads/windows/ 下載，安裝時勾選 **Add python.exe to PATH**。
2. **編譯工具：**
   - **只跑包裡已經附好的 exe：** 不用裝，`build.bat` 會顯示「up to date」直接跳過。
   - **自己改程式碼或換 define 時：** 要裝 Visual Studio（或免費的 Build Tools for Visual Studio），勾選「使用 C++ 的桌面開發」，cmake 已經包含在裡面。
3. **解壓縮：** 把 `ECM_bench_windows.zip` 解壓縮到路徑沒有空格的地方，例如 `D:\ECM_bench`。

### Linux
1. **安裝工具：** 需要 g++ 9 以上、cmake 3.5 以上、make、python3。
   ```bash
   sudo apt install build-essential cmake python3        # Ubuntu / Debian
   sudo dnf install gcc-c++ make cmake python3           # RHEL / Rocky
   ```
2. **解壓縮：**
   ```bash
   tar xzf ECM_bench_linux.tar.gz && cd ECM_bench
   ```

### YUV（兩邊都一樣）
- **放序列：** 把 CTC 的 YUV 放進 `yuv/`（可以有子資料夾），或把 `bench.json` 的 `"seq_dir"` 改成 YUV 所在的資料夾（例如 `"E:/JVET_CTC"` 或 `"/data/JVET_CTC"`）。檔名要和 `src/ECM/cfg/per-sequence/*.cfg` 裡的 `InputFile` 一樣。
- **預設設定：** AI、Class C 和 D，需要 8 支序列，約 1.3 GB。

---

## 步驟 1：build

**做法：**
- **Windows：** 雙擊 `build.bat`。
- **Linux：** 執行 `./build.sh`。

**結果：**
- `bench.json` 裡每一組有 `"src"` 的，都會用該原始碼加上它的 `"defines"` 編出 `EncoderApp` 和 `DecoderApp`，放到 `bins/<組名>/`。
- 每組約 3-5 分鐘，依序編譯。
- 最後一行要是 `build: all OK`。

**不會重複編：**
- 原始碼和 defines 都沒變的組，會顯示 `up to date` 並跳過。
- 改了程式碼或 defines，只有那幾組會重編。
- 強制全部重編：Windows 用 `build.bat --force`，Linux 用 `./build.sh --force`。

**紀錄：** `bins/<組名>/BUILD_INFO.json` 記錄了這組用的原始碼、defines、編譯時間和版本字串。

## 步驟 2：bench

**做法：**
- **Windows：** 雙擊 `bench.bat`。
- **Linux：** 執行 `./bench.sh`。它會在背景跑，SSH 登出也不會中斷，畫面上會印出看進度和停止的指令。

**流程：**
1. **檢查：** 執行檔能不能跑、cfg 和 YUV 在不在。有問題就停下來，告訴你缺什麼。
2. **編解碼：** 平行跑每一組 × 序列 × QP，已完成的會自動跳過，所以中斷後再執行一次就會接著跑。
3. **報告：** 算各組對 anchor 的 BD-rate，產生報告。

**結果：** 在 `results/<tag>/report/summary.md`。
- 最上面是總表：每組的 Y/U/V BD-rate、EncT、DecT。
- 下面是逐序列的表。
- `bdrate_summary.csv`：同樣的內容，可以用 Excel 開。
- `results_raw.csv`：每組 × 序列 × QP 的 kbps、PSNR 和時間。

**先試流程：** 第一次可以先跑冒煙測試，確認整個流程能跑完。只跑 BasketballPass 1 幀，約 10-20 分鐘：
- **Windows：** 開「命令提示字元」，執行 `bench.bat --smoke`。
- **Linux：** 執行 `./bench.sh --smoke`。

---

## bench.json：唯一要改的檔案

```json
{
  "anchor": {"src": "src/ECM"},
  "tests": {
    "B": {"src": "src/ECM", "defines": ["DIMD_EXP_B_SINGLE_STEP2=1"]},
    "C": {"src": "src/ECM", "defines": ["DIMD_EXP_C_SINGLE_2X2=1"]},
    "D": {"src": "src/ECM", "defines": ["DIMD_EXP_D_SINGLE_2X2_STEP2=1"]}
  },
  "run": {"cfgs": "AI", "classes": "C,D", "frames": 17, "tag": "AI_CD_17f"},
  "seq_dir": "yuv",
  "slots": 16
}
```

### 每一組怎麼寫

| 寫法 | 意思 |
|---|---|
| `"src": "src/ECM"` | ECM 原始碼資料夾。build 會編譯，結果放在 `bins/<組名>/` |
| `"defines": ["X=1", "Y=2"]` | 編譯時加的 define，等於 `-DX=1 -DY=2` |
| `"bin": "D:/my_build"` | 直接用現成的執行檔資料夾，不編譯。`"cfg_root"` 也要給，指到 cfg 資料夾 |

### 要跑什麼（`"run"`）

| 欄位 | 意思 |
|---|---|
| `cfgs` | `"AI"`，或 `"AI,RA,LB"` |
| `classes` | 例如 `"C,D"` 或 `"B,C,D,E"`。設成 `""` 就跑全部 CTC 類別 |
| `frames` | 每支序列讀前幾幀。AI 每 8 幀取 1 幀編，所以 `17` 會編第 0、8、16 幀。拿掉這個欄位就是完整 CTC 長度 |
| `tag` | 結果放在 `results/<tag>/` |

### 平行數（`"slots"`）

同時跑幾個工作。建議不要超過實體核心數，太多會讓 EncT/DecT 失真。

---

## 換一個新實驗

1. **放原始碼：**
   - **新的程式碼：** 放到 `src/` 底下，例如 `src/ECM_new/`，用 git clone、git worktree 或直接複製都可以。
   - **只是換 define：** 不用新的資料夾。
2. **改 `bench.json`：** 在 `"tests"` 加一組，例如：
   ```json
   "E": {"src": "src/ECM_new", "defines": ["MY_TOOL=1"]}
   ```
   - **不再需要的組：** 從 `"tests"` 刪掉。
   - **組名：** 用新的名稱，不要沿用舊的。
3. **步驟 1 build：** 只會編新的或有改過的組。
4. **步驟 2 bench：**
   - **`tag` 不變：** anchor 已經跑過的結果會直接沿用，只跑新的組。
   - **換了 anchor 的原始碼或 defines：** 請換一個新的 `tag`，否則會沿用舊 anchor 的結果。

---

## 要跑多久（粗估）

ECM 的 AI 編碼很慢。以筆電實測（416x240 一幀約 500 秒）粗估，16 個 slot，anchor 加 3 組 test 合計：

| `run` 設定 | 序列 | 時間 |
|---|---|---|
| `--smoke` | 1 | 10-20 分鐘 |
| AI，`classes` C,D，`frames` 17（預設） | 8 | 約半天 |
| AI，`classes` B,C,D,E，`frames` 17 | 15 | 約 2-3 天 |
| AI，全部類別，`frames` 17 | 22 | 約 1-2 週 |
| AI，完整 CTC 長度 | 22 | 數個月，不建議 |

工作站通常比筆電快。

---

## 問題排除

| 狀況 | 處理 |
|---|---|
| 找不到 Python | Windows：重新安裝並勾選 Add to PATH。Linux：`sudo apt install python3` |
| `cmake not found` | Windows：安裝 Visual Studio 的 C++ 桌面開發。Linux：`sudo apt install build-essential cmake` |
| build `FAILED` | 畫面會印出 `build/<組名>.log` 的最後幾行 |
| exe 不能執行（Windows） | 安裝 Microsoft 的 `vc_redist.x64.exe` |
| `Permission denied`（Linux） | `chmod +x *.sh` |
| YUV `MISSING` | 檢查 `bench.json` 的 `seq_dir` 和檔名（大小寫不拘） |
| `ENCODE FAILED` | 打開訊息裡提到的 `enc.log`，看最後幾行 |
| Linux 要停止 bench | `kill -- -$(cat results/bench.pid)` |
| Linux 上 `ENCODE FAILED (exit -11)`（segfault），解碼正常 | 已知問題：ECM-20 原版的編碼器用 GCC 15（例如 Ubuntu 26.04）編譯後，會在 ALF（`EncAdaptiveLoopFilter.cpp`）崩潰，和實驗的修改無關。請改用 GCC 11-14 編譯，例如 `sudo apt install g++-13`，再用 `CXX=g++-13 CC=gcc-13 ./build.sh --force` 重編。用 `g++ --version` 可以看目前的版本 |

## 進階指令

```
python tool/ecm_bench.py <指令> --config bench.json [選項]
```

**指令：**

| 指令 | 作用 |
|---|---|
| `build` | 步驟 1：編出執行檔 |
| `bench` | 步驟 2：檢查、編解碼、報告 |
| `check` | 只做檢查 |
| `list` | 列出需要的序列 |
| `run` | 只跑編解碼 |
| `report` | 只產生報告 |

**常用選項：**

| 選項 | 作用 |
|---|---|
| `--sides anchor,B` | 只處理指定的組 |
| `--cfgs`、`--classes`、`--seqs`、`--frames`、`--tag` | 暫時蓋過 `bench.json` 的 `run` |
| `--slots N` | 平行數 |
| `--force` | 重編，或重跑已完成的部分 |
| `--dry-run` | 只印出指令，不執行 |
