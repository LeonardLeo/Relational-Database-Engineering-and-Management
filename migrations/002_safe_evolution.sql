-- Add nullable first, backfill, then enforce the invariant.
ALTER TABLE products ADD COLUMN reorder_point integer;
UPDATE products SET reorder_point = 5;
ALTER TABLE products ALTER COLUMN reorder_point SET DEFAULT 5;
ALTER TABLE products ALTER COLUMN reorder_point SET NOT NULL;
ALTER TABLE products ADD CONSTRAINT valid_reorder_point CHECK (reorder_point >= 0) NOT VALID;
ALTER TABLE products VALIDATE CONSTRAINT valid_reorder_point;
-- Widen monetary precision without changing existing values.
ALTER TABLE products ALTER COLUMN price TYPE numeric(12,2);
ALTER TABLE order_lines ALTER COLUMN unit_price TYPE numeric(12,2);
CREATE TABLE stock_events (
    event_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_id bigint NOT NULL REFERENCES products(product_id),
    old_stock integer NOT NULL,
    new_stock integer NOT NULL,
    changed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (old_stock >= 0 AND new_stock >= 0 AND old_stock <> new_stock)
);
CREATE FUNCTION log_stock_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.stock IS DISTINCT FROM NEW.stock THEN
        INSERT INTO stock_events(product_id,old_stock,new_stock)
        VALUES (NEW.product_id,OLD.stock,NEW.stock);
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER stock_change AFTER UPDATE OF stock ON products
FOR EACH ROW EXECUTE FUNCTION log_stock_change();
