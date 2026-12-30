@rem ===== 3_run.bat and 4_report.bat both read these settings =====
@rem CFGS    : configurations, e.g. AI  or  AI,RA,LB
@rem CLASSES : classes, e.g. C,D  or  B,C,D,E ; leave empty for every CTC class
@rem FRAMES  : input frames per sequence (AI codes 1 of every 8); leave empty for full CTC length
@rem TAG     : result folder name, results\<TAG>
set CFGS=AI
set CLASSES=C,D
set FRAMES=17
set TAG=AI_CD_17f
