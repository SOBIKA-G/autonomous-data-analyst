"""Small Olist-style dataset with known relationships, decoys and a few orphans."""
import numpy as np
import pandas as pd


def olist_like(seed: int = 0) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    customers = pd.DataFrame({"customer_id": [f"c{i:04d}" for i in range(200)],
                              "state": rng.choice(["SP", "RJ", "MG"], 200)})
    products = pd.DataFrame({"product_id": [f"p{i:03d}" for i in range(50)],
                             "category": rng.choice(["toys", "books", "tech", "home", "food"], 50)})
    n_orders = 600
    order_ids = [f"o{i:05d}" for i in range(n_orders)]
    cust = rng.choice(customers["customer_id"], n_orders).astype(object)
    cust[:6] = "c9999"  # 6 orphan orders (customer not in customers)
    orders = pd.DataFrame({"order_id": order_ids, "customer_id": cust,
                           "order_total": rng.uniform(20, 300, n_orders).round(2)})
    rows = []
    for oid in order_ids:
        for _ in range(rng.integers(1, 4)):
            rows.append((oid, rng.choice(products["product_id"]), round(float(rng.uniform(5, 100)), 2)))
    items = pd.DataFrame(rows, columns=["order_id", "product_id", "price"])
    reviewed = rng.choice(order_ids, int(n_orders * 0.95), replace=False)
    extra = rng.choice(reviewed, 60, replace=False)          # some orders reviewed twice
    review_orders = np.concatenate([reviewed, extra])
    reviews = pd.DataFrame({"order_id": review_orders, "score": rng.integers(1, 6, len(review_orders))})
    # decoys / special cases
    departments = pd.DataFrame({"id": range(1, 9), "dept": list("abcdefgh")})
    teams = pd.DataFrame({"id": range(1, 9), "team": list("ijklmnop")})
    loyalty = pd.DataFrame({"cust_no": customers["customer_id"].head(100).values,  # renamed key, 1:1
                            "tier": rng.choice(["gold", "silver"], 100)})
    return {"customers": customers, "products": products, "orders": orders, "order_items": items,
            "reviews": reviews, "departments": departments, "teams": teams, "loyalty": loyalty}
