"""Azure Retail Prices API (keyless, documented): GPU VM prices, shown per GPU-hour."""

from urllib.parse import quote

from server import clock
from server.intel.adapters import Batch, Context, SourceError, require_json

API = "https://prices.azure.com/api/retail/prices"
# VM size -> (GPU, GPUs per VM), from Microsoft's VM size documentation.
SKUS = {
    "Standard_NC4as_T4_v3": ("T4", 1),
    "Standard_NV36ads_A10_v5": ("A10", 1),
    "Standard_NC24ads_A100_v4": ("A100 80GB", 1),
    "Standard_ND96asr_v4": ("A100 40GB", 8),
    "Standard_ND96amsr_A100_v4": ("A100 80GB", 8),
    "Standard_NC40ads_H100_v5": ("H100 NVL", 1),
    "Standard_ND96isr_H100_v5": ("H100", 8),
    "Standard_ND96isr_H200_v5": ("H200", 8),
    "Standard_ND96isr_MI300X_v5": ("MI300X", 8),
    "Standard_ND128isr_NDR_GB200_v6": ("GB200", 4),
}
REGIONS = ("eastus", "eastus2")


def query_url() -> str:
    skus = " or ".join(f"armSkuName eq '{sku}'" for sku in SKUS)
    regions = " or ".join(f"armRegionName eq '{region}'" for region in REGIONS)
    flt = f"serviceName eq 'Virtual Machines' and priceType eq 'Consumption' and ({regions}) and ({skus})"
    return f"{API}?$filter={quote(flt)}"


def parse_prices(payload: dict, *, now) -> list[dict]:
    """Cheapest on-demand and spot Linux price per GPU model across the chosen regions."""
    best: dict[tuple[str, str], dict] = {}
    for row in payload.get("Items") or []:
        sku = row.get("armSkuName")
        meter = str(row.get("meterName", ""))
        price = row.get("retailPrice")
        if (
            sku not in SKUS
            or "Windows" in str(row.get("productName", ""))
            or "Low Priority" in meter
            or row.get("unitOfMeasure") != "1 Hour"
            or row.get("currencyCode") != "USD"
            or not isinstance(price, int | float)
            or price <= 0
        ):
            continue
        gpu, count = SKUS[sku]
        tier = "Azure spot" if meter.endswith("Spot") else "Azure on-demand"
        per_gpu = round(price / count, 4)
        key = (tier, gpu)
        if key not in best or per_gpu < best[key]["price"]:
            region = row.get("armRegionName")
            where = quote(f"armSkuName eq '{sku}' and armRegionName eq '{region}'")
            best[key] = {
                "model_name": None,
                "provider": tier,
                "kind": "gpu_hour",
                "price": per_gpu,
                "unit": "per_hour",
                "gpu": gpu,
                "observed_at": clock.iso(now),
                "source_url": f"{API}?$filter={where}",
                "source_name": f"Azure Retail Prices API: {sku} {region}, VM price ÷ {count} GPU",
            }
    return list(best.values())


def fetch(ctx: Context) -> Batch:
    url, rows = query_url(), []
    for _ in range(4):
        payload = require_json(ctx.get(url, max_bytes=4_000_000, timeout=30))
        rows += payload.get("Items") or []
        url = payload.get("NextPageLink")
        if not url:
            break
    prices = parse_prices({"Items": rows}, now=ctx.now)
    if not prices:
        raise SourceError("No GPU prices were found in the response.", "format", retryable=False)
    return Batch(prices=prices)
