#!/usr/bin/env python3
"""Daily SSQ lottery reference generator based on historical text data.

This tool is for statistical analysis and entertainment only. Lottery draws are
random events, so no method can guarantee winning numbers.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import random
from collections import Counter
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from typing import Iterable


RED_BALLS = tuple(range(1, 34))
BLUE_BALLS = tuple(range(1, 17))


@dataclass(frozen=True)
class Draw:
    order: int
    date: dt.date
    issue: str
    reds: tuple[int, int, int, int, int, int]
    blue: int


@dataclass(frozen=True)
class ModelStats:
    latest: Draw
    total_draws: int
    date_start: dt.date
    date_end: dt.date
    red_scores: dict[int, float]
    blue_scores: dict[int, float]
    red_full: Counter[int]
    red_recent: Counter[int]
    blue_full: Counter[int]
    blue_recent: Counter[int]
    red_omission: dict[int, int]
    blue_omission: dict[int, int]
    pair_counter: Counter[tuple[int, int]]
    signature: str


@dataclass(frozen=True)
class Prediction:
    rank: int
    reds: tuple[int, int, int, int, int, int]
    blue: int
    score: float
    reasons: tuple[str, ...]


def read_text_lines(path: Path) -> list[str]:
    encodings = ("utf-8-sig", "utf-8", "gb18030")
    for encoding in encodings:
        try:
            return path.read_text(encoding=encoding).splitlines()
        except UnicodeDecodeError:
            continue
    return path.read_text(errors="ignore").splitlines()


def load_draws(path: Path) -> list[Draw]:
    if not path.exists():
        raise FileNotFoundError(f"data file not found: {path}")

    draws: list[Draw] = []
    for line in read_text_lines(path):
        row = next(csv.reader([line.strip()]))
        if len(row) < 10:
            continue

        try:
            order = int(row[0].strip())
            draw_date = dt.date.fromisoformat(row[1].strip())
            issue = row[2].strip()
            reds = tuple(int(row[i].strip()) for i in range(3, 9))
            blue = int(row[9].strip())
        except (ValueError, IndexError):
            continue

        if len(reds) != 6 or len(set(reds)) != 6:
            continue
        if any(n not in RED_BALLS for n in reds) or blue not in BLUE_BALLS:
            continue

        draws.append(
            Draw(
                order=order,
                date=draw_date,
                issue=issue,
                reds=tuple(sorted(reds)),  # type: ignore[arg-type]
                blue=blue,
            )
        )

    if not draws:
        raise ValueError("no valid draw rows were parsed from the data file")

    unique_by_issue: dict[str, Draw] = {}
    for draw in draws:
        unique_by_issue[draw.issue] = draw
    return sorted(unique_by_issue.values(), key=lambda d: (d.date, d.issue))


def minmax(values: dict[int, float]) -> dict[int, float]:
    low = min(values.values())
    high = max(values.values())
    if math.isclose(high, low):
        return {key: 0.5 for key in values}
    return {key: (value - low) / (high - low) for key, value in values.items()}


def omission(draws: list[Draw], balls: Iterable[int], field: str) -> dict[int, int]:
    result: dict[int, int] = {}
    for ball in balls:
        missed = 0
        for draw in reversed(draws):
            values = draw.reds if field == "reds" else (draw.blue,)
            if ball in values:
                break
            missed += 1
        result[ball] = missed
    return result


def data_signature(draws: list[Draw]) -> str:
    latest = draws[-1]
    basis = (
        f"{len(draws)}|{latest.issue}|{latest.date.isoformat()}|"
        f"{'-'.join(f'{n:02d}' for n in latest.reds)}|{latest.blue:02d}"
    )
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16]


def build_scores(draws: list[Draw]) -> ModelStats:
    latest = draws[-1]
    recent_window = min(120, len(draws))
    trend_window = min(36, len(draws))
    baseline_window = min(120, max(1, len(draws) - trend_window))

    recent_draws = draws[-recent_window:]
    trend_draws = draws[-trend_window:]
    baseline_draws = draws[-trend_window - baseline_window : -trend_window] or draws

    red_full = Counter(n for draw in draws for n in draw.reds)
    red_recent = Counter(n for draw in recent_draws for n in draw.reds)
    red_trend = Counter(n for draw in trend_draws for n in draw.reds)
    red_base = Counter(n for draw in baseline_draws for n in draw.reds)

    blue_full = Counter(draw.blue for draw in draws)
    blue_recent = Counter(draw.blue for draw in recent_draws)
    blue_trend = Counter(draw.blue for draw in trend_draws)
    blue_base = Counter(draw.blue for draw in baseline_draws)

    red_miss = omission(draws, RED_BALLS, "reds")
    blue_miss = omission(draws, BLUE_BALLS, "blue")

    red_freq_norm = minmax({n: float(red_full[n]) for n in RED_BALLS})
    red_recent_norm = minmax({n: float(red_recent[n]) for n in RED_BALLS})
    red_omission_norm = minmax({n: min(red_miss[n], 80.0) for n in RED_BALLS})
    red_trend_norm = minmax(
        {
            n: red_trend[n] / max(1, len(trend_draws))
            - red_base[n] / max(1, len(baseline_draws))
            for n in RED_BALLS
        }
    )

    blue_freq_norm = minmax({n: float(blue_full[n]) for n in BLUE_BALLS})
    blue_recent_norm = minmax({n: float(blue_recent[n]) for n in BLUE_BALLS})
    blue_omission_norm = minmax({n: min(blue_miss[n], 40.0) for n in BLUE_BALLS})
    blue_trend_norm = minmax(
        {
            n: blue_trend[n] / max(1, len(trend_draws))
            - blue_base[n] / max(1, len(baseline_draws))
            for n in BLUE_BALLS
        }
    )

    red_scores: dict[int, float] = {}
    for n in RED_BALLS:
        score = (
            0.34 * red_recent_norm[n]
            + 0.25 * red_freq_norm[n]
            + 0.22 * red_omission_norm[n]
            + 0.19 * red_trend_norm[n]
        )
        if n in latest.reds:
            score *= 0.88
        red_scores[n] = max(0.05, score)

    blue_scores: dict[int, float] = {}
    for n in BLUE_BALLS:
        score = (
            0.36 * blue_recent_norm[n]
            + 0.25 * blue_freq_norm[n]
            + 0.22 * blue_omission_norm[n]
            + 0.17 * blue_trend_norm[n]
        )
        if n == latest.blue:
            score *= 0.86
        blue_scores[n] = max(0.05, score)

    pair_counter: Counter[tuple[int, int]] = Counter()
    for draw in draws:
        for pair in combinations(draw.reds, 2):
            pair_counter[pair] += 1

    return ModelStats(
        latest=latest,
        total_draws=len(draws),
        date_start=draws[0].date,
        date_end=draws[-1].date,
        red_scores=red_scores,
        blue_scores=blue_scores,
        red_full=red_full,
        red_recent=red_recent,
        blue_full=blue_full,
        blue_recent=blue_recent,
        red_omission=red_miss,
        blue_omission=blue_miss,
        pair_counter=pair_counter,
        signature=data_signature(draws),
    )


def weighted_sample_without_replacement(
    items: tuple[int, ...], weights: dict[int, float], count: int, rng: random.Random
) -> tuple[int, ...]:
    pool = list(items)
    chosen: list[int] = []

    for _ in range(count):
        total = sum(max(0.001, weights[n]) for n in pool)
        pick = rng.random() * total
        running = 0.0
        for index, item in enumerate(pool):
            running += max(0.001, weights[item])
            if running >= pick:
                chosen.append(item)
                pool.pop(index)
                break

    return tuple(chosen)


def weighted_choice(items: tuple[int, ...], weights: dict[int, float], rng: random.Random) -> int:
    return weighted_sample_without_replacement(items, weights, 1, rng)[0]


def count_consecutive_pairs(reds: tuple[int, ...]) -> int:
    return sum(1 for a, b in zip(reds, reds[1:]) if b - a == 1)


def has_run(reds: tuple[int, ...], length: int = 3) -> bool:
    run = 1
    for a, b in zip(reds, reds[1:]):
        if b - a == 1:
            run += 1
            if run >= length:
                return True
        else:
            run = 1
    return False


def zone_counts(reds: tuple[int, ...]) -> tuple[int, int, int]:
    return (
        sum(1 for n in reds if 1 <= n <= 11),
        sum(1 for n in reds if 12 <= n <= 22),
        sum(1 for n in reds if 23 <= n <= 33),
    )


def balance_score(reds: tuple[int, ...], latest_reds: tuple[int, ...]) -> float:
    odd_count = sum(1 for n in reds if n % 2)
    zones = zone_counts(reds)
    red_sum = sum(reds)
    span = reds[-1] - reds[0]
    repeats = len(set(reds) & set(latest_reds))
    consecutive_pairs = count_consecutive_pairs(reds)

    score = 0.0
    score += 1.0 if 2 <= odd_count <= 4 else 0.35
    score += 1.0 if all(count > 0 for count in zones) else 0.45
    score += 1.0 if max(zones) <= 3 else 0.35
    score += max(0.0, 1.0 - abs(red_sum - 102) / 48)
    score += 1.0 if 17 <= span <= 31 else 0.45
    score += 1.0 if consecutive_pairs <= 2 and not has_run(reds, 4) else 0.25
    score += 1.0 if repeats <= 2 else 0.25
    return max(0.0, min(1.0, score / 7.0))


def pair_strength(reds: tuple[int, ...], stats: ModelStats) -> float:
    if not stats.pair_counter:
        return 0.5
    max_seen = max(stats.pair_counter.values())
    values = [stats.pair_counter[tuple(sorted(pair))] / max_seen for pair in combinations(reds, 2)]
    return sum(values) / len(values)


def passes_basic_filters(reds: tuple[int, ...], latest_reds: tuple[int, ...]) -> bool:
    if len(set(reds)) != 6:
        return False
    if sum(reds) < 65 or sum(reds) > 145:
        return False
    if not (1 <= min(reds) and max(reds) <= 33):
        return False
    if count_consecutive_pairs(reds) > 3 or has_run(reds, 5):
        return False
    if max(zone_counts(reds)) > 4:
        return False
    if len(set(reds) & set(latest_reds)) > 3:
        return False
    return True


def explain_prediction(reds: tuple[int, ...], blue: int, stats: ModelStats) -> tuple[str, ...]:
    red_hot = {n for n, _ in stats.red_recent.most_common(10)}
    blue_hot = {n for n, _ in stats.blue_recent.most_common(5)}
    red_overdue = {n for n, _ in sorted(stats.red_omission.items(), key=lambda item: item[1], reverse=True)[:10]}
    blue_overdue = {n for n, _ in sorted(stats.blue_omission.items(), key=lambda item: item[1], reverse=True)[:5]}

    reasons: list[str] = []
    hot_hits = sorted(set(reds) & red_hot)
    overdue_hits = sorted(set(reds) & red_overdue)
    if hot_hits:
        reasons.append("近期热红: " + " ".join(f"{n:02d}" for n in hot_hits))
    if overdue_hits:
        reasons.append("遗漏补位: " + " ".join(f"{n:02d}" for n in overdue_hits))
    if blue in blue_hot:
        reasons.append(f"蓝球近期活跃: {blue:02d}")
    elif blue in blue_overdue:
        reasons.append(f"蓝球遗漏较高: {blue:02d}")

    odd_count = sum(1 for n in reds if n % 2)
    zones = zone_counts(reds)
    reasons.append(f"结构: 奇偶 {odd_count}:{6 - odd_count}, 三区 {zones[0]}-{zones[1]}-{zones[2]}")
    return tuple(reasons)


def make_predictions(
    stats: ModelStats,
    predict_date: dt.date,
    count: int,
    seed_salt: str = "",
) -> list[Prediction]:
    seed_basis = f"{predict_date.isoformat()}|{stats.signature}|{seed_salt}"
    seed = int(hashlib.sha256(seed_basis.encode("utf-8")).hexdigest()[:16], 16)
    rng = random.Random(seed)

    candidate_count = max(5000, count * 1400)
    candidates: dict[tuple[tuple[int, ...], int], float] = {}

    for _ in range(candidate_count):
        reds = tuple(sorted(weighted_sample_without_replacement(RED_BALLS, stats.red_scores, 6, rng)))
        if not passes_basic_filters(reds, stats.latest.reds):
            continue

        blue = weighted_choice(BLUE_BALLS, stats.blue_scores, rng)
        red_score = sum(stats.red_scores[n] for n in reds) / 6
        combo_score = (
            0.41 * red_score
            + 0.18 * pair_strength(reds, stats)
            + 0.26 * balance_score(reds, stats.latest.reds)
            + 0.15 * stats.blue_scores[blue]
            + rng.random() * 0.015
        )
        candidates[(reds, blue)] = max(candidates.get((reds, blue), 0.0), combo_score)

    ranked = sorted(candidates.items(), key=lambda item: item[1], reverse=True)
    selected: list[Prediction] = []

    for (reds, blue), score in ranked:
        if all(len(set(reds) & set(existing.reds)) <= 4 for existing in selected):
            selected.append(
                Prediction(
                    rank=len(selected) + 1,
                    reds=reds,  # type: ignore[arg-type]
                    blue=blue,
                    score=score,
                    reasons=explain_prediction(reds, blue, stats),
                )
            )
        if len(selected) >= count:
            break

    if len(selected) < count:
        for (reds, blue), score in ranked:
            if (reds, blue) in {(p.reds, p.blue) for p in selected}:
                continue
            selected.append(
                Prediction(
                    rank=len(selected) + 1,
                    reds=reds,  # type: ignore[arg-type]
                    blue=blue,
                    score=score,
                    reasons=explain_prediction(reds, blue, stats),
                )
            )
            if len(selected) >= count:
                break

    return selected


def fmt_reds(reds: Iterable[int]) -> str:
    return " ".join(f"{n:02d}" for n in reds)


def report_lines(stats: ModelStats, predictions: list[Prediction], predict_date: dt.date) -> list[str]:
    hot_red = " ".join(f"{n:02d}" for n, _ in stats.red_recent.most_common(8))
    cold_red = " ".join(
        f"{n:02d}" for n, _ in sorted(stats.red_omission.items(), key=lambda item: item[1], reverse=True)[:8]
    )
    hot_blue = " ".join(f"{n:02d}" for n, _ in stats.blue_recent.most_common(5))
    cold_blue = " ".join(
        f"{n:02d}" for n, _ in sorted(stats.blue_omission.items(), key=lambda item: item[1], reverse=True)[:5]
    )

    lines = [
        "双色球每日预测参考",
        f"预测日期: {predict_date.isoformat()}",
        f"历史数据: {stats.total_draws} 期 ({stats.date_start.isoformat()} 至 {stats.date_end.isoformat()})",
        f"最新开奖: {stats.latest.issue} / {stats.latest.date.isoformat()} / 红 {fmt_reds(stats.latest.reds)} + 蓝 {stats.latest.blue:02d}",
        "",
        "数据观察:",
        f"- 近期热红: {hot_red}",
        f"- 红球高遗漏: {cold_red}",
        f"- 近期热蓝: {hot_blue}",
        f"- 蓝球高遗漏: {cold_blue}",
        "",
        "预测组合:",
    ]

    for item in predictions:
        lines.append(
            f"{item.rank}. 红 {fmt_reds(item.reds)} + 蓝 {item.blue:02d} "
            f"(参考分 {item.score:.3f})"
        )
        for reason in item.reasons:
            lines.append(f"   - {reason}")

    lines.extend(
        [
            "",
            "说明: 彩票开奖具有随机性，本结果仅基于历史文本数据做统计参考和娱乐分析，不代表中奖承诺。",
        ]
    )
    return lines


def predictions_to_payload(
    stats: ModelStats, predictions: list[Prediction], predict_date: dt.date
) -> dict[str, object]:
    return {
        "date": predict_date.isoformat(),
        "data": {
            "total_draws": stats.total_draws,
            "date_start": stats.date_start.isoformat(),
            "date_end": stats.date_end.isoformat(),
            "latest_issue": stats.latest.issue,
            "latest_reds": list(stats.latest.reds),
            "latest_blue": stats.latest.blue,
            "signature": stats.signature,
        },
        "predictions": [
            {
                "rank": item.rank,
                "reds": list(item.reds),
                "blue": item.blue,
                "score": round(item.score, 6),
                "reasons": list(item.reasons),
            }
            for item in predictions
        ],
        "disclaimer": "Lottery draws are random. These results are statistical references only.",
    }


def parse_date(value: str | None) -> dt.date:
    if not value or value.lower() == "today":
        return dt.date.today()
    return dt.date.fromisoformat(value)


def save_report(
    out_dir: Path,
    predict_date: dt.date,
    lines: list[str],
    payload: dict[str, object],
) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    txt_path = out_dir / f"ssq_{predict_date.isoformat()}.txt"
    json_path = out_dir / f"ssq_{predict_date.isoformat()}.json"
    txt_path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return txt_path, json_path


def command_predict(args: argparse.Namespace) -> int:
    draws = load_draws(Path(args.data))
    stats = build_scores(draws)
    predict_date = parse_date(args.date)
    predictions = make_predictions(stats, predict_date, args.count, args.seed_salt)
    lines = report_lines(stats, predictions, predict_date)
    payload = predictions_to_payload(stats, predictions, predict_date)

    print("\n".join(lines))

    if not args.no_save:
        txt_path, json_path = save_report(Path(args.out_dir), predict_date, lines, payload)
        print()
        print(f"已保存: {txt_path}")
        print(f"已保存: {json_path}")
    return 0


def command_summary(args: argparse.Namespace) -> int:
    draws = load_draws(Path(args.data))
    stats = build_scores(draws)
    lines = [
        "双色球历史数据概览",
        f"期数: {stats.total_draws}",
        f"日期: {stats.date_start.isoformat()} 至 {stats.date_end.isoformat()}",
        f"最新: {stats.latest.issue} / 红 {fmt_reds(stats.latest.reds)} + 蓝 {stats.latest.blue:02d}",
        "",
        "红球全量频率 Top 10:",
        " ".join(f"{n:02d}({count})" for n, count in stats.red_full.most_common(10)),
        "",
        "红球近期频率 Top 10:",
        " ".join(f"{n:02d}({count})" for n, count in stats.red_recent.most_common(10)),
        "",
        "红球遗漏 Top 10:",
        " ".join(
            f"{n:02d}({miss})" for n, miss in sorted(stats.red_omission.items(), key=lambda item: item[1], reverse=True)[:10]
        ),
        "",
        "蓝球近期频率 Top 6:",
        " ".join(f"{n:02d}({count})" for n, count in stats.blue_recent.most_common(6)),
        "",
        "蓝球遗漏 Top 6:",
        " ".join(
            f"{n:02d}({miss})"
            for n, miss in sorted(stats.blue_omission.items(), key=lambda item: item[1], reverse=True)[:6]
        ),
    ]
    print("\n".join(lines))
    return 0


def command_backtest(args: argparse.Namespace) -> int:
    draws = load_draws(Path(args.data))
    limit = min(args.limit, max(0, len(draws) - 150))
    if limit <= 0:
        raise ValueError("not enough data for backtest")

    test_draws = draws[-limit:]
    history_start = len(draws) - limit
    red_match_counter: Counter[int] = Counter()
    blue_hits = 0
    best_hits = 0

    for offset, actual in enumerate(test_draws):
        history = draws[: history_start + offset]
        stats = build_scores(history)
        predictions = make_predictions(stats, actual.date, args.count, seed_salt="backtest")
        round_best_red = 0
        round_blue_hit = False
        for prediction in predictions:
            red_hits = len(set(prediction.reds) & set(actual.reds))
            round_best_red = max(round_best_red, red_hits)
            round_blue_hit = round_blue_hit or prediction.blue == actual.blue
        red_match_counter[round_best_red] += 1
        blue_hits += int(round_blue_hit)
        best_hits += int(round_best_red >= 3)

    lines = [
        "历史回测摘要",
        f"回测期数: {limit}",
        f"每期预测组数: {args.count}",
        f"至少一组红球命中 3+ 个: {best_hits}/{limit}",
        f"至少一组蓝球命中: {blue_hits}/{limit}",
        "最佳红球命中分布: "
        + " ".join(f"{hits}个={red_match_counter[hits]}" for hits in sorted(red_match_counter)),
        "",
        "说明: 回测用于观察模型行为，不代表未来表现。",
    ]
    print("\n".join(lines))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="基于历史文本数据的双色球每日预测参考系统",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    predict = subparsers.add_parser("predict", help="生成某一天的预测组合")
    predict.add_argument("--data", default="lot_zhcw_ssq.txt", help="历史开奖文本路径")
    predict.add_argument("--date", default="today", help="预测日期，格式 YYYY-MM-DD；默认 today")
    predict.add_argument("--count", type=int, default=5, help="输出组合数量")
    predict.add_argument("--out-dir", default="predictions", help="保存目录")
    predict.add_argument("--seed-salt", default="", help="额外随机盐；留空时同一天结果固定")
    predict.add_argument("--no-save", action="store_true", help="只打印，不保存文件")
    predict.set_defaults(func=command_predict)

    summary = subparsers.add_parser("summary", help="查看历史数据统计概览")
    summary.add_argument("--data", default="lot_zhcw_ssq.txt", help="历史开奖文本路径")
    summary.set_defaults(func=command_summary)

    backtest = subparsers.add_parser("backtest", help="用历史开奖做简单回测")
    backtest.add_argument("--data", default="lot_zhcw_ssq.txt", help="历史开奖文本路径")
    backtest.add_argument("--limit", type=int, default=120, help="回测最近多少期")
    backtest.add_argument("--count", type=int, default=5, help="每期预测组合数量")
    backtest.set_defaults(func=command_backtest)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if hasattr(args, "count") and args.count <= 0:
        parser.error("--count must be greater than 0")
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
