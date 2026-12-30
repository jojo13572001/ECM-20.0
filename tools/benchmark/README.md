# ECM 20 BD-rate benchmark（Windows 本機）

| 檔案 | 用途 |
|---|---|
| `ECM20_CTC_sequences.md` | CTC 要測的序列、類別、規格、各配置要跑哪些，以及依據與待確認處 |
| `ecm20_ctc_sequences.csv` | 同一份清單的 CSV |
| `ecm_bench.py` | 主程式：平行跑 anchor/test 編解碼、收集結果、算 BD-rate |
| `bdrate.py` | BD-rate 計算（PCHIP，已與 scipy 的 PchipInterpolator 對過，差異 < 1e-12 %；另有 poly 舊式算法） |
| `bench.example.json` | 設定檔範例 |
| `make_package.py` | 產生部署到工作站用的包（Windows zip 和 Linux tar.gz） |
| `package_files/` | 部署包裡的 `build`/`bench` 腳本、`bench.json` 範本和使用說明 `README.md` |

## 兩步驟：build，然後 bench

`bench.json` 裡每一組可以寫 `"src"`（ECM 原始碼資料夾）和 `"defines"`，要跑什麼寫在 `"run"` 裡。

```
python ecm_bench.py build --config bench.json   # 依序編出每一組到 bins/<組名>/；原始碼和 defines 沒變的組會跳過
python ecm_bench.py bench --config bench.json   # 檢查、編解碼、BD-rate 報告，一次做完
```

- **要點：** 換實驗時只改 `bench.json`，指令不變。
- **define 怎麼傳：** 用 `CMAKE_CXX_FLAGS_INIT` 加在 cmake 的預設旗標後面，所以 Windows 和 Linux 寫法一樣；Windows 會自動加 `/wd4723`。
- **組的寫法：**
  - 單一的 `"test"` 仍然可以用。
  - `"bin"` 表示直接用現成的執行檔，不編譯。

## 部署到工作站

```powershell
cd C:\Users\STE\Documents\git\ECM\tools\benchmark
python make_package.py --out C:\Users\STE\Documents\git\ECM_bench --bins-from <已經 build 過的包資料夾>
```

- **產生的檔案：**
  - `ECM_bench_windows.zip`：附編好的 `bins/`，含 VC++ DLL，工作站上 build 會直接跳過。
  - `ECM_bench_linux.tar.gz`：只有原始碼，在工作站上用 `build.sh` 編譯。
- **原始碼：** 兩個都帶這個 checkout 已 commit 的 HEAD，放在 `src/ECM/`。
- **使用方式：** 見包裡的 `README.md`。

## 有沒有現成的官方工具

- **JVET BD-rate Excel 範本**：官方做法是把每個序列 × QP 的 kbps、Y/U/V PSNR、EncT、DecT 貼進 CTC 文件附的 Excel 範本。範本在 jvet-experts.org 的 CTC 文件壓縮檔裡，我這邊連不上該網站，沒有拿到。`ecm_bench.py report` 會輸出 `paste_<配置>_<anchor|test>.tsv`，欄位順序是 kbps、Y、U、V、EncT、DecT，可直接貼進範本（貼之前對一下範本的欄位）。
- **ECM/VTM 原碼裡沒有官方的批次執行腳本**：ECM-20.0 的 `script/` 只有和 CTC 無關的工具。各實驗室多半用自己的叢集腳本，所以這裡自己寫了一版。
- 正式提案的數字請以官方 Excel 為準；`bdrate.py` 算法相同（piecewise cubic），差異應在 0.01 % 等級。

## 準備

