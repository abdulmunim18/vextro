# Module 6.9 daily demand preparation

No forecasting model was trained. The counts below come from `ml/artifacts/demand_forecasting/prepared/preparation.json`, written by `python -m demand_forecasting.prepare` against the same file measured in `INSPECTION.md`:

`D:\Work\kashif\.cache\kagglehub\datasets\rohiteng\amazon-sales-dataset\versions\1\Amazon.csv`

The publisher describes that file as synthetic. The daily series built here is a method-check panel for that file. It is not a VEXTRO organization, not a Daraz or PriceOye history, and not a Pakistan SME stock series. The file has no currency column, so demand is stored in units.

## What was saved

| File | Contents |
|---|---|
| `artifacts/demand_forecasting/prepared/daily_demand.csv` | 91,199 product-days |
| `artifacts/demand_forecasting/prepared/daily_demand_train.csv` | Training dates |
| `artifacts/demand_forecasting/prepared/daily_demand_validation.csv` | Validation dates |
| `artifacts/demand_forecasting/prepared/daily_demand_test.csv` | Test dates |
| `artifacts/demand_forecasting/prepared/product_catalog.csv` | One row per product |
| `artifacts/demand_forecasting/prepared/preparation.json` | Every count used in this note |
| `figures/demand_*.png` | Exploratory charts |

Columns in the daily file: `product_id`, `product_name`, `date`, `daily_demand`, `demand_source`, `split`.

`demand_source` is `observed` when at least one kept order exists, and `zero_on_operating_day` when the day is inside the product's own window, the file records orders that day, and this product has no kept quantity. The moving averages are drawn on the charts only. They are not columns, so a later training step cannot read a smoothed value that was calculated with neighboring days.

## 1. Cleaning

The raw file has 100,000 rows. Missing cells: 0 in every column. Exact duplicate rows: 0. Order ids that appear more than once: 0. Product ids with more than one name: 0. Dates that fail to parse: 0. Missing product ids: 0. Missing, negative, zero, and fractional quantities: 0.

Those checks still run. On a later file, a failed date, a blank product id, a non-numeric quantity, a negative quantity, a zero quantity, or a fractional quantity is removed and counted. An exact duplicate row is dropped, keeping the first copy. If one order id appears on more than one row, every copy of that id is removed rather than added together, because the file does not say which copy is the sale. A positive whole-number quantity is kept.

`ProductID` is the series key. `ProductName` is attached because each of the 50 ids has one name. `SellerID` is not the business key: the inspection counted 1,999 sellers. Category and brand are not attached to the product. Every product id in the kept lines still has 6 category labels.

### Order status

Kept demand is `Delivered`, `Shipped`, and `Pending`. A shipped or pending order is a unit the customer ordered. It is not removed.

| Status | Rows | Quantity | Decision |
|---|---:|---:|---|
| Delivered | 74,628 | 223,759 | Kept |
| Shipped | 15,192 | 45,660 | Kept |
| Pending | 4,103 | 12,338 | Kept |
| Cancelled | 3,028 | 9,242 | Excluded: the sale did not complete |
| Returned | 3,049 | 9,141 | Excluded: the units came back, and the file has no separate return date |

Any status outside those five names would be counted as unclassified and excluded. This file has none. Kept rows are 93,923. Excluded rows are 6,077. Kept quantity is 281,757. The excluded quantity is 18,383, which is the difference between the inspection total of 300,140 units and the demand total.

## 2. Daily aggregation

Kept quantity is summed by product id and order date. The lines are sorted by product, date, and order id before that sum. The panel is then sorted by product and date.

One measured example from the file: product `P00001`, Wireless Earbuds, on 2020-01-04 has two kept lines with quantities 1 and 2. The daily demand is 3. The same rule is what turns two orders of 5 and 3 on one day into 8.

## 3. Missing dates

A date is a recorded day when at least one structurally valid order exists anywhere in the file, including a cancelled or returned order. This file has 1,825 recorded days, 2020-01-01 through 2024-12-29, and 0 days inside that span with no recorded order. 30 and 31 December 2024 are outside the file.

Each product series runs from that product's own first valid order through its own last valid order, and only on recorded days. A product-day inside that window with no kept quantity is stored as 0 with source `zero_on_operating_day`. That zero means the business was recording orders and this product had no kept sale, not that the row was absent from the extract.

Three cases are not turned into zero:

- A date with no recorded order in the file is not created. The count of those product-days is 0 on this file, because every calendar day in the span has an order.
- Days before a product's first valid order are not created. That is 21 product-days. Fourteen products start on 2, 3, or 4 January 2020 rather than 1 January. The names are in `preparation.json`.
- Days after a product's last valid order are not created. That is 30 product-days. Twenty products end between 25 and 28 December 2024. Wireless Charger (`P00048`) ends on 2024-12-25, the earliest of those endings.

