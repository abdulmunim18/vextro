# Module 6.9 inventory recommendations

The calculator is `ml/demand_forecasting/inventory.py`. The numbers below come from `ml/artifacts/demand_forecasting/inventory/recommendations.json`. PostgreSQL was not queried. No stock quantity or supplier lead time in this note is a database record.

## Fields that are available

The sales file has `ProductID`, `OrderDate`, and `Quantity`. The prepared daily panel has one row per product and day, including zero-sales days. The saved forward forecast supplies the next 30 days for each product.

The same sales file has no current-stock, lead-time, service-level, or supplier column.

The SQLAlchemy models, which were read and not queried, say:

| Model field | Status |
|---|---|
| `business_products.stock_level` | Column exists. No rows were read. |
| `business_products.reorder_level` | Column exists as a stored threshold. This calculator does not overwrite it. |
| `sales_records.sale_date` and `quantity` | Columns exist. No rows were read. |
| Lead time, service level, supplier | No column exists on either model. |

## The formulas

For a cycle service level, the Z-score is the standard-normal quantile. At 95% it is 1.644854. That is the probability of no stockout during the protection period. It is not a fill rate.

Demand variability is the sample standard deviation of daily demand, including zero-sales days.

Safety stock for the reorder point is:

`Z * standard deviation of daily demand * sqrt(lead time)`

The reorder point is expected demand during the lead time plus that safety stock. The traditional version multiplies average daily demand by the lead time. The forecast version adds the saved daily forecasts over the lead time. Both use the same safety stock.

The planning period is the review interval. For the order-up-to target, the protection period is the lead time plus the planning period, because an order placed now arrives after the lead time and the next review is one planning period later. Target safety stock uses the square root of that longer period. Target stock is expected demand over the protection period plus that target safety stock.

Suggested order quantity is `max(0, target stock - current stock - on order)`. It is the gap to the target. It is not the reorder point, and it is not an economic order quantity: no order cost or holding cost is available.

The alert compares current stock with the reorder point: below, at, or above. A stock level can be above the reorder point and still produce an order when it is below the higher order-up-to target.

The assumptions are configurable through `calculate_inventory` and through:

```text
python -m demand_forecasting.inventory --stock 8 --lead-time 7 --service-level 0.95 --planning-days 7 --on-order 0
```

The values in that command are example assumptions. They are not read from the file.

## Worked numerical example

Average demand is 10 units per day. Lead time is 5 days. Expected demand during the lead time is 50. The daily standard deviation is set to 4.078298 so that `1.644854 * 4.078298 * sqrt(5)` equals 15. The reorder point is `50 + 15 = 65`. Example stock is 40, so the alert is below the reorder point and the order quantity is `65 - 40 = 25`.

## Wireless Earbuds, with the stock and lead time stated as examples

`P00001` has 1,825 daily observations from 2020-01-01 through 2024-12-29. Measured average daily demand is 3.103562. The sample standard deviation is 3.409178. The saved SARIMA forward forecast for the first 7 days sums to 21.700595. The average over those same 7 days is 21.724932.

The 30-day test MAE is 2.726003 for the historical mean and 2.728412 for the SARIMA. The alert therefore uses the average. The forecast reorder point is kept beside it. At a 7-day lead time the two reorder points differ by 0.024336 units.

Example inputs, not records: current stock 8, on order 0, lead time 7 days, planning period 7 days, service level 95%.

| Quantity | Units |
|---|---:|
| Expected demand during the 7-day lead time | 21.724932 |
| Safety stock, `1.644854 * 3.409178 * sqrt(7)` | 14.836311 |
| Reorder point | 36.561242 |
| Forecast-based reorder point | 36.536906 |
| Expected demand during the 7-day planning period | 21.724932 |
| Expected demand over the 14-day protection period | 43.449863 |
| Target safety stock | 20.981712 |
| Target stock | 64.431575 |
| Example stock | 8 |
| Suggested order quantity | 56.431575 |

Stock of 8 is below the reorder point of 36.561242. The order quantity, 56.431575, is the gap from 8 up to the target of 64.431575. Those are different numbers.

## Scenarios

| Scenario | Stock | Lead time | Reorder point | Order quantity | Alert |
|---|---:|---:|---:|---:|---|
| Earbuds example | 8 | 7 | 36.561242 | 56.431575 | Below |
| Low current stock | 0 | 7 | 36.561242 | 64.431575 | Below |
| Stock above the target | 80 | 7 | 36.561242 | 0 | Above |
| Long lead time | 8 | 30 | 123.820930 | 140.941470 | Below |
| High constructed demand, 20 per day | 8 | 7 | 157.407495 | 296.617915 | Below |
| Low constructed demand, 1 per day | 8 | 7 | 9.175937 | 9.077239 | Below |
| Zero demand | 4 | 5 | 0 | 0 | Above |
| Sudden forecast increase to 10 per day | 8 | 5 | 50.735601 | 42.735601 | Below |
| Missing stock | — | 7 | — | — | Unknown |
| Missing lead time | 8 | — | — | — | Unknown |

The high, low, zero, and sudden-increase rows are constructed series. Their stock and lead time are example inputs. The missing-input rows leave the recommendation empty instead of filling a stock or a lead time.

The charts are `ml/figures/inventory_reorder_comparison.png`, `ml/figures/inventory_safety_stock.png`, and `ml/figures/inventory_stock_position.png`. The scenario table is `ml/artifacts/demand_forecasting/inventory/scenarios.csv`.

## Limitations

Lead time does not vary, because there is no delivery history. The service level is a cycle-service probability, not the fraction of units filled. Zero-sales days are included in the average and the standard deviation. The synthetic sales file is not a VEXTRO stock position, and the example stock of 8 is not `business_products.stock_level`.

The same formulas are exposed by `demand_forecasting/service.py`. The API contract, the measured sample, and the route protection are in `demand_forecasting/MODULE_6_9_COMPLETION.md`.