1. **兩份 ECM 執行檔**：anchor 用原版 ECM 20，test 用你改過的版本，放在不同資料夾。用 Visual Studio 編 Release x64：
   ```powershell
   cd C:\Users\STE\Documents\git\ECM_test
   cmake -S . -B build -G "Visual Studio 17 2022" -A x64
   cmake --build build --config Release --target EncoderApp DecoderApp
   ```
   執行檔通常在 `bin\vs17\msvc-<版本>\x86_64\release\`，路徑以實際為準。
2. **YUV 序列**放在一個資料夾（可以有子資料夾），檔名要和 `cfg/per-sequence/*.cfg` 裡的 `InputFile` 一樣（不分大小寫）。
3. 複製 `bench.example.json` 為 `bench.json`，改路徑。`cfg_root` 指向各自原碼的 `cfg` 資料夾，test 若改了 cfg 就用 test 自己的。

## 使用

```powershell
cd C:\path\to\ecm20-benchmark

# 1. 檢查要哪些檔、本機找不找得到、總共幾 GB
python ecm_bench.py list --config bench.json --cfgs AI,RA,LB

# 2. 先看指令對不對（不執行）
python ecm_bench.py run --config bench.json --cfgs RA --seqs BQMall --dry-run

# 3. 快速驗證：Class C/D、每支只編前 33 幀，結果放在 out_dir\quick33
python ecm_bench.py all --config bench.json --cfgs RA,LB --classes C,D --frames 33

# 4. 正式 CTC（全長），可分批跑；已完成的會自動跳過，中斷後重跑同一指令即可續跑
python ecm_bench.py run --config bench.json --cfgs RA --classes B --slots 6
python ecm_bench.py report --config bench.json --cfgs AI,RA,LB
```

常用參數：

| 參數 | 作用 |
|---|---|
| `--cfgs AI,RA,LB,LP` | 要跑的配置（預設 AI,RA,LB） |
| `--classes B,C` / `--seqs BQMall,Cactus` | 只跑部分類別或序列 |
| `--optional` | 連 Class F、TGM 一起跑 |
| `--frames N` | 只讀前 N 幀（AI 會再每 8 幀取 1，例如 `--frames 17` 編 3 幀）。非 CTC，只用來驗證 |
| `--qps 22,27,32,37` | 改 QP 組 |
| `--slots N` | 平行容量。每個工作依類別佔用 `weights` 的格數（預設 A=4、B=2、其他=1），4K 編碼很吃記憶體 |
| `--sides test` | 只跑 test（anchor 已有結果時） |
| `--tag 名稱` | 結果放 `out_dir\名稱`，不同實驗分開 |
| `--no-decode` | 不解碼（就沒有 DecT） |
| `--verify` | 同時輸出 encoder 重建與 decoder 輸出，比對 md5 後刪掉（大序列很佔硬碟） |
| `--method poly` | 改用舊式三次多項式 BD-rate |

## 輸出（`out_dir\<tag>\report\`）

- `summary.md`：每個配置的逐序列 BD-rate（Y/U/V）、EncT、DecT，以及各類別平均與 Overall。
- `bdrate_summary.csv`：同上，CSV。
- `results_raw.csv`：每個 anchor/test × 序列 × QP 的 kbps、PSNR、時間。
- `paste_*.tsv`：貼 JVET Excel 範本用。
- 每個編碼的 `enc.log` / `dec.log` / `str.bin` 在 `out_dir\<tag>\<anchor|test>\<配置>\<序列>\QP??\`。

算法細節：BD-rate 用 log10(kbps) 對 PSNR 做 PCHIP 插值，在兩條曲線重疊的 PSNR 區間積分；類別值是該類序列的算術平均；EncT/DecT 是每支序列 4 個 QP 的時間總和比，類別取幾何平均。某類別有序列沒跑完時，Overall 會顯示「incomplete」，不會用不完整的資料算。

## 注意

- **時間很長**：以 ECM-speedup 專案 README 裡原版 ECM-20.0 的實測（RA、128×128、257 幀單核約 2,650 秒）線性外推，一支 1080p 序列一個 QP 的 RA 全長編碼在單核上大約要數天，4K 更久。這只是數量級參考。完整 CTC（RA 加 AI、LB）在筆電上不實際，建議筆電只做 `--frames` 的快速驗證或 Class C/D，完整 CTC 放伺服器跑。
- **記憶體**：先用 `--slots 2` 跑一支 Class A，看工作管理員的記憶體高峰，再調 `slots` 和 `weights`。
- **時間比要可信**：anchor 和 test 要在同一台機器、相近負載下跑。平行數太高會互相拖慢，EncT/DecT 會失真。腳本預設用 encoder 印的 `[user]` 時間；Windows 上 C 的 `clock()` 量的是牆鐘時間，所以兩者差不多。
- **預設把編碼程序設成低優先權**（`low_priority`），筆電還能正常用；量時間時可關掉。
- QP、IntraPeriod、per-class 對應、Overall 的類別組合都寫在 `ecm_bench.py` 開頭或 `bench.json`，對照 CTC 原文後可直接改。
