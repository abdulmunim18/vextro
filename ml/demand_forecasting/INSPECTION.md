# Module 6.9 dataset inspection

No forecasting model was trained. The measurements below come from the file downloaded in this workspace:

`D:\Work\kashif\.cache\kagglehub\datasets\rohiteng\amazon-sales-dataset\versions\1\Amazon.csv`

The file is 17,377,579 bytes. The publisher's page is [rohiteng/amazon-sales-dataset](https://www.kaggle.com/datasets/rohiteng/amazon-sales-dataset). That page describes the file as 100,000 synthetic Amazon-style transactions and lists the license as CC BY 4.0. The counts in this note were calculated from the CSV, not copied from the page.

## 1. Dataset inspection

The file has 100,000 rows and 20 columns. Every column the earlier exploration expected is present: `OrderDate`, `ProductID`, `ProductName`, `Category`, `Quantity`, `UnitPrice`, `CustomerID`, and `TotalAmount`. The file also has `OrderID`, `CustomerName`, `Brand`, `Discount`, `Tax`, `ShippingCost`, `PaymentMethod`, `OrderStatus`, `City`, `State`, `Country`, and `SellerID`.

| Check | Result |
|---|---|
| Records | 100,000 |
| Unique products | 50 product ids, 50 product names, one name per id |
| Categories | 6 names |
| Brands | 10 names |
| Date range | 2020-01-01 through 2024-12-29 |
| Distinct dates | 1,825 |
| Calendar days in that span | 1,825 |
| Missing calendar days inside the span | 0 |
| Missing values | 0 in every column |
| Duplicate rows | 0 |
| Duplicate `OrderID` | 0 |
| Invalid dates | 0 |
| Invalid quantities | 0 |
| Negative quantities | 0 |
| Zero quantities | 0 |
| Fractional quantities | 0 |
| Customers | 43,233 |
| Sellers | 1,999 |

`OrderDate` is stored as text. All 100,000 values parse as dates. The last date is 29 December 2024, so 30 and 31 December 2024 are outside the file rather than gaps inside it. Orders by year are 20,066, 19,890, 20,078, 20,096, and 19,870.

### Quantity distribution

`Quantity` is an integer from 1 to 5. The mean is 3.0014 and the standard deviation is 1.413548.

| Quantity | Rows |
|---:|---:|
| 1 | 19,943 |
| 2 | 20,014 |
| 3 | 19,995 |
| 4 | 20,056 |
| 5 | 19,992 |

The five counts differ by at most 113 rows. The total quantity is 300,140 units.

### Sales distribution

`TotalAmount` is the invoice amount. On all 100,000 rows it matches `Quantity * UnitPrice * (1 - Discount) + Tax + ShippingCost` within 0.02. `Quantity * UnitPrice` alone matches 49 rows. There is no currency column, so these amounts are not labeled as PKR or USD.

| | TotalAmount |
|---|---:|
| Minimum | 4.27 |
| 25th percentile | 340.89 |
| Median | 714.315 |
| Mean | 918.256479 |
| 75th percentile | 1,349.765 |
| Maximum | 3,534.98 |
| Sum | 91,825,647.92 |

`UnitPrice` runs from 5.00 to 599.99, with median 303.07. No price is missing, zero, or negative. `Discount` takes only the values 0, 0.05, 0.10, 0.15, 0.20, 0.25, and 0.30.

Order status is mixed into the same quantity:

| Status | Rows | Quantity |
|---|---:|---:|
| Delivered | 74,628 | 223,759 |
| Shipped | 15,192 | 45,660 |
| Pending | 4,103 | 12,338 |
| Returned | 3,049 | 9,141 |
| Cancelled | 3,028 | 9,242 |

## 2. Suitability for time-series forecasting

The market-level daily series exists. All 1,825 days from 1 January 2020 through 29 December 2024 have at least one order. Daily total quantity runs from 93 to 271, with median 163.

Product-level history also exists. Each of the 50 products has between 1,910 and 2,098 orders. The mean is exactly 2,000. A product has a sale on a median of 1,213.5 distinct days, inside a span of about 1,824 days. The share of that span with a sale has median 0.665114, so about one third of each product's days have no order. No product has a sale on every calendar day. Collapsing orders to product and day produces 60,649 product-day rows.

That length is enough to fit a daily model. The series does not support a seasonal model. Correlation of the market daily quantity with itself is 0.002169 at 7 days, 0.0082 at 30 days, and 0.02168 at 365 days. Using only `Delivered` rows, those correlations are -0.006698, 0.01825, and 0.026066. Weekday totals run from 42,411 on Sunday to 43,600 on Thursday. Monthly totals move with the number of days in the month. February is the low month in each year because it is shorter, not because a separate seasonal effect is visible.

The file is a weak source for this module even though the calendar is long:

- The publisher calls it synthetic. The measurements agree with an assigned generator: quantity is spread almost evenly over 1 through 5, each product has almost exactly 2,000 orders, and each seller has a median of 50 orders.
- All 50 products occur in all 6 categories. `4K Monitor` is filed under Toys & Games 361 times and under Electronics 322 times. `Winter Jacket` is filed under Home & Kitchen 340 times and under Clothing 321 times. Category is not a property of the product.
- All 50 products occur under all 10 brands.
- There are 1,999 sellers. This is not one SME's inventory.
- Cancelled and returned units are in the file. They are not stock that still needs to be replenished.
- There is no current stock and no supplier lead time, so the file cannot say when or how much to reorder.

## 3. Data dictionary

Types are the pandas types after `read_csv`. `OrderDate` parses completely, but it is text in the file.

