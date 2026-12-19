from __future__ import annotations
from collections import defaultdict
from datetime import date, timedelta
from math import ceil

try:
    from sklearn.ensemble import RandomForestRegressor
    SKLEARN_AVAILABLE = True
except ImportError:
    SKLEARN_AVAILABLE = False


def _features(day: date, history: list[tuple[date, float]]) -> list[float]:
    values = {d: quantity for d, quantity in history}
    recent = [values.get(day - timedelta(days=i), 0.0) for i in range(1, 31)]
    return [day.weekday(), day.month, sum(recent[:7]) / 7, sum(recent[:14]) / 14, sum(recent) / 30,
            recent[0], recent[6], recent[13], recent[29]]


def _baseline(history: list[tuple[date, float]], horizon: int) -> list[float]:
    if not history:
        return [0.0] * horizon
    values = defaultdict(list)
    for day, quantity in history:
        values[day.weekday()].append(quantity)
    overall = sum(q for _, q in history[-28:]) / max(1, len(history[-28:]))
    last = history[-1][0]
    result = []
    for offset in range(1, horizon + 1):
        target = last + timedelta(days=offset)
        weekday_values = values.get(target.weekday(), [])[-8:]
        result.append(sum(weekday_values) / len(weekday_values) if weekday_values else overall)
    return result


def _ml_forecast(history: list[tuple[date, float]], horizon: int) -> tuple[list[float], str]:
    if not SKLEARN_AVAILABLE or len(history) < 35:
        return _baseline(history, horizon), "seasonal baseline"
    first, last = history[0][0], history[-1][0]
    values = {d: quantity for d, quantity in history}
    dates = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    x = [_features(day, history) for day in dates if day > first + timedelta(days=30)]
    y = [values.get(day, 0.0) for day in dates if day > first + timedelta(days=30)]
    if len(y) < 10:
        return _baseline(history, horizon), "seasonal baseline"
    model = RandomForestRegressor(n_estimators=120, random_state=42, min_samples_leaf=2, n_jobs=-1)
    model.fit(x, y)
    predictions = []
    expanded = list(history)
    for offset in range(1, horizon + 1):
        target = last + timedelta(days=offset)
        prediction = max(0.0, float(model.predict([_features(target, expanded)])[0]))
        predictions.append(prediction)
        expanded.append((target, prediction))
    return predictions, "random forest"


def forecast_product(history: list[tuple[date, float]], horizon: int = 14) -> dict:
    history = sorted(history)
    predictions, model = _ml_forecast(history, horizon)
    daily = sum(predictions) / max(1, horizon)
    return {"predictions": [round(x, 2) for x in predictions], "total_demand": round(sum(predictions), 2),
            "daily_demand": round(daily, 2), "model": model, "last_date": history[-1][0].isoformat() if history else None}


def evaluate(history: list[tuple[date, float]]) -> dict:
    history = sorted(history)
    if len(history) < 21:
        return {"mae": None, "mape": None, "samples": 0}
    split = max(14, len(history) - 14)
    train, test = history[:split], history[split:]
    predictions, _ = _ml_forecast(train, len(test))
    errors = [abs(actual - predicted) for (_, actual), predicted in zip(test, predictions)]
    percentages = [error / actual * 100 for error, (_, actual) in zip(errors, test) if actual]
    return {"mae": round(sum(errors) / len(errors), 2), "mape": round(sum(percentages) / len(percentages), 2) if percentages else None, "samples": len(test)}


def recommendation(forecast: dict, stock: float, lead_time: int = 7, multiple: int = 1) -> dict:
    daily = max(forecast["daily_demand"], 0.01)
    safety_stock = daily * 1.65 * (lead_time ** 0.5)
    reorder_point = daily * lead_time + safety_stock
    suggested = max(0, ceil((forecast["total_demand"] + safety_stock - stock) / max(1, multiple)) * max(1, multiple))
    coverage = stock / daily
    risk = "high" if coverage < lead_time else ("medium" if coverage < lead_time + 7 else "low")
    return {"stock_on_hand": stock, "lead_time_days": lead_time, "safety_stock": round(safety_stock, 1),
            "reorder_point": round(reorder_point, 1), "suggested_order": suggested,
            "days_of_cover": round(coverage, 1), "risk": risk}
