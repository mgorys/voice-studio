export type ModelState =
  | "inactive"
  | "loading"
  | "ready"
  | "generating"
  | "converting"
  | "error";

export interface ModelStatus {
  state: ModelState;
  device: string | null;
  message: string;
  error: string | null;
}

export interface GeneratedAudio {
  id: string;
  filename: string;
  sample_rate: number;
  audio_url: string;
  download_url: string;
}

export interface VoiceSampleRecord {
  id: string;
  filename: string;
  media_type: string;
  audio_url: string;
}

export interface ApiResponse<T> {
  data: T;
  status: number;
}

export interface ChatResponse {
  answer: string;
}

const apiBase = import.meta.env.VITE_API_BASE_URL ?? "http://127.0.0.1:8000";

async function request<T>(
  path: string,
  init?: RequestInit,
): Promise<ApiResponse<T>> {
  let response: Response;
  try {
    response = await fetch(new URL(path, apiBase), init);
  } catch {
    throw new Error(
      "Nie można połączyć się z lokalnym API. Uruchom services/api zgodnie z instrukcją.",
    );
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail =
      typeof body === "object" && body !== null && "detail" in body
        ? String(body.detail)
        : `Błąd lokalnego API (${response.status}).`;
    throw new Error(detail);
  }
  return { data: body as T, status: response.status };
}

export function getModelStatus(): Promise<ApiResponse<ModelStatus>> {
  return request<ModelStatus>("/api/model/status");
}

export function getSeedVCStatus(): Promise<ApiResponse<ModelStatus>> {
  return request<ModelStatus>("/api/seedvc/status");
}

export function activateSeedVC(): Promise<ModelStatus> {
  return request<ModelStatus>("/api/seedvc/activate", { method: "POST" }).then(
    ({ data }) => data,
  );
}

export function generateSpeech(
  text: string,
  referenceAudio: File | null,
): Promise<GeneratedAudio> {
  const form = new FormData();
  form.set("text", text);
  if (referenceAudio)
    form.set("reference_audio", referenceAudio, referenceAudio.name);
  return request<GeneratedAudio>("/api/tts", {
    method: "POST",
    body: form,
  }).then(({ data }) => data);
}

export function convertVoice(
  sourceAudio: File,
  targetSampleId: string,
): Promise<GeneratedAudio> {
  const form = new FormData();
  form.set("source_audio", sourceAudio, sourceAudio.name);
  form.set("target_sample_id", targetSampleId);
  return request<GeneratedAudio>("/api/seedvc/convert", {
    method: "POST",
    body: form,
  }).then(({ data }) => data);
}

export function getSeedVCSamples(): Promise<ApiResponse<VoiceSampleRecord[]>> {
  return request<VoiceSampleRecord[]>("/api/seedvc/samples");
}

export function saveSeedVCSample(file: File): Promise<VoiceSampleRecord> {
  const form = new FormData();
  form.set("audio", file, file.name);
  return request<VoiceSampleRecord>("/api/seedvc/samples", {
    method: "POST",
    body: form,
  }).then(({ data }) => data);
}

export async function downloadSeedVCSample(
  sample: VoiceSampleRecord,
): Promise<File> {
  let response: Response;
  try {
    response = await fetch(resultUrl(sample.audio_url));
  } catch {
    throw new Error("Nie można pobrać próbki z lokalnej biblioteki.");
  }
  if (!response.ok)
    throw new Error("Nie można pobrać próbki z lokalnej biblioteki.");
  const blob = await response.blob();
  return new File([blob], sample.filename, {
    type: blob.type || sample.media_type,
  });
}

export function resultUrl(path: string): string {
  return new URL(path, apiBase).toString();
}
export function askAgent(question: string): Promise<ChatResponse> {
  return request<ChatResponse>("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  }).then(({ data }) => data);
}
