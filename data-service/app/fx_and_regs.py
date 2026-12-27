import time
from typing import Any

import httpx

CURRENCY_META = {
    "USD": ("US Dollar", "$"),
    "EUR": ("Euro", "€"),
    "GBP": ("British Pound", "£"),
    "THB": ("Thai Baht", "฿"),
    "JPY": ("Japanese Yen", "¥"),
    "INR": ("Indian Rupee", "₹"),
    "AUD": ("Australian Dollar", "A$"),
    "CAD": ("Canadian Dollar", "C$"),
    "CHF": ("Swiss Franc", "CHF"),
    "SGD": ("Singapore Dollar", "S$"),
    "AED": ("UAE Dirham", "د.إ"),
    "VND": ("Vietnamese Dong", "₫"),
    "IDR": ("Indonesian Rupiah", "Rp"),
    "MYR": ("Malaysian Ringgit", "RM"),
    "TRY": ("Turkish Lira", "₺"),
    "GEL": ("Georgian Lari", "₾"),
}

FALLBACK_RATES = {
    "USD": 1.0,
    "EUR": 0.92,
    "GBP": 0.78,
    "THB": 34.8,
    "JPY": 152.4,
    "INR": 84.1,
    "AUD": 1.52,
    "CAD": 1.38,
    "CHF": 0.88,
    "SGD": 1.33,
    "AED": 3.67,
    "VND": 25300.0,
    "IDR": 15800.0,
    "MYR": 4.42,
    "TRY": 34.5,
    "GEL": 2.72,
}

_fx_cache: dict[str, Any] = {"ts": 0.0, "rates": None, "source": "fallback", "stale": True}
_FX_TTL_SECONDS = 1800


async def get_fx_rates() -> dict[str, Any]:
    now = time.time()
    if _fx_cache["rates"] and not _fx_cache.get("stale") and (now - _fx_cache["ts"]) < _FX_TTL_SECONDS:
        return {
            "rates": _fx_cache["rates"],
            "source": _fx_cache["source"],
            "updated_at": _fx_cache["ts"],
            "stale": False,
        }

    rates_map = dict(FALLBACK_RATES)
    source = "fallback"
    fetched = False
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            resp = await client.get("https://open.er-api.com/v6/latest/USD")
            if resp.status_code == 200:
                data = resp.json()
                live = data.get("rates", {})
                if live:
                    for code in CURRENCY_META:
                        if code in live:
                            rates_map[code] = float(live[code])
                    source = "open.er-api.com"
                    fetched = True
    except Exception:
        pass

    if not fetched and _fx_cache["rates"] and _fx_cache["source"] != "fallback":
        # Preserve the last known good live rates rather than overwriting with static fallbacks.
        _fx_cache["stale"] = True
        return {
            "rates": _fx_cache["rates"],
            "source": _fx_cache["source"],
            "updated_at": _fx_cache["ts"],
            "stale": True,
        }

    formatted = [
        {
            "code": code,
            "rate": rates_map.get(code, 1.0),
            "name": name,
            "symbol": symbol,
        }
        for code, (name, symbol) in CURRENCY_META.items()
    ]
    _fx_cache["ts"] = now
    _fx_cache["rates"] = formatted
    _fx_cache["source"] = source
    _fx_cache["stale"] = not fetched
    return {"rates": formatted, "source": source, "updated_at": now, "stale": not fetched}


REGULATION_DATABASE = [
    {
        "id": "reg_2026_001",
        "country_code": "TH",
        "title": "Destination Thailand Visa (DTV) Expansion",
        "description": "The 180-day remote work visa now includes expanded software, consulting, and creative categories.",
        "severity": "informational",
        "date_detected": "2026-03-15",
        "impacted_citizenships": ["US", "GB", "DE", "IN", "AU", "CA", "FR"],
    },
    {
        "id": "reg_2026_002",
        "country_code": "EU",
        "title": "EES Biometric Entry/Exit System Active",
        "description": "Automated biometric logging of all Schengen entries and exits. The 90/180 rolling window is enforced automatically at border gates.",
        "severity": "critical",
        "date_detected": "2026-05-01",
        "impacted_citizenships": ["US", "CA", "AU", "GB", "NZ", "JP", "SG"],
    },
    {
        "id": "reg_2026_003",
        "country_code": "VN",
        "title": "90-Day Multiple Entry E-Visa Standardized",
        "description": "Vietnam has formalized 90-day multiple-entry e-visas with streamlined 3-day processing.",
        "severity": "informational",
        "date_detected": "2026-04-10",
        "impacted_citizenships": ["IN", "CN", "US", "GB", "DE", "AU"],
    },
    {
        "id": "reg_2026_004",
        "country_code": "MY",
        "title": "DE RANTAU Digital Nomad Pass Threshold Update",
        "description": "Minimum annual income thresholds and MDAC digital arrival card rules updated for 2026.",
        "severity": "warning",
        "date_detected": "2026-02-20",
        "impacted_citizenships": ["US", "GB", "DE", "AU", "IN", "CA"],
    },
    {
        "id": "reg_2026_005",
        "country_code": "GB",
        "title": "UK Electronic Travel Authorisation (ETA) Mandatory",
        "description": "Visa-exempt nationals including US, Canadian, and EU travelers must obtain an ETA prior to boarding UK-bound transport.",
        "severity": "warning",
        "date_detected": "2026-01-10",
        "impacted_citizenships": ["US", "CA", "AU", "FR", "DE", "ES", "IT"],
    },
]


def get_regulations(citizenships: list[str]) -> list[dict[str, Any]]:
    if not citizenships:
        return REGULATION_DATABASE
    upper = {c.upper() for c in citizenships}
    matched = [r for r in REGULATION_DATABASE if any(c in upper for c in r["impacted_citizenships"])]
    return matched if matched else REGULATION_DATABASE