Observed product-days: 58,620. Zero product-days: 32,579. Panel rows: 91,199. The sum of `daily_demand` is 281,757, the same as the kept line quantity, because the zeros add nothing.

## 4. Exploratory charts

The charts are in `ml/figures/`. Units are quantities, not money.

| Chart | What it shows |
|---|---|
| `demand_daily_trend.png` | Market daily demand, plus trailing 7-day and 30-day means |
| `demand_weekly_pattern.png` | Mean market demand by weekday |
| `demand_monthly_pattern.png` | Sum of market demand by month |
| `demand_by_product.png` | Total demand for each of the 50 products |
| `demand_by_category.png` | Quantity by the category written on the order line |
| `demand_distribution.png` | Product-day demand with zeros, and product-days that have an order |
| `demand_seasonality.png` | Weekday mean, month mean, and year total together |

The market series stays near 154 units a day. The trailing means use the current day and earlier days only (`min_periods` equal to the window). They are not saved in the CSV.

Product totals in `product_catalog.csv` run from 5,228 to 5,945 units, with a median of 5,647.5. Observed days per product run from 1,130 to 1,217. Zero days run from 607 to 694.

Category totals, from kept order lines only: Electronics 47,650; Sports & Outdoors 47,501; Books 46,930; Toys & Games 46,658; Clothing 46,555; Home & Kitchen 46,463. All 50 products still have 6 category labels, so this chart is not a product-category ranking and it is not a category forecast.

The left distribution has a spike at 0 because 32,579 product-days are genuine zero-sales days under the rule above. The right distribution is the 58,620 days that have a kept order. Daily product demand piles up at the small integers and thins out past about 15 units.

## 5. Seasonality

There are five years of history, so a yearly check is possible. It does not show a cycle that a seasonal model would be asked to use.

Mean market demand by weekday is Monday 153.865385, Tuesday 155.907692, Wednesday 152.62069, Thursday 156.417625, Friday 154.111111, Saturday 154.547893, and Sunday 153.245211. Thursday is about 3.8 units above Wednesday.

Mean market demand by month is January 158.148387, February 150.577465, March 152.032258, April 154.793333, May 155.193548, June 157.986667, July 153.612903, August 157.019355, September 154.153333, October 151.16129, November 152.386667, and December 155.333333. February is the lowest mean as well as a short month. The monthly sum chart falls in February largely because February has fewer days. The month-mean panel is the comparison that does not give February that penalty, and it is still nearly flat.

Year totals are 2020: 56,565; 2021: 55,854; 2022: 56,450; 2023: 57,026; 2024: 55,862. The last year stops on 29 December, so it is two calendar days shorter than a full year.

Autocorrelation of the prepared market series is 0.003193 at lag 7, 0.016344 at lag 30, and 0.02268 at lag 365.

No holiday calendar was joined. The file's cities and states are each paired with all five countries, so there is no one holiday calendar to attach. As a date check only, the five 1 January dates average 182.0 units and the five 25 December dates average 149.4, against an all-day mean of 154.387397. Five days is not a holiday effect. 31 December 2024 is outside the file.

## 6. Chronological split

The 1,825 distinct panel dates are ordered. The first 70 percent are training, the next 15 percent are validation, and the last 15 percent are test. `floor(1825 * 0.70)` is 1,277 and `floor(1825 * 0.85)` is 1,551, so validation and test are 274 dates each. The cut is the date: every product on that date is in the same part. There is no random row split and no scaling fitted on the full series.

| Part | First date | Last date | Dates | Rows | Demand |
|---|---|---|---:|---:|---:|
| Train | 2020-01-01 | 2023-06-30 | 1,277 | 63,829 | 197,210 |
| Validation | 2023-07-01 | 2024-03-30 | 274 | 13,700 | 42,459 |
| Test | 2024-03-31 | 2024-12-29 | 274 | 13,670 | 42,088 |

The last training date is before the first validation date, and the last validation date is before the first test date.

## 7. How to run it

From `ml`:

```text
python -m demand_forecasting.prepare
```

The notebook `ml/notebooks/14_demand_preparation.ipynb` calls the same function. It was executed locally. The first code cell also contains the Colab download used by the inspection notebook, and it uses the local file when it is not running on Colab.

The rules are checked in `ml/tests/test_demand_preparation.py`. The toy frames cover a same-day sum, a zero only when another product makes that date a recorded day, a fully unrecorded gap that is not filled, days before the first sale, cancelled and returned quantity, invalid quantities, and a repeated order id. The real-file test checks the excluded-status count, the demand identity, the empty unrecorded-day count, and the date order of the split.

The forecast that uses this panel is described in `demand_forecasting/FORECAST.md`.
