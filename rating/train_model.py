"""
Train a valuation model from real market values (Transfermarkt CSV).

Model: log-linear regression
    log(value_eur) = β0 + β1·rating + β2·age + β3·age² + Σ β_pos·[position]

Features: overall rating (0-100), age, age², position dummies.
Label: log(real market value from Transfermarkt/CIES CSV).

Uses numpy least squares (no sklearn dependency). Coefficients are saved to
config/valuation_model.json and can be used to predict values for any player.

Run:  python -m rating.train_model
"""

import json
import os
from datetime import date

import numpy as np
from sqlalchemy import select

from db import models
from db.connection import get_session
from rating.market_value import age_from_dob

CONFIG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config")
MODEL_PATH = os.path.join(CONFIG_DIR, "valuation_model.json")

POSITIONS = ["GK", "DEF", "MID", "FWD"]


def _build_training_set():
    """Return (X, y, names) where X = [rating, age, age², pos dummies], y = log(value)."""
    with get_session() as session:
        # ratings
        rating_rows = session.execute(
            select(models.PlayerDimensionScore.player_id,
                   models.PlayerDimensionScore.overall_score,
                   models.PlayerDimensionScore.position)
        ).all()
        rating_by_id = {r[0]: (float(r[1]) if r[1] else None, r[2]) for r in rating_rows}

        # real valuations — priority: DEEPSEEK (LLM, most accurate) > CIES/KPMG > TM (approximate)
        val_rows = session.execute(
            select(models.PlayerMarketValue.player_id, models.PlayerMarketValue.value_eur,
                   models.PlayerMarketValue.provider)
            .where(models.PlayerMarketValue.provider.in_(["DEEPSEEK", "TM", "CIES", "KPMG"]))
        ).all()
        provider_rank = {"DEEPSEEK": 3, "CIES": 2, "KPMG": 2, "TM": 1}
        best = {}  # pid -> (value, rank)
        for pid, value, prov in val_rows:
            if not value or value <= 0:
                continue
            rank = provider_rank.get(prov, 0)
            if pid not in best or rank > best[pid][1]:
                best[pid] = (float(value), rank)
        val_by_id = {pid: v for pid, (v, _) in best.items()}

        # players (age)
        player_rows = session.execute(
            select(models.Player.id, models.Player.full_name, models.Player.date_of_birth,
                   models.Player.position)
        ).all()
        player_info = {p.id: (p.full_name, p.date_of_birth, p.position) for p in player_rows}

    X, y, names = [], [], []
    for pid, value in val_by_id.items():
        if pid not in rating_by_id:
            continue
        rating, _ = rating_by_id[pid]
        if rating is None:
            continue
        info = player_info.get(pid)
        if not info:
            continue
        full_name, dob, broad_pos = info
        age = age_from_dob(dob)
        if age is None:
            continue

        # features: rating, age, age², position dummies
        pos = broad_pos or "MID"
        pos_dummies = [1.0 if pos == p else 0.0 for p in POSITIONS]
        row = [rating, age, age * age] + pos_dummies
        X.append(row)
        y.append(np.log(value))
        names.append(full_name)

    return np.array(X), np.array(y), names


def train():
    X, y, names = _build_training_set()
    if len(y) < 10:
        print(f"训练样本不足（{len(y)} 条），需要更多真实估值 CSV 数据。")
        return None

    # add intercept
    X_design = np.column_stack([np.ones(len(y)), X])
    coef, residuals, rank, _ = np.linalg.lstsq(X_design, y, rcond=None)

    # predictions + metrics
    y_pred = X_design @ coef
    ss_res = float(np.sum((y - y_pred) ** 2))
    ss_tot = float(np.sum((y - np.mean(y)) ** 2))
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else 0.0
    rmse = float(np.sqrt(np.mean((y - y_pred) ** 2)))

    feature_names = ["intercept", "rating", "age", "age_sq"] + [f"pos_{p}" for p in POSITIONS]
    model = {
        "trained_at": str(date.today()),
        "n_samples": int(len(y)),
        "r2": round(r2, 4),
        "rmse_log": round(rmse, 4),
        "features": feature_names,
        "coefficients": [round(float(c), 6) for c in coef],
    }
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(MODEL_PATH, "w", encoding="utf-8") as f:
        json.dump(model, f, indent=2, ensure_ascii=False)

    print(f"训练完成：{model['n_samples']} 条样本")
    print(f"R² = {model['r2']} (log 空间)")
    print(f"RMSE = {model['rmse_log']} (log 空间，≈ {round(model['rmse_log']*100, 0)}% 相对误差)")
    print(f"系数：")
    for fn, c in zip(feature_names, coef):
        print(f"  {fn:12s} = {float(c):+.4f}")
    print(f"模型已保存：{MODEL_PATH}")
    return model


def predict_value(rating, age, position="MID") -> float:
    """Predict a market value (EUR) using the trained model."""
    if not os.path.exists(MODEL_PATH):
        return None
    with open(MODEL_PATH, "r", encoding="utf-8") as f:
        model = json.load(f)
    coef = model["coefficients"]
    pos_dummies = [1.0 if position == p else 0.0 for p in POSITIONS]
    row = [1.0, rating, age, age * age] + pos_dummies
    log_value = sum(c * f for c, f in zip(coef, row))
    return float(np.exp(log_value))


if __name__ == "__main__":
    train()
