# ECM 20 CTC 測試序列與配置

## 依據與可信度

| 項目 | 來源 | 可信度 |
|---|---|---|
| 序列檔名、解析度、frame rate、bit depth、幀數 | ECM-20.0 的 `cfg/per-sequence/*.cfg`（讀自 GitHub 公開的 4KVCD/ECM-speedup，README 與 `version.h` 標明是 ECM-20.0，並說 cfg 未改動） | 高。仍建議用你本機 ECM 20 的 `cfg/per-sequence` 對一次，腳本執行時本來就讀本機 cfg |
| 各類別的 per-class 設定（CTU 256、分割深度、QpOutValCb、Class F 的 IBC 等） | ECM-20.0 `cfg/per-class/*.cfg` | 高（檔案內容）；「哪個檔案套在哪個類別/配置」是依檔名推斷 |
| AI 每 8 幀取 1 幀 | `encoder_intra_ecm.cfg`：`TemporalSubsampleRatio: 8` | 高 |
| RA GOP 32、encoder 要求 IntraPeriod 是 GOP 的倍數 | `encoder_randomaccess_ecm.cfg`、`EncAppCfg.cpp` 的檢查 | 高 |
| 類別 × 配置矩陣、Overall 包含哪些類別、QP 22/27/32/37、RA IntraPeriod 32/64 | 依 JVET CTC 慣例（VTM CTC 與歷屆 ECM CTC 的寫法），**沒有讀到 ECM 20 對應的 CTC 原文** | 中，請對原文確認 |
| ECM CTC 文件編號 | 推斷：ITU 2025 年 1 月的 ECM 簡報寫 ECM-15 是 2024 年 11 月 JVET-AJ 會議的產出（演算法描述 JVET-AJ2025），ECM CTC 由 AHG12 維護。照此推，ECM 20 對應的 CTC 應是 JVET-AO2017 或之後的版本 | 低，未查證 |

查不到的原因：jvet-experts.org（JVET 文件站）和 vcgit.hhi.fraunhofer.de（ECM 官方 GitLab）從我這邊都連不上，所以 CTC 原文和官方 BD-rate Excel 範本我都沒有讀到。

**請對原文確認的四件事**：(1) QP 組；(2) RA 的 IntraPeriod 規則（尤其 50 fps）；(3) Class D、F、TGM 是否必跑、是否計入 Overall；(4) LP（Low-delay P）是否仍在 ECM CTC 必跑項目內。這四項在 `ecm_bench.py` 和 `bench.json` 都能改。

## 序列清單（30 支，其中 F 與 TGM 共 8 支為選跑）

M = 必跑並計入 Overall；M\* = 要跑、單獨列出，但不計入 Overall；O = 選跑；- = 不跑。
「AI 幀數」= 每 8 幀取 1 幀後實際編碼的幀數。大小以 4:2:0、>8 bit 用 2 bytes/sample 計算。

