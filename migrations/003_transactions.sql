-- Single-product order. Caller controls the transaction boundary.
CREATE FUNCTION place_order(p_customer bigint,p_product bigint,p_quantity integer,p_request uuid)
RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE v_order bigint; v_price numeric(12,2);
BEGIN
    IF p_quantity IS NULL OR p_quantity <= 0 THEN
        RAISE EXCEPTION 'Quantity must be positive' USING ERRCODE='22023';
    END IF;
    INSERT INTO orders(customer_id,request_key) VALUES (p_customer,p_request)
        RETURNING order_id INTO v_order;
    -- Atomic conditional update: PostgreSQL rechecks stock after waiting for the row lock.
    UPDATE products SET stock = stock-p_quantity
    WHERE product_id=p_product AND stock>=p_quantity RETURNING price INTO v_price;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Product missing or insufficient stock' USING ERRCODE='P0001';
    END IF;
    INSERT INTO order_lines(order_id,product_id,quantity,unit_price)
    VALUES (v_order,p_product,p_quantity,v_price);
    RETURN v_order;
END $$;
CREATE INDEX orders_customer_created_idx ON orders(customer_id,created_at DESC);
CREATE INDEX stock_events_product_idx ON stock_events(product_id,event_id DESC);
CREATE VIEW inventory_status AS
SELECT product_id,sku,name,price,stock,reorder_point,
       CASE WHEN stock=0 THEN 'Out of stock' WHEN stock<=reorder_point THEN 'Low stock' ELSE 'Available' END AS status
FROM products;
CREATE VIEW order_summary AS
SELECT o.order_id,o.created_at,c.name AS customer,p.name AS product,l.quantity,l.unit_price,
       l.quantity*l.unit_price AS total
FROM orders o JOIN customers c USING(customer_id)
JOIN order_lines l USING(order_id) JOIN products p USING(product_id);
