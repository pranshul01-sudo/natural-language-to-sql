"""Questions with the tables their answer needs, for the sample company schema.

SPEC comes from the project brief and TUNING was used to adjust the retrieval rules, so
passing them proves little. HELD_OUT was written before the first run and never tuned on.
"""

SPEC = {
    "Show the top 10 customers by total purchase amount.": "customers orders order_items",
    "Find all products whose price is greater than 500.": "products",
    "What was the total revenue in each month?": "orders order_items",
    "Which department has the highest average salary?": "departments employees",
    "Show the number of orders placed in the last 30 days.": "orders",
    "Find customers who have never placed an order.": "customers orders",
    "Show the highest-paid employees in each department.": "employees departments",
}

TUNING = {
    "How many cancelled orders does each sales representative have?": "orders employees",
    "How much did each customer spend last year?": "customers orders order_items",
    "List the five cheapest items in the Audio category": "products categories",
    "Which employees earn more than their manager?": "employees",
    "How many units of each product have we sold?": "products order_items",
    "What percentage of orders were cancelled?": "orders",
    "Which departments are located in Mumbai?": "departments",
    "Show customers from Germany who signed up this year": "customers",
    "What is the average order value?": "orders order_items",
    "Which sales rep handled the most orders?": "employees orders",
    "Which products are running low on stock?": "products",
    "Who manages the Finance department?": "employees departments",
    "Monthly order count for 2026": "orders",
    "Which country brings in the most money?": "customers orders order_items",
    "What is our headcount by department?": "departments employees",
    "Which customers bought a laptop?": "customers orders order_items products",
}

HELD_OUT = {
    "How many people work in Engineering?": "employees departments",
    "What was our best month for sales?": "orders order_items",
    "Which customers ordered more than ten times?": "customers orders",
    "Average price of products by category": "products categories",
    "List orders that have not been shipped yet": "orders",
    "Which items were bought together with the Laptop Pro 14?": "products order_items",
    "Who is the longest-serving employee?": "employees",
    "Show each department head and their salary": "employees departments",
    "How many new customers did we get each month?": "customers",
    "What is the total value of our inventory?": "products",
    "Which employee closed the biggest order?": "employees orders order_items",
    "Do we have customers in Japan?": "customers",
}
