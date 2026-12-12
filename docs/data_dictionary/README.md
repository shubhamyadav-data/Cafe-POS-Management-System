# SQLite Data Dictionary

The machine-readable source inspection is stored in
`../database_design/sqlite_inspection.json`.

It contains:

- every source table and its create statement;
- all source columns and declared types;
- primary-key and nullability metadata;
- indexes;
- foreign-key relationships;
- row counts;
- SQLite integrity result;
- foreign-key violations, if any.

## Confirmed source findings

- `orders` is the order-level table. It has 3,005 rows in the inspected database.
- `order_items` is the line-item table. It has 5,840 rows.
- `products` contains 32 menu rows.
- `order_items.order_id` references `orders.id`.
- `order_items.product_id` references `products.id`.
- Orders include invoice number, local order timestamp, order type, subtotal,
  discount, CGST, SGST, round-off, total, payment method and GST-inclusive flag.
- Order items include product snapshot name, quantity, unit price and item total.
- The source database and the Phase 1 backup both passed SQLite integrity checks.
- No foreign-key violations were reported.
- Money is stored in SQLite `REAL` columns; the ETL must use decimal-safe
  transformation and reconciliation rather than assuming exact binary floats.

## Analytical mapping caution

Do not join order totals to order items and sum them as both measures, because
one order may contain several products. Order-level values come from `orders`;
product-line quantities and item amounts come from `order_items`. Existing report
logic treats `orders.total` as GST-inclusive bill sales and item revenue from
`order_items.taxable_total`, with `order_items.total` as the fallback for older rows.

Do not commit customer information or database backups containing business data.
