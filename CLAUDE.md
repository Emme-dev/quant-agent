# quant-agent: project context for Claude Code

ML-driven crypto trading project. Phase 1 (7 days) is built and verified. Phase 2 (14 days, Day 8-21) is planned and not started. Paper trading only.

## Setup facts

- OS / shell: Windows, PowerShell. Do not use `&&` to chain commands or `source`. Activate the venv with `.venv\Scripts\Activate.ps1`.
- Python 3.14 in `.venv`. Install with `pip install -e ".[dev]"`. Run tests with `pytest` (expect 58 passing at the end of Phase 1).
- Exchange: Kraken, quote currency USD. Binance and Bybit are geo-blocked from the user's location, so do not switch back to them.
- Timeframe: keep `timeframe: 1d` in `config/settings.yaml`. Intraday (1h, 15m) lacks history on Kraken's public API and the model cannot be scored on it yet.
- Config lives in `config/settings.yaml` and `config/risk.yaml`.
- The data folder is gitignored. Never commit `.env`, `data/quant.db`, models, or reports.

## How the system works (Phase 1)

Pipeline, in order: `scripts/backfill.py` -> `build_dataset.py` -> `train_model.py` -> `run_backtest.py` -> `run_daily_agent.py` (one paper-trading day) -> `run_scheduler.py` (runs the daily job automatically).

Strategy: `DailyRankStrategy`. LightGBM predicts next-bar return per symbol from 12 price-derived features. The strategy goes long the top 3 scores, equal weight. Risk caps each position at 10% and gross exposure at 60%. It is long-only and rebalances every bar.

The "agent" is orchestration plus a templated report (`agent/orchestrator.py`, `agent/report.py`). It is not an LLM and has no trading authority.

## Honest state of results

Directional accuracy is close to a coin flip (about 0.45-0.53). The Day 4 backtest lost money against buy-and-hold, mostly because near-daily full rotation pays fees every day. The pipeline is sound; the model has no proven edge yet. Do not describe it as profitable.

## Rules to keep following

1. **Paper only.** `agent/orchestrator.py` always constructs `PaperBroker`. `execution/live.py` exists but is deliberately not wired in. Going live means editing that line by hand, never a config flag. Do not wire it in unless the user explicitly asks.
2. **The status API stays read-only.** No endpoint may place an order, change a risk limit, or reset the kill switch. The kill switch is reset only by `scripts/reset_killswitch.py`.
3. **Every new feature gets a leakage test.** The pattern is in `tests/test_features.py`: truncating future rows must not change row t's features. Targets use `shift(-horizon)` on purpose and must never be added to `FEATURE_COLUMNS`.
4. **Walk-forward validation only.** Never use a random train/test split. The backtest runs on out-of-sample predictions from `collect_oos_predictions`, never on the in-sample `final_model`.
5. **No duplicated pipeline logic.** The daily job lives in `agent/orchestrator.py` and `jobs/daily_run.py`. Scripts call into them. Past bugs came from stale copies and from renaming a column in one place only. After any rename, grep the whole repo (`src`, `scripts`, `tests`).
6. **Timeframe-agnostic code.** Use `core/timeframes.py` (`days_to_bars`, `periods_per_year`) rather than hardcoding 365 or bar counts. `CRON_BY_TIMEFRAME` must have an entry for every timeframe (a test enforces this).
7. **Secrets** go only through `core/vault.py`. Keys must be trade-only with withdrawals disabled.
8. Pure-logic tests must not need network, the database, or LightGBM. Keep new logic in dependency-light modules so it stays testable.

## Phase 2 plan (Day 8-21)

| Day | Track | Goal | Done when |
|---|---|---|---|
| 8 | Security | Config validation: pydantic schema for `settings.yaml` and `risk.yaml`, checked at startup | Typos, missing keys and out-of-range values (e.g. `max_position_pct: 10`, `timeframe: 3h`) fail loudly before any script runs; tests feed bad configs |
| 9 | Security | Alerting: Telegram or Discord webhook on kill-switch trip, scheduled-run failure, and a daily heartbeat | A forced exception sends a real notification, not just a log line |
| 10 | Smarter | Purged/embargoed walk-forward splits in `ml/train.py` | No train row falls inside the embargo window of any test row; existing split tests still pass |
| 11 | Smarter | Feature importance (SHAP or LightGBM built-in) on the current model | Saved report shows which of the 12 features drive predictions |
| 12 | Smarter | New features: market-regime signal (e.g. BTC trend/dominance) and cross-asset correlation | Leakage tests pass; fold metrics logged against the Day-7 baseline |
| 13 | Smarter | Model promotion gate: a retrained model must beat the current one (or a floor) before becoming `latest` | A deliberately worse retrain is rejected and the old model stays active |
| 14 | Smarter | Inverse-volatility (risk-parity) sizing in `strategy/` | Backtest shows position sizes scaling with volatility, not flat 1/K |
| 15 | Smarter | Deflated Sharpe ratio applied to `tune_backtest.py` variants | Report states whether the best variant still looks real after correcting for the number of variants tried |
| 16 | Security | Pinned/hashed dependencies, `pip-audit`, backups for `quant.db`, model registry and `paper_state.json` | A corrupted DB can be restored with at most a day of data lost |
| 17 | Security | Bearer-token auth on the status API; document least-privilege process setup | Requests without a valid token are rejected |
| 18 | Security | Secrets hardening: OS keychain or locked-down file permissions; startup check that the key is trade-only | A withdrawal-enabled key refuses to start with a clear error |
| 19 | Smarter | Optuna hyperparameter search replacing fixed LightGBM params | Beats the fixed-param baseline on walk-forward, or honestly reports that it does not |
| 20 | Smarter | Shadow mode: a candidate model's predictions logged and compared with the live model's, without affecting orders | Report comparing shadow vs live predictions, ready to inform a promotion decision |
| 21 | Both | Integration: retrain with everything, full backtest of Day-7 baseline vs Phase 2, README update | One command reproduces the comparison; README reflects the real state |

Sequencing reasons: Days 8-9 are cheap and prevent the kind of config drift that already cost debugging time. Days 10-11 come before new features so validation is trusted and the current features are understood. Day 13 comes right after Day 12 so no bad retrain can silently go live. Deeper security (16-18) matters most once real money is involved.

## Possible Phase 3 (not planned)

Shorting. It would touch `strategy/`, `risk/`, `execution/` and the backtest engine (borrow costs, margin, liquidation risk). Only worth doing once the model shows a real edge long-only.

## Working style

- Work one Phase 2 day at a time. Finish and verify a day before starting the next.
- Run `pytest` after changes and report real results, including failures.
- When a result is weak, say so plainly. The backtest exists to catch a model that is not ready.
- Keep the README in sync with what actually exists, not what is planned.
