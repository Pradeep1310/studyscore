"""Idempotent Stripe catalog setup for Enrollment Recovery Platform.

Creates two Products (Pro Plan, Scale Plan) with monthly prices in INR
(paise: ₹5,900 → 590000, ₹19,900 → 1990000). The Free tier is NOT a
Stripe product — it's the default `tenants.plan="free"` at signup.

Idempotent — safe to re-run:
  - Products deduped by metadata.emergent_product_id
  - Prices deduped by lookup_key; amount changes deactivate the old price
    and create a new one under the same lookup_key so app code never
    needs to change.
"""
import os
import stripe

from dotenv import load_dotenv

load_dotenv("/app/backend/.env")

stripe.api_key = os.environ["STRIPE_SECRET_KEY"]


CATALOG = [
    {
        "emergent_product_id": "erp_pro_plan",
        "name": "ERP · Pro Plan",
        "description": "500 students, 10 counsellors, ads sync, 500 AI credits/mo, 1yr audit retention.",
        "tax_code": "txcd_10103001",   # SaaS
        "prices": [
            {"lookup_key": "erp_pro_monthly",
             "amount": 590000, "currency": "inr", "interval": "month"},
        ],
    },
    {
        "emergent_product_id": "erp_scale_plan",
        "name": "ERP · Scale Plan",
        "description": "Unlimited students + counsellors, Google + Meta Ads sync, unlimited AI, 3yr audit retention.",
        "tax_code": "txcd_10103001",
        "prices": [
            {"lookup_key": "erp_scale_monthly",
             "amount": 1990000, "currency": "inr", "interval": "month"},
        ],
    },
]


def get_or_create_product(entry):
    for p in stripe.Product.list(active=True, limit=100).auto_paging_iter():
        if p.to_dict().get("metadata", {}).get("emergent_product_id") == entry["emergent_product_id"]:
            print(f"  product exists: {entry['name']}  id={p.id}")
            return p
    p = stripe.Product.create(
        name=entry["name"],
        description=entry["description"],
        tax_code=entry.get("tax_code"),
        metadata={"managed_by": "emergent", "emergent_product_id": entry["emergent_product_id"]},
    )
    print(f"  product CREATED: {entry['name']}  id={p.id}")
    return p


def ensure_price(product, spec):
    existing = stripe.Price.list(lookup_keys=[spec["lookup_key"]], active=True, limit=1).data
    if existing and (existing[0].unit_amount != spec["amount"] or existing[0].currency != spec["currency"]):
        print(f"  price stale, deactivating: {spec['lookup_key']}")
        stripe.Price.modify(existing[0].id, active=False)
        existing = []
    if existing:
        print(f"  price exists: {spec['lookup_key']}  id={existing[0].id}")
        return existing[0]
    kwargs = dict(
        product=product.id,
        unit_amount=spec["amount"],
        currency=spec["currency"],
        lookup_key=spec["lookup_key"],
        transfer_lookup_key=True,
    )
    if spec.get("interval"):
        kwargs["recurring"] = {"interval": spec["interval"]}
    p = stripe.Price.create(**kwargs)
    print(f"  price CREATED: {spec['lookup_key']}  id={p.id}  amount={spec['amount']}{spec['currency']}")
    return p


def main():
    print("Stripe catalog setup — account", os.environ.get("STRIPE_ACCOUNT_ID"))
    for entry in CATALOG:
        print(entry["name"])
        product = get_or_create_product(entry)
        for spec in entry["prices"]:
            ensure_price(product, spec)
    print("Done.")


if __name__ == "__main__":
    main()
