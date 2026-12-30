# ECM DIMD benchmark 部署包：給 Claude 的交接說明

**永遠用繁體中文回答使用者。**

## 這是什麼

ECM-20.0 的 DIMD 實驗 BD-rate benchmark 包。用同一份原始碼 `src/ECM` 編出 4 組執行檔，差別只在編譯時加的 define：

| 組 | define |
|---|---|
| anchor | （無） |
| B | `DIMD_EXP_B_SINGLE_STEP2=1` |
| C | `DIMD_EXP_C_SINGLE_2X2=1` |
| D | `DIMD_EXP_D_SINGLE_2X2_STEP2=1` |

要跑什麼寫在 `bench.json` 的 `"run"`：目前是 AI、class C/D/E（11 條序列）、`frames` 17，tag `AI_CDE_17f`。
AI 的 `TemporalSubsampleRatio` 是 8，所以每條實際編第 0、8、16 張。

程式只用 Python 3 標準函式庫。主程式是 `tool/ecm_bench.py`；`build.sh`/`bench.sh`（Windows 是 `.bat`）只是包裝。

## 部署步驟（使用者只要兩步：build、bench）

1. **確認工具**：`python3 --version`、`cmake --version`、`g++ --version`。
   - 缺工具時要 `sudo apt install -y python3 cmake g++ make`。**sudo 密碼讓使用者自己輸入**，不要代輸；也可以不用 sudo，改用 `pip install --user cmake`。
   - **GCC 15 不能用**：ECM-20 編碼器（原版 ECM-20 也一樣）在 GCC 15.2 會 segfault，位置是 `EncAdaptiveLoopFilter::deriveCtbAlfEnableFlags`（ALF，NULL 寫入）。要改用 GCC 11–14，例如 `CXX=g++-13 CC=gcc-13 ./build.sh --force`。
2. **YUV**：把 11 個序列放進 `yuv/`。也可以把 `bench.json` 的 `seq_dir` 改成序列所在的資料夾，子資料夾會自動搜尋。用 `python3 tool/ecm_bench.py list --config bench.json` 確認 `0 missing`。
3. **編譯**：`./build.sh`。每組約 6–8 分鐘，最後要顯示 `build: all OK`。執行檔會放在 `bins/<組名>/`；原始碼和 define 沒變就會自動跳過。
4. **試跑**：`FG=1 ./bench.sh --smoke`，跑 BasketballPass、1 張、4 個 QP、4 組。要 16 個工作 0 failed，報告在 `results/smoke/report/summary.md`。
5. **正式跑**：`./bench.sh`，會用 setsid/nohup 在背景跑。
   - 看進度：`tail -f results/bench_*.log`
   - 停止：`kill -- -$(cat results/bench.pid)`
   - 續跑：再執行一次 `./bench.sh`，已完成的工作會跳過。
6. **報告**：`results/AI_CDE_17f/report/summary.md`，Overview 表格裡是 B/C/D 對 anchor 的 Y/U/V BD-rate 和 EncT/DecT。

同時跑的工作數由 `bench.json` 的 `slots`（16）決定，也可以用 `--slots N` 覆蓋。建議不要超過實體核心數。

## 參考數值（Windows 上 `--smoke` 的結果：BasketballPass、1 張畫面）

| 組 | Y | U | V |
|---|---:|---:|---:|
| B | 0.34% | -1.28% | -0.42% |
| C | -0.15% | 3.43% | -1.76% |
| D | 0.27% | 0.68% | 0.28% |

不同平台編出的執行檔解碼結果完全一致（已驗證 Windows MSVC 與 Linux GCC 15 的 decoder 輸出相同），所以在工作站跑 `--smoke` 得到的 BD-rate 應該要和上面一致；不一致就表示執行檔或設定有問題。EncT/DecT 會因機器不同而變，不用比。

## 規則

- 不要 git push，不要動 `src/ECM` 的原始碼。
- 刪除檔案或重跑（`--force`）之前先問使用者。
- 執行時間比只跟同一批跑的 anchor 比才有意義。
