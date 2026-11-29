# Proposed inventory columns

This is a proposal for the backend owner. It is not a migration, and it has not been applied.

`business_products` and `sales_records` already exist. Module 6.9 reads them. It does not add a second product table or a second sales table, and it does not write `reorder_level`.

The product model already has:

- `stock_level`, a non-negative integer, used as current stock when the SME route does not override it
- `reorder_level`, a stored threshold set by the business, returned beside the calculated reorder point and left unchanged

`sales_records` already has `business_product_id`, `sale_date`, and `quantity`. Those rows are the demand history for an organization product.

These inputs are still absent:

- supplier lead time
- cycle service level
- quantity already on order
- a supplier

Until columns exist, the SME route requires `lead_time_days` on the request. Service level, planning period, and on-order quantity have request defaults. The response labels lead time as `request`.

## Columns, if the backend owner wants them on `business_products`

```sql
ALTER TABLE business_products
    ADD COLUMN lead_time_days integer,
    ADD COLUMN service_level numeric(4, 3),
    ADD COLUMN on_order integer NOT NULL DEFAULT 0;

ALTER TABLE business_products
    ADD CONSTRAINT ck_business_products_lead_time_non_negative
        CHECK (lead_time_days IS NULL OR lead_time_days >= 0),
    ADD CONSTRAINT ck_business_products_service_level_range
        CHECK (service_level IS NULL OR (service_level > 0 AND service_level < 1)),
    ADD CONSTRAINT ck_business_products_on_order_non_negative
        CHECK (on_order >= 0);
```

`lead_time_days` and `service_level` should stay nullable. A default of zero or 0.95 would look like a measured supplier setting. `reorder_level` should remain the business's stored threshold. The calculated reorder point belongs in the API response, not in that column, unless the owner explicitly chooses to save it.