| Column | Type | What it holds |
|---|---|---|
| OrderID | text | One id per row. 100,000 distinct values. |
| OrderDate | text | Order date, from 2020-01-01 through 2024-12-29. |
| CustomerID | text | 43,233 customer ids. |
| CustomerName | text | Display name. Not used for demand. |
| ProductID | text | 50 product ids. |
| ProductName | text | One name for each product id. |
| Category | text | 6 labels. Each product appears in every category. |
| Brand | text | 10 labels. Each product appears under every brand. |
| Quantity | integer | Units on the order line, only 1 through 5. |
| UnitPrice | float | Price per unit, 5.00 to 599.99, no currency. |
| Discount | float | Fraction from 0 to 0.30 in steps of 0.05. |
| Tax | float | Tax amount on the line. |
| ShippingCost | float | Shipping amount on the line. |
| TotalAmount | float | `Quantity * UnitPrice * (1 - Discount) + Tax + ShippingCost`. |
| PaymentMethod | text | Payment label. |
| OrderStatus | text | Delivered, Shipped, Pending, Returned, or Cancelled. |
| City | text | 20 city names. |
| State | text | 13 state codes. |
| Country | text | United States, India, Canada, United Kingdom, Australia. |
| SellerID | text | 1,999 seller ids. |

## 4. Missing data

No cell is empty. The fields required for a replenishment decision are still absent.

| Decision | Field that would support it | In this file |
|---|---|---|
| Product | Product id and name | Present. One name per id. |
| Business product | One organization and its own SKU | Absent. `SellerID` is a marketplace seller, and there are 1,999 of them. |
| Historical demand | Date and quantity for that business product | Dates and quantities are present. Status mixes delivered, shipped, pending, returned, and cancelled. |
| Inventory identity | Warehouse or stock location | Absent. |
| Supplier lead time | Days from order to receipt | Absent. No supplier column. |
| Current stock | Units on hand | Absent. |
| Reorder threshold | Minimum stock | Absent. |
| Money | Currency | Absent. |

VEXTRO already has a different place for an SME's own history. `business_products` stores `organization_id`, `sku`, `stock_level`, and `reorder_level`. An accepted sales row stores `business_product_id`, `sale_date`, `quantity`, `unit_price`, and `total_revenue`, with currency defaulting to PKR. The SME import requires `sku`, `sale_date`, `quantity`, and `unit_price`. A search of the backend models finds no supplier lead time. This Kaggle file does not fill that gap, and it should not be loaded as if it were an SME import.

### Weather and other external series

Every one of the 20 cities is paired with all 5 countries, and every one of the 13 states is paired with all 5 countries. Austin, TX is recorded as Australia (214 rows), Canada (309), India (799), the United Kingdom (240), and the United States (3,481). Charlotte, NC and Chicago are also paired with all five countries.

There is no single place, so there is no weather series that matches the rows. The dates do not show a weekly or annual demand cycle that a weather series would be asked to explain. No weather file was joined.

## 5. Recommendation

This dataset is not sufficient for the replenishment module.

It can be aggregated into 50 daily quantity series, and those series are long. It cannot identify one business's product, its stock, or its supplier lead time. Category, brand, and country are not stable attributes. The publisher marks the file as synthetic, and the flat quantity, seller, category, and geography counts agree with that description. A model fit on it would not be a VEXTRO or Pakistan SME result, and no currency in the file is PKR.

Use two sources, for two different jobs:

1. For a public method check, use the UCI Online Retail file. It is one UK non-store retailer selling gifts, with transactions from 1 December 2010 through 9 December 2011. The repository lists 541,909 instances and the columns invoice number, stock code, description, quantity, invoice date, unit price in sterling, customer id, and country. This step did not open that file. It has no on-hand stock and no lead time. Customer country is where the customer lives, not a weather station for the warehouse.
   - Page: https://archive.ics.uci.edu/dataset/352/online+retail
   - DOI: https://doi.org/10.24432/C5BW33
   - File named on that page: `Online Retail.xlsx` (22.6 MB)

2. If the method check needs several years of daily item sales, the M5 competition file is the public Walmart item-store panel, with a calendar and sell prices. This step did not download it. It also has no on-hand inventory and no supplier lead time.
   - Page: https://www.kaggle.com/competitions/m5-forecasting-accuracy

For the VEXTRO decision itself, forecast an organization's imported sales (`sku`, `sale_date`, `quantity`) and compare the result with `stock_level`. Do that only after a lead time has been collected. Do not invent one. On a series like this Kaggle file, do not start with a seasonal model: the 7-day and 365-day correlations are about 0. The next step is still inspection of a real series, not training.

## 6. How to run the inspection

Local command, from `ml`:

```text
python -m demand_forecasting.inspect
```

That writes `ml/artifacts/demand_forecasting/inspection.json`. The notebook `ml/notebooks/13_demand_data_inspection.ipynb` calls the same function. It was prepared for local Jupyter. The first code cell also shows the Colab download, and it uses the local file when it is not running on Colab.

Colab setup, if the project sources are available there:

```python
# This dataset page is public. This machine downloaded it without a kaggle.json.
%pip install -q kagglehub pandas
import kagglehub
from pathlib import Path

csv_path = next(Path(kagglehub.dataset_download("rohiteng/amazon-sales-dataset")).glob("*.csv"))
print(csv_path, csv_path.stat().st_size)
```

Then run `inspect_sales(csv_path)` from `ml/demand_forecasting/inspect.py`. Do not fit a forecasting model in that notebook.

The daily panel prepared from this file is described in `demand_forecasting/PREPARATION.md`. The forecast fit on that panel is described in `demand_forecasting/FORECAST.md`. This inspection notebook does not fit a model.
