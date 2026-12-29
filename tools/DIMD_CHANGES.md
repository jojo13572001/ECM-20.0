# DIMD 降採樣實驗：修改說明

分支 `dimd-ss`（ss = subsampling），基準是 ECM-20.0（commit `0245dff`）。編譯方式見 [BUILD_VARIANTS.md](BUILD_VARIANTS.md)。

## 目的

降低 luma DIMD（Decoder-side Intra Mode Derivation）的運算量。DIMD 會在區塊周圍已重建的 template 上逐點算梯度，再累加成方向直方圖來推導 intra 模式；解碼端每個用到 DIMD 的區塊都要算一次。這組實驗看能不能用更少的梯度運算，得到幾乎相同的壓縮效率。

## 改動範圍

只改 single-line luma DIMD 路徑，也就是 `IntraPrediction::deriveDimdMode` 裡不走 adaptive HoG 的那一支：I slice 且 luma 面積 < 128 的區塊。

以下都和 ECM-20.0 相同：
- adaptive HoG（非 I slice，或 luma 面積 ≥ 128 的區塊）
- chroma DIMD
- MDIP、MTSS、transform 推導等其他用到 `buildHistogram` 的地方

ECM-20.0 原本的做法：luma 面積 ≤ 32 的區塊用 2x2 邊緣運算子（JVET-AJ0203），其他用 3x3；template 上每個位置都算（步距 1）。

## 各組

一次只能開一個 define；全部不開就是 anchor（ECM-20.0 原版）。

| 組 | define | 邊緣運算子 | 步距 |
|---|---|---|---|
| anchor | （不加） | ECM-20.0 原本的選擇 | 1 |
| B | `DIMD_EXP_B_SINGLE_STEP2` | ECM-20.0 原本的選擇 | 2 |
| C | `DIMD_EXP_C_SINGLE_2X2` | 一律 2x2 | 1 |
| D | `DIMD_EXP_D_SINGLE_2X2_STEP2` | 一律 2x2 | 2 |

**步距 2（B、D）：** 左邊那一行、上方那一列的 template，從起點開始每隔一個位置才算梯度，算的位置減半。左上角那一小塊不套用步距。

**一律 2x2（C、D）：** 原本面積在 33～127 之間、用 3x3 的區塊也改用 2x2。2x2 時 ECM 會讓 template 往區塊靠近一條線（`recoLineOffset` 從 1 變 0），template 長度也跟著變；左上角原本是 2x2 個位置（各做一次 3x3 運算），會變成只算 1 個位置（2x2 運算）。這些都是 ECM 在 2x2 模式下本來就有的行為，這次只是讓更大的區塊也用它。

## 修改的檔案

和 ECM-20.0 相比，5 個檔案共新增 101 行、修改 1 行，都在 `source/Lib/CommonLib/`：

| 檔案 | 內容 |
|---|---|
| `TypeDef.h` | 三個實驗 define（預設 0）、「最多開一個」的檢查，以及推導出的 `DIMD_FORCE_2X2_LUMA_SINGLE`（C 或 D）、`DIMD_TMPL_SUBSAMPLE`（B 或 D）、`DIMD_SOBEL_COUNTER`（預設 1） |
| `CommonDef.h` | `DIMD_SS_STEP_ALONG = 2`（只在 B、D 時定義） |
| `IntraPrediction.cpp` | `deriveDimdMode` 的 single-line 路徑：C、D 時固定用 2x2；B、D 時左邊、上方的 `buildHistogram` 傳入步距；計數器的進出點 |
| `UnitTools.h` / `UnitTools.cpp` | `buildHistogram` 多一個預設為 1 的步距參數（B、D 才有）；計數器變數、程式結束時印出結果；在 `buildHistogram` 和 `buildHistogramAdaptive` 每次算梯度的地方計數 |

**計數器（`DIMD_SOBEL_COUNTER`）：** 只在 luma `deriveDimdMode` 裡計數，程式結束時印出：

```
[DIMD counter] luma DIMD calls: …, gradient evaluations: …, average per call: …
[DIMD counter split] single-line calls: …, gradient evaluations: …; adaptive calls: …, gradient evaluations: …
```

它只用來量運算量，不影響編解碼結果；四組（含 anchor）都會印。

## 結果（最後一輪 `ai_16f`）

AI，BasketballPass 416x240，16 個編碼幀（輸入第 0, 8, …, 120 幀），QP 22/27/32/37，四組在同一批次編碼。完整數據在 [results/ai_16f/summary.txt](bdrate_runs/results/ai_16f/summary.txt)。

| vs anchor | Y BD-rate | U | V | 編碼時間 | 解碼時間 | 梯度運算（全部） | 梯度運算（single-line） |
|---|---|---|---|---|---|---|---|
| B | 0.01% | -0.05% | 0.27% | 100.5% | 99.5% | 91.7% | 56.6% |
| C | 0.00% | 0.77% | 0.35% | 100.9% | 99.6% | 99.8% | 101.5% |
| D | 0.11% | -0.19% | 0.17% | 100.0% | 100.2% | 90.2% | 52.8% |

三組的 MD5 都 OK（encoder 重建和 decoder 輸出相同）。

**怎麼看：**
- **B、D：** single-line 路徑的梯度運算減少到約 53～57%。全部 luma DIMD 只減少約 8～10%，因為大部分運算在 adaptive HoG 那一支。
- **C：** 梯度運算次數沒有減少（single-line 101.5%），因為 2x2 本身算的位置數差不多；它省的是每次運算的成本（2x2 比 3x3 少乘加），這個計數器量不到。
- **雜訊：** 每 4 幀一段分開算的 Y BD-rate，標準差是 B 0.14%、C 0.08%、D 0.06%。所以 0.1% 左右的差異還在雜訊範圍內。
- **時間：** 編解碼時間差都在 ±1% 內，在這個量測精度下看不出差別。

## 限制

- 只測了一個序列（BasketballPass，Class D）、AI 設定、16 幀。要下結論需要完整 CTC。
- 計數器量的是梯度運算次數，不是實際的運算量或時間。

## 驗證

最後整理成目前的程式碼後，在乾淨目錄重編四組的 DecoderApp，解 `ai_16f` 的 16 個 bitstream，輸出和原本的 `dec_rec.yuv` 逐位元相同，DIMD 計數也相同。只驗證了解碼端，細節見 [BUILD_VARIANTS.md](BUILD_VARIANTS.md)。
