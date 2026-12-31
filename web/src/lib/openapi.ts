// Ask the running server what it declares, for optional routes other workers may add.
import { useApi } from "./query";

type OpenApi = { paths?: Record<string, Record<string, { parameters?: { name: string }[] }>> };

export function useDeclares(path: string, method: "get" | "post" | "patch", parameter?: string): boolean {
  const spec = useApi<OpenApi>("/openapi.json");
  const operation = spec.data?.paths?.[`/api/v1${path}`]?.[method];
  if (!operation) return false;
  return parameter ? !!operation.parameters?.some((p) => p.name === parameter) : true;
}
