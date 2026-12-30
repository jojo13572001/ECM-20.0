# ===== 3_run.sh and 4_report.sh both read these settings =====
# CFGS    : configurations, e.g. AI  or  AI,RA,LB
# CLASSES : classes, e.g. C,D  or  B,C,D,E ; empty = every CTC class
# FRAMES  : input frames per sequence (AI codes 1 of every 8); empty = full CTC length
# TAG     : result folder name, results/<TAG>
CFGS=AI
CLASSES=C,D
FRAMES=17
TAG=AI_CD_17f
