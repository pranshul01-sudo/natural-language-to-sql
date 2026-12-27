-- Fictional data. setseed() makes random() repeatable. Dates are relative to the
-- day the volume is created, so "last 30 days" questions return rows.
--
-- Deliberate edge cases: a department with no employees, customers who never
-- ordered, products that never sold, and orders with no sales representative.

SELECT setseed(0.42);

INSERT INTO departments (department_name, location) VALUES
    ('Engineering', 'Bengaluru'), ('Sales', 'Mumbai'), ('Marketing', 'Delhi'),
    ('Finance', 'Mumbai'), ('Human Resources', 'Pune'), ('Research', 'Hyderabad');

-- 40 employees across the first five departments. Employees 1-5 are the heads.
INSERT INTO employees
    (employee_name, email, job_title, department_id, manager_id, salary, hire_date)
SELECT
    first_name || ' ' || last_name,
    lower(first_name || '.' || last_name || n || '@company.example'),
    CASE WHEN n <= 5 THEN 'Head of ' || d.department_name
         ELSE (ARRAY['Software Engineer', 'Sales Representative', 'Marketing Specialist',
                     'Financial Analyst', 'HR Specialist'])[d.department_id] END,
    d.department_id,
    CASE WHEN n > 5 THEN d.department_id END,
    round(((ARRAY[90000, 60000, 58000, 70000, 52000])[d.department_id]
           + CASE WHEN n <= 5 THEN 50000 ELSE 0 END + random() * 30000)::numeric, 2),
    CURRENT_DATE - 700 - floor(random() * 2500)::int
FROM generate_series(1, 40) AS n
CROSS JOIN LATERAL (SELECT
    (ARRAY['Aarav', 'Diya', 'Kabir', 'Meera', 'Rohan', 'Sara', 'Vikram', 'Ananya', 'Ishaan', 'Priya',
           'Liam', 'Emma', 'Noah', 'Olivia', 'Lucas', 'Sofia', 'Ethan', 'Mia', 'Omar', 'Yuki'])[1 + (n - 1) % 20] AS first_name,
    (ARRAY['Sharma', 'Patel', 'Reddy', 'Iyer', 'Khan', 'Gupta', 'Nair', 'Das', 'Mehta',
           'Smith', 'Garcia', 'Brown', 'Silva', 'Muller', 'Rossi', 'Tanaka', 'Lee'])[1 + (n * 7) % 17] AS last_name
) AS names
JOIN departments AS d ON d.department_id = 1 + (n - 1) % 5
ORDER BY n;

-- 200 customers. Customers 181-200 signed up recently and have never ordered.
INSERT INTO customers (customer_name, email, city, country, signup_date)
SELECT
    first_name || ' ' || last_name,
    lower(first_name || '.' || last_name || n || '@mail.example'),
    (ARRAY['Mumbai', 'Delhi', 'Bengaluru', 'London', 'New York', 'Berlin', 'Tokyo', 'Toronto'])[place],
    (ARRAY['India', 'India', 'India', 'United Kingdom', 'United States', 'Germany', 'Japan', 'Canada'])[place],
    CURRENT_DATE - CASE WHEN n > 180 THEN floor(random() * 90)::int
                        ELSE 550 + floor(random() * 450)::int END
FROM generate_series(1, 200) AS n
CROSS JOIN LATERAL (SELECT
    (ARRAY['Arjun', 'Kavya', 'Rahul', 'Neha', 'Aditya', 'Pooja', 'Karan', 'Riya', 'Dev', 'Tara',
           'James', 'Ava', 'Henry', 'Grace', 'Leo', 'Chloe', 'Felix', 'Nora', 'Kenji', 'Hana'])[1 + (n - 1) % 20] AS first_name,
    (ARRAY['Verma', 'Singh', 'Rao', 'Joshi', 'Kapoor', 'Bose', 'Menon', 'Chopra', 'Pillai',
           'Jones', 'Wilson', 'Clark', 'Weber', 'Schmidt', 'Sato', 'Martin', 'Roy'])[1 + (n * 5) % 17] AS last_name,
    1 + (n * 3) % 8 AS place
) AS names
ORDER BY n;

INSERT INTO categories (category_name) VALUES
    ('Computers'), ('Audio'), ('Furniture'), ('Accessories'), ('Stationery');

-- Products 23 and 24 are new and have never sold.
INSERT INTO products (product_name, category_id, price, stock_quantity) VALUES
    ('Laptop Pro 14', 1, 1499.00, 35),        ('Laptop Air 13', 1, 999.00, 60),
    ('Desktop Workstation', 1, 1899.00, 12),  ('27-inch Monitor', 1, 329.00, 80),
    ('Tablet 11', 1, 549.00, 45),             ('Wireless Headphones', 2, 199.00, 120),
    ('Studio Microphone', 2, 149.00, 40),     ('Bluetooth Speaker', 2, 89.00, 150),
    ('Soundbar', 2, 259.00, 30),              ('Earbuds', 2, 79.00, 200),
    ('Standing Desk', 3, 599.00, 25),         ('Ergonomic Chair', 3, 449.00, 40),
    ('Bookshelf', 3, 129.00, 55),             ('Desk Lamp', 3, 39.00, 140),
    ('Mechanical Keyboard', 4, 119.00, 90),   ('Wireless Mouse', 4, 49.00, 180),
    ('USB-C Hub', 4, 59.00, 160),             ('Laptop Stand', 4, 45.00, 110),
    ('Webcam HD', 4, 69.00, 75),              ('Notebook Set', 5, 15.00, 400),
    ('Gel Pens (12 pack)', 5, 12.00, 500),    ('Desk Organizer', 5, 25.00, 210),
    ('Drafting Table', 3, 749.00, 8),         ('Noise Monitor', 2, 189.00, 0);

-- 1200 orders over the last 540 days, weighted towards some customers.
INSERT INTO orders (customer_id, employee_id, order_date, status)
SELECT
    1 + floor(180 * power(random(), 1.6))::int,
    -- Every fifth employee, starting at 2, works in Sales.
    CASE WHEN random() < 0.6 THEN 2 + 5 * floor(random() * 8)::int END,
    CURRENT_DATE - days_ago,
    (CASE WHEN roll < 0.08 THEN 'cancelled'
          WHEN days_ago < 4 THEN 'pending'
          WHEN days_ago < 10 THEN 'shipped'
          ELSE 'delivered' END)::order_status
FROM (
    SELECT n, floor(random() * 540)::int AS days_ago, random() AS roll
    FROM generate_series(1, 1200) AS n
) AS drafts
ORDER BY days_ago DESC, n;

-- One to four different products per order. Older orders were sold 5% cheaper.
INSERT INTO order_items (order_id, product_id, quantity, unit_price)
SELECT
    o.order_id,
    p.product_id,
    1 + floor(random() * 3)::int,
    round(p.price * CASE WHEN o.order_date < CURRENT_DATE - 365 THEN 0.95 ELSE 1 END, 2)
FROM orders AS o
CROSS JOIN LATERAL (
    SELECT product_id, price
    FROM products
    WHERE product_id <= 22
    ORDER BY random()
    LIMIT 1 + o.order_id % 4
) AS p;

ANALYZE;