| 類別 | 序列 | YUV 檔名 | 解析度 | fps | bit | 幀數 | AI 幀數 | 檔案 GB | AI | RA | LB | LP |
|---|---|---|---|---:|---:|---:|---:|---:|---|---|---|---|
| A1 | Tango2 | `Tango2_3840x2160_60fps_10bit_420.yuv` | 3840x2160 | 60 | 10 | 294 | 37 | 7.32 | M | M | - | - |
| A1 | FoodMarket4 | `FoodMarket4_3840x2160_60fps_10bit_420.yuv` | 3840x2160 | 60 | 10 | 300 | 38 | 7.46 | M | M | - | - |
| A1 | Campfire | `Campfire_3840x2160_30fps_10bit_420_bt709_videoRange.yuv` | 3840x2160 | 30 | 10 | 300 | 38 | 7.46 | M | M | - | - |
| A2 | CatRobot | `CatRobot_3840x2160_60fps_10bit_420_jvet.yuv` | 3840x2160 | 60 | 10 | 300 | 38 | 7.46 | M | M | - | - |
| A2 | DaylightRoad2 | `DaylightRoad2_3840x2160_60fps_10bit_420.yuv` | 3840x2160 | 60 | 10 | 300 | 38 | 7.46 | M | M | - | - |
| A2 | ParkRunning3 | `ParkRunning3_3840x2160_50fps_10bit_420.yuv` | 3840x2160 | 50 | 10 | 300 | 38 | 7.46 | M | M | - | - |
| B | MarketPlace | `MarketPlace_1920x1080_60fps_10bit_420.yuv` | 1920x1080 | 60 | 10 | 600 | 75 | 3.73 | M | M | M | M |
| B | RitualDance | `RitualDance_1920x1080_60fps_10bit_420.yuv` | 1920x1080 | 60 | 10 | 600 | 75 | 3.73 | M | M | M | M |
| B | Cactus | `Cactus_1920x1080_50.yuv` | 1920x1080 | 50 | 8 | 500 | 63 | 1.56 | M | M | M | M |
| B | BasketballDrive | `BasketballDrive_1920x1080_50.yuv` | 1920x1080 | 50 | 8 | 500 | 63 | 1.56 | M | M | M | M |
| B | BQTerrace | `BQTerrace_1920x1080_60.yuv` | 1920x1080 | 60 | 8 | 600 | 75 | 1.87 | M | M | M | M |
| C | BasketballDrill | `BasketballDrill_832x480_50.yuv` | 832x480 | 50 | 8 | 500 | 63 | 0.30 | M | M | M | M |
| C | BQMall | `BQMall_832x480_60.yuv` | 832x480 | 60 | 8 | 600 | 75 | 0.36 | M | M | M | M |
| C | PartyScene | `PartyScene_832x480_50.yuv` | 832x480 | 50 | 8 | 500 | 63 | 0.30 | M | M | M | M |
| C | RaceHorsesC | `RaceHorses_832x480_30.yuv` | 832x480 | 30 | 8 | 300 | 38 | 0.18 | M | M | M | M |
| D | BasketballPass | `BasketballPass_416x240_50.yuv` | 416x240 | 50 | 8 | 500 | 63 | 0.07 | M\* | M\* | M\* | M\* |
| D | BQSquare | `BQSquare_416x240_60.yuv` | 416x240 | 60 | 8 | 600 | 75 | 0.09 | M\* | M\* | M\* | M\* |
| D | BlowingBubbles | `BlowingBubbles_416x240_50.yuv` | 416x240 | 50 | 8 | 500 | 63 | 0.07 | M\* | M\* | M\* | M\* |
| D | RaceHorses | `RaceHorses_416x240_30.yuv` | 416x240 | 30 | 8 | 300 | 38 | 0.04 | M\* | M\* | M\* | M\* |
| E | FourPeople | `FourPeople_1280x720_60.yuv` | 1280x720 | 60 | 8 | 600 | 75 | 0.83 | M | - | M | M |
| E | Johnny | `Johnny_1280x720_60.yuv` | 1280x720 | 60 | 8 | 600 | 75 | 0.83 | M | - | M | M |
| E | KristenAndSara | `KristenAndSara_1280x720_60.yuv` | 1280x720 | 60 | 8 | 600 | 75 | 0.83 | M | - | M | M |
| F | ArenaOfValor | `ArenaOfValor_1920x1080_60_8bit_420.yuv` | 1920x1080 | 60 | 8 | 600 | 75 | 1.87 | O | O | O | O |
| F | BasketballDrillText | `BasketballDrillText_832x480_50.yuv` | 832x480 | 50 | 8 | 500 | 63 | 0.30 | O | O | O | O |
| F | SlideEditing | `SlideEditing_1280x720_30.yuv` | 1280x720 | 30 | 8 | 300 | 38 | 0.41 | O | O | O | O |
| F | SlideShow | `SlideShow_1280x720_20.yuv` | 1280x720 | 20 | 8 | 500 | 63 | 0.69 | O | O | O | O |
| TGM | FlyingGraphics | `sc_flyingGraphics_1920x1080_60_8bit_420.yuv` | 1920x1080 | 60 | 8 | 300 | 38 | 0.93 | O | O | O | O |
| TGM | Desktop | `sc_desktop_1920x1080_60_8bit_420.yuv` | 1920x1080 | 60 | 8 | 600 | 75 | 1.87 | O | O | O | O |
| TGM | Console | `sc_console_1920x1080_60_8bit_420.yuv` | 1920x1080 | 60 | 8 | 600 | 75 | 1.87 | O | O | O | O |
| TGM | ChineseEditing | `ChineseEditing_1920x1080_60_8bit_420.yuv` | 1920x1080 | 60 | 8 | 600 | 75 | 1.87 | O | O | O | O |

### 需要下載的總量

| 類別 | GB |
|---|---:|
| A1 | 22.2 |
| A2 | 22.4 |
| B | 12.5 |
| C | 1.1 |
| D | 0.3 |
| E | 2.5 |
| 必跑合計（A1–E） | **61.0** |
| F（選跑） | 3.3 |
| TGM（選跑） | 6.5 |
| 全部 | 70.8 |

只跑 LB/LP 不需要 Class A（省 44.6 GB）；只跑 RA 不需要 Class E。

## 各配置設定

| 配置 | 主 cfg | 必跑類別 | Overall 平均 | 其他 |
|---|---|---|---|---|
| AI | `encoder_intra_ecm.cfg` | A1 A2 B C D E | A1 A2 B C E | 每 8 幀編 1 幀；Class A 加 `per-class/classA.cfg`（CTU 256） |
| RA | `encoder_randomaccess_ecm.cfg` | A1 A2 B C D | A1 A2 B C | GOP 32；IntraPeriod 20/24/30 fps 用 32、50/60 fps 用 64；A/B/C/D 各有 `classX_randomaccess.cfg` |
| LB | `encoder_lowdelay_ecm.cfg` | B C D E | B C E | Class B 加 `classB_lowdelay.cfg` |
| LP | `encoder_lowdelay_P_ecm.cfg` | B C D E | B C E | 同 LB |

- QP：22、27、32、37（四個點算 BD-rate）。
- 幀數：RA/LB/LP 編全長（上表「幀數」），AI 為全長每 8 幀取 1。
- Class F 與 TGM（螢幕內容）在 AI/RA 加 `classF.cfg`，LB/LP 加 `classF_lowdelay.cfg`；TGM 用 classF 是我的推斷，ECM-20.0 沒有專給 TGM 的檔案（`classSCC.cfg` 是 VTM 時代的設定）。
- BD-rate 用 piecewise cubic 插值（JVET CTC 的 Excel 範本），EncT/DecT 是 test/anchor 時間比。

## 同一個 cfg 資料夾裡的其他序列組（不是 ECM CTC）

- `per-sequence-Cfe2025`：30 支 CfE 2025 測試序列（GLH、HRC、HRU、SLH、SRH、SRU、URH 等組）。
- `per-sequence-gaming`、`per-sequence-HDR`、`per-sequence-non-420`：遊戲、HDR、非 4:2:0 的 cfg。
