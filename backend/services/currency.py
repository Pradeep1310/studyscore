"""Agency (tenant) currency — EnrolPulse is global, not India-only.

Each agency picks its reporting currency (INR default for existing
tenants). Dashboard estimates are shown in that currency with its
locale. Commission records always keep the currency they were contracted
in; nothing here converts money between currencies.
"""

# code -> (label, locale for number formatting, default average-commission
# estimate per enrolment in that currency — agency can override it in
# Settings; these are starting estimates, not claims)
SUPPORTED_CURRENCIES = {
    "INR": ("Indian rupee (₹)", "en-IN", 90000),
    "NPR": ("Nepalese rupee (रू)", "ne-NP", 150000),
    "BDT": ("Bangladeshi taka (৳)", "bn-BD", 120000),
    "LKR": ("Sri Lankan rupee (Rs)", "en-LK", 300000),
    "PKR": ("Pakistani rupee (Rs)", "en-PK", 300000),
    "USD": ("US dollar ($)", "en-US", 1000),
    "GBP": ("British pound (£)", "en-GB", 800),
    "EUR": ("Euro (€)", "en-IE", 900),
    "AED": ("UAE dirham (د.إ)", "en-AE", 4000),
    "AUD": ("Australian dollar (A$)", "en-AU", 1500),
    "CAD": ("Canadian dollar (C$)", "en-CA", 1400),
}

DEFAULT_CURRENCY = "INR"


def normalise_currency(raw) -> str:
    code = str(raw or "").strip().upper()
    return code if code in SUPPORTED_CURRENCIES else DEFAULT_CURRENCY


def tenant_currency_settings(tenant: dict | None) -> dict:
    """Resolve a tenant's currency + estimate, with safe defaults for
    tenants created before this setting existed."""
    tenant = tenant or {}
    code = normalise_currency(tenant.get("currency"))
    label, locale, default_estimate = SUPPORTED_CURRENCIES[code]
    estimate = tenant.get("avg_commission_estimate")
    try:
        estimate = float(estimate)
        if estimate <= 0:
            estimate = default_estimate
    except (TypeError, ValueError):
        estimate = default_estimate
    return {
        "currency": code,
        "currency_label": label,
        "locale": locale,
        "avg_commission_estimate": estimate,
        "estimate_is_default": tenant.get("avg_commission_estimate") is None,
    }
