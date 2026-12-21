export type Observation = {
  object_id: string;
  sample_id: number;
  observed_at: string;
  position_km: [number, number, number];
  noise_sigma_km: number;
};

const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export async function getObservation(signal: AbortSignal): Promise<Observation> {
  const response = await fetch(`${apiBase}/api/observation`, {
    cache: "no-store",
    signal,
  });
  if (!response.ok) throw new Error(`API returned ${response.status}`);

  const body: unknown = await response.json();
  if (!isObservation(body)) throw new Error("Invalid observation response");
  return body;
}

function isObservation(value: unknown): value is Observation {
  if (typeof value !== "object" || value === null) return false;
  const data = value as Record<string, unknown>;
  return (
    data.object_id === "SAT-01" &&
    typeof data.sample_id === "number" &&
    typeof data.observed_at === "string" &&
    Array.isArray(data.position_km) &&
    data.position_km.length === 3 &&
    data.position_km.every((axis) => typeof axis === "number" && Number.isFinite(axis)) &&
    typeof data.noise_sigma_km === "number"
  );
}
