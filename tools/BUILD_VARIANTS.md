# DIMD 降採樣實驗：編譯設定

修改內容和結果見 [DIMD_CHANGES.md](DIMD_CHANGES.md)。

只改 single-line luma DIMD 路徑（I slice、luma 面積 < 128）；adaptive HoG、chroma DIMD、MDIP、MTSS 和 transform 推導都和 ECM-20.0 相同。各組只差一個編譯期 define，原始碼都是 `dimd-ss` 分支同一份。define 用 `CMAKE_CXX_FLAGS` 傳入，也可以直接改 `TypeDef.h` 裡的預設值。一次只能開一個。

| 組 | define | 內容 | exe |
|---|---|---|---|
| anchor | （不加） | ECM-20.0 原版 | `bins/anchor/` |
| B | `DIMD_EXP_B_SINGLE_STEP2=1` | 運算子照 ECM-20.0 的選擇，template 步距 2 | `bins/B/` |
| C | `DIMD_EXP_C_SINGLE_2X2=1` | 3x3 改成 2x2，步距 1 | `bins/C/` |
| D | `DIMD_EXP_D_SINGLE_2X2_STEP2=1` | 3x3 改成 2x2，步距 2 | `bins/D/` |

`DIMD_SOBEL_COUNTER`（預設 1）會在程式結束時印出 luma DIMD 的呼叫次數和梯度運算次數，四組都有，`summary.txt` 的 calls/grad 欄位就是它。

`build_*/` 和 `bins/` 都在 `.gitignore` 裡，不進 repo。

## 重編（PowerShell，以 D 為例）

exe 會輸出到原始碼目錄的 `bin/`，所以一次只編一組，編完把 `EncoderApp.exe`、`DecoderApp.exe` 複製到 `bins/<組名>/`。

```
cd C:\Users\STE\Documents\git\ECM
cmake -S . -B build_D -G "Visual Studio 18 2026" -A x64 "-DCMAKE_CXX_FLAGS=/DWIN32 /D_WINDOWS /W3 /GR /EHsc /wd4723 /DDIMD_EXP_D_SINGLE_2X2_STEP2=1"
cmake --build build_D --config Release --target EncoderApp DecoderApp
```

anchor 的 `CMAKE_CXX_FLAGS` 不加最後那個 `/D...`。

## 跑法和結果

- 腳本：`tools/bdrate_runs/run_ai_16f.py`（`run [workers]` 編解碼、`dectime [reps]` 量解碼時間、`report` 產生 summary）。exe 讀 `bins/<組名>/`，輸出寫到 repo 外的 `ECM_bdrate_runs/ai_16f/`。
- 結果：`tools/bdrate_runs/results/ai_16f/summary.txt`、`dectime.txt`。
- 設定：AI，BasketballPass 416x240，16 個編碼幀（輸入 0, 8, …, 120），QP 22/27/32/37，四組同一批次編碼。

## 與結果的一致性驗證

- 清理前的版本（commit `bf22930`，組名還是 B1/C1/D1）：在乾淨目錄重編 DecoderApp，解 `ai_16f` 現有的 16 個 bitstream（4 QP × 4 段），四組輸出和原本的 `dec_rec.yuv` 逐位元相同，DIMD 計數也相同。
- 清理後的版本（這個 commit）：只刪掉最後一輪四組都沒開的分支（第 2 輪的 B/C/D、adaptive HoG 步距 2、`DIMD_SS_VERIFY`、`DIMD_VAR_COMPARE`），並把 define 改名。用新腳本 `report` 從現有 log 重新產生的 `summary.txt` 和原版相同（只差組名）。
- 清理後的版本也在乾淨目錄用上表的 define 重編 anchor/B/C/D 的 DecoderApp，解同樣 16 個 bitstream，四組都和 `dec_rec.yuv` 逐位元相同，DIMD 計數也相同。
- 只驗證解碼端：沒有用清理後的程式碼重新編碼。
