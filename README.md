# StockPilot

StockPilot is a small-business demand forecasting and inventory assistant. Upload historical sales and current inventory, get per-product forecasts, stockout risk, and reorder recommendations.

## Features

- CSV upload for sales history and inventory
- Time-aware baseline forecasting using recent demand and weekday patterns
- Optional scikit-learn Random Forest model when installed
- Reorder-point and safety-stock recommendations based on lead time and service level
- Dashboard with KPIs, product risk table, and forecast chart
- Forecast evaluation against a holdout period using MAE and MAPE
- No external services required
- Persistent SQLite product, inventory, sales, forecast, and recommendation data
- Validated import history with row-level error reports
- Product and supplier CRUD APIs
- Saved forecast runs and reviewable recommendations
- Purchase-order draft API

## CSV formats

Sales CSV requires `date`, `product_id`, and `quantity_sold`. Optional columns: `product_name`, `category`, `price`, `promotion`.

Inventory CSV requires `product_id` and `stock_on_hand`. Optional columns: `product_name`, `lead_time_days`, `reorder_multiple`.

## Run

Python 3.10+ is recommended. The app uses only the standard library by default.

```bash
python3 -m stockpilot
```

Open http://127.0.0.1:8000 and upload the sample files from `sample_data/`.

Optional ML dependencies:

```bash
pip install -r requirements.txt
```

With scikit-learn installed, StockPilot compares the seasonal baseline to a Random Forest and keeps the model with the lower holdout MAE.
