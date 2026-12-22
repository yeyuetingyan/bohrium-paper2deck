# Demo（示意夹具，不是正式案例）

本目录是合成接口示例：`reading.json` 的坐标、像素、表格数据均为示意，不代表真实实验。

## 调用

避免在包目录生成二进制图：把本目录复制到临时目录再生成图并运行。

```bash
cp -r examples/demo /tmp/demo-chartparse
cd /tmp/demo-chartparse
# 假设包目录在 /path/to/t1-chartparse
python /path/to/t1-chartparse/examples/demo/make_demo_png.py --out demo_chart.png
# 或直接：python make_demo_png.py --out demo_chart.png

python /path/to/t1-chartparse/scripts/chart_prep.py --input . --work ./work
python /path/to/t1-chartparse/scripts/chart_extract.py --work ./work
python /path/to/t1-chartparse/scripts/chart_check.py --work ./work
python /path/to/t1-chartparse/scripts/chart_assemble.py --input . --work ./work --out ./out
```

## 示意输出（示例，不是正式结果）

`demo_chart.png` 为 320×240 白底，轴 x=40..280（0→10 s）、y=200..20（0→100 mV）；两个点：
- red 像素 `[160,110]` → `x=5`、`y=50`；
- blue 像素 `[240,70]` → `x≈8.3333`、`y≈72.2222`。

运行后 `result.json` 的 `figures[0].series` 应出现上述点，`chart_check.py` 应 9 项全过；`table1.csv` 解析为 2 行 × 3 列。以上为手写接口示意，实际以运行输出为准；本目录不是正式测试案例。
