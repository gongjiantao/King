# 双色球每日预测参考系统

这个目录里的系统会读取 `lot_zhcw_ssq.txt` 历史开奖文本，生成每天固定的一组双色球预测参考，并保存到 `predictions/` 目录。

> 彩票开奖是随机事件。本系统只做历史数据统计和娱乐参考，不保证中奖，也不应作为投入资金的依据。

## 文件

- `lottery_predictor.py`：核心命令行程序。
- `web_server.py`：本地 Web 服务和 API。
- `run_web.ps1`：前端界面启动脚本。
- `web/`：前端页面、样式和交互脚本。
- `daily_predict.ps1`：每天一键运行脚本。
- `lot_zhcw_ssq.txt`：历史开奖文本数据。
- `predictions/`：运行后自动生成，保存当天 `.txt` 和 `.json` 结果。

## 使用

启动前端界面：

```powershell
.\run_web.ps1
```

然后打开：

```text
http://127.0.0.1:8765
```

查看历史数据概览：

```powershell
python .\lottery_predictor.py summary --data .\lot_zhcw_ssq.txt
```

生成当天 5 组预测：

```powershell
python .\lottery_predictor.py predict --data .\lot_zhcw_ssq.txt --count 5
```

或使用 PowerShell 入口：

```powershell
.\daily_predict.ps1
```

指定日期和组数：

```powershell
.\daily_predict.ps1 -Date 2026-06-06 -Count 8
```

做一个简单历史回测：

```powershell
python .\lottery_predictor.py backtest --data .\lot_zhcw_ssq.txt --limit 120 --count 5
```

## 每天自动运行

可以用 Windows 任务计划程序每天固定时间运行：

```powershell
schtasks /Create /TN "SSQDailyPredict" /TR "powershell -NoProfile -ExecutionPolicy Bypass -File D:\demo\King\daily_predict.ps1" /SC DAILY /ST 09:00
```

如果要修改时间，把 `09:00` 换成你想要的时间。

## 算法思路

系统会综合这些因素给号码打参考分：

- 全量出现频率
- 最近 120 期热度
- 最近趋势变化
- 当前遗漏值
- 红球历史共现关系
- 奇偶、和值、跨度、三区分布、连号、上期重复数等结构约束

同一天、同一份数据的输出是固定的；如果更新 `lot_zhcw_ssq.txt`，或指定不同日期，结果会变化。
