# 公开材料示例

手写数字识别案例使用 scikit-learn 发布的实验和结果。示例使用自定义契约。

~~~powershell
python skill/src/reproduce.py --input skill/examples/digits --out work/digits
python skill/scripts/verify_quotes.py --input skill/examples/digits --result work/digits/result.json
python skill/scripts/selfcheck.py --out work/selfcheck
~~~

预期状态为 partial。示意参数句为“支持向量分类器采用 gamma=0.001 [source Classification／配置键 gamma]”。基线、原始运行环境及跨采集来源评估的信息列为缺口。

[scikit-learn 原始案例](https://scikit-learn.org/stable/auto_examples/classification/plot_digits_classification.html)
