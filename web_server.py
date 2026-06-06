#!/usr/bin/env python3
"""Local web UI for the SSQ prediction system."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import mimetypes
from collections import Counter
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from lottery_predictor import (
    BLUE_BALLS,
    RED_BALLS,
    build_scores,
    load_draws,
    make_predictions,
    predictions_to_payload,
    report_lines,
    save_report,
)


ROOT = Path(__file__).resolve().parent
WEB_DIR = ROOT / "web"
DATA_FILE = ROOT / "lot_zhcw_ssq.txt"
OUT_DIR = ROOT / "predictions"


def fmt_ball(value: int) -> str:
    return f"{value:02d}"


def top_counter(counter: Counter[int], limit: int) -> list[dict[str, int | str]]:
    return [{"number": number, "label": fmt_ball(number), "value": value} for number, value in counter.most_common(limit)]


def top_mapping(mapping: dict[int, int], limit: int) -> list[dict[str, int | str]]:
    rows = sorted(mapping.items(), key=lambda item: item[1], reverse=True)[:limit]
    return [{"number": number, "label": fmt_ball(number), "value": value} for number, value in rows]


def ranked_scores(scores: dict[int, float], limit: int) -> list[dict[str, int | str | float]]:
    rows = sorted(scores.items(), key=lambda item: item[1], reverse=True)[:limit]
    return [{"number": number, "label": fmt_ball(number), "value": round(value, 4)} for number, value in rows]


def load_model():
    draws = load_draws(DATA_FILE)
    stats = build_scores(draws)
    return draws, stats


def summary_payload() -> dict[str, object]:
    draws, stats = load_model()
    recent = list(reversed(draws[-15:]))
    return {
        "total_draws": stats.total_draws,
        "date_start": stats.date_start.isoformat(),
        "date_end": stats.date_end.isoformat(),
        "signature": stats.signature,
        "latest": {
            "issue": stats.latest.issue,
            "date": stats.latest.date.isoformat(),
            "reds": list(stats.latest.reds),
            "blue": stats.latest.blue,
        },
        "observations": {
            "red_hot": top_counter(stats.red_recent, 10),
            "red_full": top_counter(stats.red_full, 10),
            "red_omission": top_mapping(stats.red_omission, 10),
            "red_scores": ranked_scores(stats.red_scores, 12),
            "blue_hot": top_counter(stats.blue_recent, 8),
            "blue_omission": top_mapping(stats.blue_omission, 8),
            "blue_scores": ranked_scores(stats.blue_scores, 8),
        },
        "recent_draws": [
            {
                "issue": draw.issue,
                "date": draw.date.isoformat(),
                "reds": list(draw.reds),
                "blue": draw.blue,
            }
            for draw in recent
        ],
        "ranges": {
            "red": list(RED_BALLS),
            "blue": list(BLUE_BALLS),
        },
    }


def predict_payload(query: dict[str, list[str]]) -> dict[str, object]:
    date_text = first(query, "date", dt.date.today().isoformat())
    count = clamp_int(first(query, "count", "5"), 1, 12, 5)
    save = first(query, "save", "true").lower() not in {"0", "false", "no"}

    predict_date = dt.date.fromisoformat(date_text)
    _, stats = load_model()
    predictions = make_predictions(stats, predict_date, count)
    payload = predictions_to_payload(stats, predictions, predict_date)
    payload["observations"] = summary_payload()["observations"]

    if save:
        lines = report_lines(stats, predictions, predict_date)
        txt_path, json_path = save_report(OUT_DIR, predict_date, lines, payload)
        payload["saved"] = {
            "text": str(txt_path),
            "json": str(json_path),
        }

    return payload


def backtest_payload(query: dict[str, list[str]]) -> dict[str, object]:
    limit = clamp_int(first(query, "limit", "30"), 5, 180, 30)
    count = clamp_int(first(query, "count", "5"), 1, 10, 5)
    draws = load_draws(DATA_FILE)
    limit = min(limit, max(0, len(draws) - 150))
    if limit <= 0:
        raise ValueError("not enough data for backtest")

    test_draws = draws[-limit:]
    history_start = len(draws) - limit
    red_match_counter: Counter[int] = Counter()
    blue_hits = 0
    combo_3plus = 0
    rows: list[dict[str, object]] = []

    for offset, actual in enumerate(test_draws):
        history = draws[: history_start + offset]
        stats = build_scores(history)
        predictions = make_predictions(stats, actual.date, count, seed_salt="web-backtest")
        best_red = 0
        blue_hit = False

        for prediction in predictions:
            red_hits = len(set(prediction.reds) & set(actual.reds))
            best_red = max(best_red, red_hits)
            blue_hit = blue_hit or prediction.blue == actual.blue

        red_match_counter[best_red] += 1
        blue_hits += int(blue_hit)
        combo_3plus += int(best_red >= 3)
        rows.append(
            {
                "issue": actual.issue,
                "date": actual.date.isoformat(),
                "actual_reds": list(actual.reds),
                "actual_blue": actual.blue,
                "best_red_hits": best_red,
                "blue_hit": blue_hit,
            }
        )

    distribution = [{"hits": hits, "count": red_match_counter[hits]} for hits in sorted(red_match_counter)]
    return {
        "limit": limit,
        "count": count,
        "red_3plus": combo_3plus,
        "blue_hits": blue_hits,
        "distribution": distribution,
        "rows": list(reversed(rows[-12:])),
        "disclaimer": "Backtests describe historical behavior only.",
    }


def first(query: dict[str, list[str]], key: str, default: str) -> str:
    values = query.get(key)
    if not values:
        return default
    return values[0] or default


def clamp_int(value: str, low: int, high: int, default: int) -> int:
    try:
        parsed = int(value)
    except ValueError:
        return default
    return max(low, min(high, parsed))


class AppHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)

        try:
            if parsed.path == "/api/summary":
                self.send_json(summary_payload())
            elif parsed.path == "/api/predict":
                self.send_json(predict_payload(query))
            elif parsed.path == "/api/backtest":
                self.send_json(backtest_payload(query))
            else:
                self.send_static(parsed.path)
        except Exception as exc:  # noqa: BLE001 - surface local app errors as JSON.
            self.send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

    def send_json(self, payload: dict[str, object], status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_static(self, request_path: str) -> None:
        path = request_path.lstrip("/") or "index.html"
        target = (WEB_DIR / path).resolve()
        if WEB_DIR not in target.parents and target != WEB_DIR:
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        if target.is_dir():
            target = target / "index.html"
        if not target.exists():
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        body = target.read_bytes()
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if content_type.startswith("text/") or target.suffix == ".js":
            content_type += "; charset=utf-8"

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the local SSQ prediction web UI.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    server = ThreadingHTTPServer((args.host, args.port), AppHandler)
    print(f"SSQ web UI running at http://{args.host}:{args.port}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
