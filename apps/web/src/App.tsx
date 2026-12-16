import { useEffect, useMemo, useRef, useState } from "react";
import {
  activateSeedVC,
  convertVoice,
  downloadSeedVCSample,
  generateSpeech,
  GeneratedAudio,
  getModelStatus,
  getSeedVCSamples,
  getSeedVCStatus,
  ModelStatus,
  resultUrl,
  saveSeedVCSample,
  askAgent,
} from "./api";

interface VoiceSample {
  id: string;
  file: File;
  name: string;
}

const MAX_TEXT_LENGTH = 2_000;
const RECORDING_LIMIT_MS = 30_000;

function makeWav(samples: Float32Array, sampleRate: number): File {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);
  const writeText = (offset: number, value: string) => {
    for (let i = 0; i < value.length; i += 1)
      view.setUint8(offset + i, value.charCodeAt(i));
  };
  writeText(0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  writeText(8, "WAVE");
  writeText(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeText(36, "data");
  view.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i += 1) {
    const value = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(
      44 + i * 2,
      value < 0 ? value * 0x8000 : value * 0x7fff,
      true,
    );
  }
  return new File([buffer], `nagranie-${Date.now()}.wav`, {
    type: "audio/wav",
  });
}

async function decodeRecording(recording: Blob): Promise<File> {
  const context = new AudioContext();
  try {
    const decoded = await context.decodeAudioData(
      await recording.arrayBuffer(),
    );
    const targetRate = 16_000;
    const offline = new OfflineAudioContext(
      1,
      Math.ceil(decoded.duration * targetRate),
      targetRate,
    );
    const source = offline.createBufferSource();
    source.buffer = decoded;
    source.connect(offline.destination);
    source.start();
    const resampled = await offline.startRendering();
    return makeWav(resampled.getChannelData(0), targetRate);
  } finally {
    await context.close();
  }
}

function App() {
  const [mode, setMode] = useState<"tts" | "seedvc">("tts");
  const [text, setText] = useState("");
  const [sourceAudio, setSourceAudio] = useState<File | null>(null);
  const [samples, setSamples] = useState<VoiceSample[]>([]);
  const [selectedSampleId, setSelectedSampleId] = useState("");
  const [modelStatus, setModelStatus] = useState<ModelStatus | null>(null);
  const [seedStatus, setSeedStatus] = useState<ModelStatus | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [result, setResult] = useState<GeneratedAudio | null>(null);
  const [generating, setGenerating] = useState(false);
  const [converting, setConverting] = useState(false);
  const [switchingEngine, setSwitchingEngine] = useState(false);
  const [recording, setRecording] = useState(false);
  const [recordingSupported, setRecordingSupported] = useState(false);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const recordTimerRef = useRef<number | null>(null);
  const [answer, setAnswer] = useState("");
  const [asking, setAsking] = useState(false);
  const [playAnswer, setPlayAnswer] = useState(false);
  const selectedSample = useMemo(
    () =>
      samples.find((sample) => sample.id === selectedSampleId)?.file ?? null,
    [samples, selectedSampleId],
  );
  const seedSamples = samples;
  const selectedSeedSampleId = seedSamples.some(
    (sample) => sample.id === selectedSampleId,
  )
    ? selectedSampleId
    : "";

  useEffect(() => {
    setRecordingSupported(
      window.isSecureContext &&
        Boolean(navigator.mediaDevices?.getUserMedia) &&
        typeof MediaRecorder !== "undefined" &&
        typeof AudioContext !== "undefined" &&
        typeof OfflineAudioContext !== "undefined",
    );
    let active = true;
    let timeoutId: number | null = null;
    let completed = false;
    const refresh = async () => {
      try {
        const response = await getModelStatus();
        if (active) {
          setModelStatus(response.data);
          setApiError(null);
          completed = response.status === 200;
        }
      } catch (error) {
        if (active)
          setApiError(
            error instanceof Error ? error.message : "Błąd połączenia z API.",
          );
      }
      if (active && !completed)
        timeoutId = window.setTimeout(() => {
          void refresh();
        }, 2_000);
    };
    void refresh();
    void getSeedVCSamples()
      .then(async ({ data }) => {
        const saved = await Promise.all(
          data.map(async (sample) => ({
            id: sample.id,
            file: await downloadSeedVCSample(sample),
            name: sample.filename,
          })),
        );
        if (active) setSamples((current) => [...saved, ...current]);
      })
      .catch(() => undefined);
    return () => {
      active = false;
      if (timeoutId !== null) window.clearTimeout(timeoutId);
      if (recordTimerRef.current !== null)
        window.clearTimeout(recordTimerRef.current);
      streamRef.current?.getTracks().forEach((track) => track.stop());
    };
  }, []);

  const addSample = (file: File, id: string, name: string = file.name) => {
    setSamples((current) => [
      ...current.filter((sample) => sample.id !== id),
      { id, file, name },
    ]);
    setSelectedSampleId(id);
    setActionError(null);
  };

  const handleUpload = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (file) {
      setActionError(null);
      void saveSeedVCSample(file)
        .then((sample) => addSample(file, sample.id, sample.filename))
        .catch((error) => {
          setActionError(
            error instanceof Error
              ? error.message
              : "Nie udało się dodać próbki do folderu inputs/voices.",
          );
        });
    }
    event.target.value = "";
  };

  const selectMode = (nextMode: "tts" | "seedvc") => {
    setMode(nextMode);
    setActionError(null);
    if (nextMode === "tts") {
      void getModelStatus()
        .then(({ data }) => setModelStatus(data))
        .catch((error) => {
          setApiError(
            error instanceof Error ? error.message : "Błąd połączenia z API.",
          );
        });
    } else {
      void getSeedVCStatus()
        .then(({ data }) => setSeedStatus(data))
        .catch((error) => {
          setApiError(
            error instanceof Error ? error.message : "Błąd połączenia z API.",
          );
        });
    }
  };

  const prepareSeedVC = async () => {
    setActionError(null);
    setApiError(null);
    setSwitchingEngine(true);
    setSeedStatus({
      state: "loading",
      device: null,
      message: "Ładuję Seed-VC na GPU. VoxCPM2 pozostaje załadowany.",
      error: null,
    });
    try {
      setSeedStatus(await activateSeedVC());
      setModelStatus((await getModelStatus()).data);
    } catch (error) {
      setActionError(
        error instanceof Error
          ? error.message
          : "Nie udało się przygotować Seed-VC.",
      );
      void getSeedVCStatus()
        .then(({ data }) => setSeedStatus(data))
        .catch(() => undefined);
      void getModelStatus()
        .then(({ data }) => setModelStatus(data))
        .catch(() => undefined);
    } finally {
      setSwitchingEngine(false);
    }
  };

  const handleSourceUpload = (event: React.ChangeEvent<HTMLInputElement>) => {
    setSourceAudio(event.target.files?.[0] ?? null);
    setResult(null);
    setActionError(null);
    event.target.value = "";
  };

  const handleSeedTargetUpload = (
    event: React.ChangeEvent<HTMLInputElement>,
  ) => {
    const file = event.target.files?.[0];
    if (file) {
      setActionError(null);
      void saveSeedVCSample(file)
        .then((sample) => addSample(file, sample.id, sample.filename))
        .catch((error) => {
          setActionError(
            error instanceof Error
              ? error.message
              : "Nie udało się dodać próbki do folderu inputs/voices.",
          );
        });
    }
    event.target.value = "";
  };

  const startRecording = async () => {
    setActionError(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      const recorder = new MediaRecorder(stream);
      recorderRef.current = recorder;
      const chunks: BlobPart[] = [];
      recorder.ondataavailable = (event) => {
        if (event.data.size) chunks.push(event.data);
      };
      recorder.onerror = () =>
        setActionError(
          "Nagrywanie nie powiodło się. Sprawdź dostęp do mikrofonu.",
        );
      recorder.onstop = async () => {
        setRecording(false);
        recordTimerRef.current = null;
        stream.getTracks().forEach((track) => track.stop());
        streamRef.current = null;
        try {
          const file = await decodeRecording(
            new Blob(chunks, { type: recorder.mimeType }),
          );
          const sample = await saveSeedVCSample(file);
          addSample(file, sample.id, sample.filename);
        } catch {
          setActionError(
            "Nie udało się zapisać próbki. Spróbuj ponownie albo sprawdź format i czas nagrania (1–30 s).",
          );
        }
      };
      recorder.start();
      setRecording(true);
      recordTimerRef.current = window.setTimeout(
        () => recorder.stop(),
        RECORDING_LIMIT_MS,
      );
    } catch {
      setActionError(
        "Brak dostępu do mikrofonu. Zezwól przeglądarce na nagrywanie albo wybierz plik audio.",
      );
    }
  };

  const stopRecording = () => {
    if (recordTimerRef.current !== null)
      window.clearTimeout(recordTimerRef.current);
    recordTimerRef.current = null;
    if (recorderRef.current?.state === "recording") recorderRef.current.stop();
    setRecording(false);
  };

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setActionError(null);
    setPlayAnswer(false);
    setResult(null);
    setGenerating(true);
    try {
      const generated = await generateSpeech(text, selectedSample);
      setResult(generated);
      setModelStatus((await getModelStatus()).data);
    } catch (error) {
      setActionError(
        error instanceof Error ? error.message : "Synteza nie powiodła się.",
      );
      void getModelStatus()
        .then(({ data }) => setModelStatus(data))
        .catch(() => undefined);
    } finally {
      setGenerating(false);
    }
  };

  const submitConversion = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!sourceAudio || !selectedSeedSampleId) return;
    setActionError(null);
    setPlayAnswer(false);
    setResult(null);
    setConverting(true);
    try {
      const converted = await convertVoice(sourceAudio, selectedSeedSampleId);
      setResult(converted);
      setSeedStatus((await getSeedVCStatus()).data);
    } catch (error) {
      setActionError(
        error instanceof Error ? error.message : "Konwersja nie powiodła się.",
      );
      void getSeedVCStatus()
        .then(({ data }) => setSeedStatus(data))
        .catch(() => undefined);
      void getModelStatus()
        .then(({ data }) => setModelStatus(data))
        .catch(() => undefined);
    } finally {
      setConverting(false);
    }
  };

  const submitAgent = async () => {
    const question = text.trim();
    if (!question || asking || generating) return;

    setActionError(null);
    setAnswer("");
    setResult(null);
    setPlayAnswer(false);
    setAsking(true);

    try {
      const response = await askAgent(question);
      setAnswer(response.answer);

      if (response.answer.length > MAX_TEXT_LENGTH) {
        setActionError("Odpowiedź jest za długa do syntezy mowy.");
        return;
      }

      const generated = await generateSpeech(response.answer, selectedSample);
      setPlayAnswer(true);
      setResult(generated);
    } catch (error) {
      setActionError(
        error instanceof Error ? error.message : "Wystąpił błąd agenta.",
      );
    } finally {
      setAsking(false);
      void getModelStatus()
        .then(({ data }) => setModelStatus(data))
        .catch(() => undefined);
    }
  };

  const activeStatus = mode === "tts" ? modelStatus : seedStatus;
  const statusLabel = apiError
    ? "API NIEDOSTĘPNE"
    : activeStatus?.state === "ready"
      ? "MODEL GOTOWY"
      : activeStatus?.state === "generating" ||
          activeStatus?.state === "converting" ||
          generating ||
          converting
        ? mode === "tts"
          ? "GENEROWANIE"
          : "KONWERSJA"
        : activeStatus?.state === "inactive"
          ? "SILNIK NIEZAŁADOWANY"
          : activeStatus?.state === "error"
            ? "BŁĄD MODELU"
            : "ŁADOWANIE MODELU";
  const statusClass =
    apiError || activeStatus?.state === "error"
      ? "state-error"
      : activeStatus?.state === "ready"
        ? "state-ready"
        : "state-waiting";
  const canGenerate =
    modelStatus?.state === "ready" && !generating && text.trim().length > 0;
  const canConvert =
    seedStatus?.state === "ready" &&
    Boolean(sourceAudio && selectedSeedSampleId) &&
    !converting &&
    !switchingEngine;

  return (
    <main className="app-shell">
      <header className="topbar">
        <a
          className="brand"
          href="#home"
          aria-label="Voice Studio — strona główna"
        >
          <span className="brand-mark" aria-hidden="true">
            <span />
            <span />
            <span />
            <span />
            <span />
          </span>
          <span>
            voice<span className="brand-light">studio</span>
          </span>
        </a>
        <div className="local-indicator">
          <span className="status-dot" /> Przetwarzanie lokalne
        </div>
      </header>

      <section className="intro" aria-labelledby="page-title">
        <p className="eyebrow">
          PRACOWNIA AUDIO <span>·</span> 01
        </p>
        <h1 id="page-title">
          Głos, który
          <br />
          <em>opowiada.</em>
        </h1>
        <p className="intro-copy">
          Syntezuj polską mowę lokalnie, korzystając z VoxCPM2.
          <br className="desktop-break" /> Dodaj próbkę głosu, aby zachować jej
          brzmienie.
        </p>
      </section>

      <section className="workspace" aria-label="Studio głosu">
        <div className="mode-tabs" role="tablist" aria-label="Tryb pracy">
          <button
            type="button"
            role="tab"
            aria-selected={mode === "tts"}
            className={`tab ${mode === "tts" ? "active" : ""}`}
            onClick={() => selectMode("tts")}
          >
            <span className="tab-index">01</span> Tekst na mowę{" "}
            <span className="tab-tag">VOXCPM2</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "seedvc"}
            className={`tab ${mode === "seedvc" ? "active" : ""}`}
            onClick={() => selectMode("seedvc")}
          >
            <span className="tab-index">02</span> Konwersja głosu{" "}
            <span className="tab-tag">SEED-VC</span>
          </button>
        </div>

        {mode === "tts" ? (
          <div
            className="work-card"
            role="tabpanel"
            aria-labelledby="tts-heading"
          >
            <div className="card-heading">
              <div>
                <p className="eyebrow">
                  SYNTEZA MOWY <span>·</span> POLSKI
                </p>
                <h2 id="tts-heading">Co ma powiedzieć Twój głos?</h2>
              </div>
              <span className={`model-badge ${statusClass}`}>
                <span className="badge-dot" />
                {statusLabel}
              </span>
            </div>

            <form className="form-grid" onSubmit={submit}>
              <label className="field-label" htmlFor="speech-text">
                TEKST DO ODCZYTANIA{" "}
                <span>
                  {text.length} / {MAX_TEXT_LENGTH}
                </span>
              </label>
              <textarea
                id="speech-text"
                className="text-input"
                maxLength={MAX_TEXT_LENGTH}
                value={text}
                onChange={(event) => setText(event.target.value)}
                placeholder="Wpisz lub wklej tekst, który chcesz zamienić w mowę…"
                required
              />
              <div className="field-row">
                <div className="field-group">
                  <label className="field-label" htmlFor="tts-voice">
                    PRÓBKA GŁOSU
                  </label>
                  <select
                    id="tts-voice"
                    value={selectedSampleId}
                    onChange={(event) =>
                      setSelectedSampleId(event.target.value)
                    }
                  >
                    <option value="">Bez próbki — losowy głos</option>
                    {samples.map((sample) => (
                      <option key={sample.id} value={sample.id}>
                        {sample.name}
                      </option>
                    ))}
                  </select>
                  <small>
                    Próbka jest zapisana lokalnie w inputs/voices i wysyłana
                    tylko do API.
                  </small>
                </div>
                <div className="field-group">
                  <span className="field-label">
                    DODAJ PRÓBKĘ DO inputs/voices
                  </span>
                  <label className="upload-box" htmlFor="reference-audio">
                    <span className="upload-icon" aria-hidden="true">
                      ↑
                    </span>
                    <span>
                      <strong>Wybierz plik lub nagraj głos</strong>
                      <small>
                        WAV, FLAC, MP3, M4A, OPUS lub OGG · do 12 MB
                      </small>
                    </span>
                    <span className="upload-arrow">↗</span>
                  </label>
                  <input
                    id="reference-audio"
                    className="visually-hidden"
                    type="file"
                    accept=".wav,.flac,.mp3,.m4a,.opus,.ogg,audio/wav,audio/flac,audio/mpeg,audio/mp4,audio/ogg,audio/opus"
                    onChange={handleUpload}
                  />
                  {recordingSupported ? (
                    <button
                      className="record-button"
                      type="button"
                      onClick={recording ? stopRecording : startRecording}
                    >
                      <span
                        className={
                          recording ? "record-dot recording" : "record-dot"
                        }
                      />
                      {recording ? "Zakończ nagranie" : "Nagraj przez mikrofon"}
                      <span className="soon">
                        {recording ? "STOP" : "DO 30 S"}
                      </span>
                    </button>
                  ) : (
                    <small>
                      Mikrofon wymaga bezpiecznego kontekstu i obsługi
                      MediaRecorder.
                    </small>
                  )}
                </div>
              </div>
              <div className="form-actions">
                <span className="hint" aria-live="polite">
                  {apiError ||
                    modelStatus?.message ||
                    "Łączenie z lokalnym API…"}
                </span>
                <button
                  className="secondary-button"
                  type="button"
                  disabled={!canGenerate || asking}
                  onClick={() => void submitAgent()}
                >
                  {asking ? "Przetwarzanie…" : "Zapytaj AI i odczytaj"}
                </button>
                <button
                  className="primary-button"
                  type="submit"
                  disabled={!canGenerate || asking}
                >
                  {generating ? "Generowanie…" : "Generuj mowę"}{" "}
                  <span aria-hidden="true">↗</span>
                </button>
              </div>
            </form>
          </div>
        ) : (
          <div
            className="work-card"
            role="tabpanel"
            aria-labelledby="seedvc-heading"
          >
            <div className="card-heading">
              <div>
                <p className="eyebrow">
                  KONWERSJA GŁOSU <span>·</span> SEED-VC
                </p>
                <h2 id="seedvc-heading">Zachowaj wypowiedź, zmień barwę.</h2>
              </div>
              <span className={`model-badge ${statusClass}`}>
                <span className="badge-dot" />
                {statusLabel}
              </span>
            </div>

            <form
              className="form-grid conversion-form"
              onSubmit={submitConversion}
            >
              <div className="field-group">
                <label className="field-label" htmlFor="seed-source">
                  NAGRANIE ŹRÓDŁOWE <span>AUDIO · 1–30 S · DO 40 MB</span>
                </label>
                <label className="upload-box" htmlFor="seed-source">
                  <span className="upload-icon" aria-hidden="true">
                    ↑
                  </span>
                  <span>
                    <strong>
                      {sourceAudio?.name ?? "Wybierz nagranie do konwersji"}
                    </strong>
                    <small>
                      WAV, FLAC, MP3, M4A, OPUS lub OGG; Seed-VC sam miksuje
                      kanały i przeskalowuje audio.
                    </small>
                  </span>
                  <span className="upload-arrow">↗</span>
                </label>
                <input
                  id="seed-source"
                  className="visually-hidden"
                  type="file"
                  accept=".wav,.flac,.mp3,.m4a,.opus,.ogg,audio/wav,audio/flac,audio/mpeg,audio/mp4,audio/ogg,audio/opus"
                  onChange={handleSourceUpload}
                />
              </div>
              <div className="field-row">
                <div className="field-group">
                  <label className="field-label" htmlFor="seed-target">
                    GŁOS DOCELOWY <span>AUDIO · 1–30 S</span>
                  </label>
                  <select
                    id="seed-target"
                    value={selectedSeedSampleId}
                    onChange={(event) =>
                      setSelectedSampleId(event.target.value)
                    }
                  >
                    <option value="">Wybierz próbkę głosu</option>
                    {seedSamples.map((sample) => (
                      <option key={sample.id} value={sample.id}>
                        {sample.name}
                      </option>
                    ))}
                  </select>
                  <small>
                    Wspólna biblioteka próbek tej karty. Źródło zachowuje treść
                    i wykonanie wypowiedzi.
                  </small>
                </div>
                <div className="field-group">
                  <span className="field-label">
                    DODAJ PRÓBKĘ DO inputs/voices
                  </span>
                  <label className="upload-box" htmlFor="seed-target-upload">
                    <span className="upload-icon" aria-hidden="true">
                      ↑
                    </span>
                    <span>
                      <strong>Wybierz plik lub nagraj mikrofonem</strong>
                      <small>WAV, FLAC, MP3, M4A, OPUS lub OGG · 1–30 s</small>
                    </span>
                    <span className="upload-arrow">↗</span>
                  </label>
                  <input
                    id="seed-target-upload"
                    className="visually-hidden"
                    type="file"
                    accept=".wav,.flac,.mp3,.m4a,.opus,.ogg,audio/wav,audio/flac,audio/mpeg,audio/mp4,audio/ogg,audio/opus"
                    onChange={handleSeedTargetUpload}
                  />
                  {recordingSupported && (
                    <button
                      className="record-button"
                      type="button"
                      onClick={recording ? stopRecording : startRecording}
                    >
                      <span
                        className={
                          recording ? "record-dot recording" : "record-dot"
                        }
                      />
                      {recording ? "Zakończ nagranie" : "Nagraj przez mikrofon"}
                      <span className="soon">
                        {recording ? "STOP" : "DO 30 S"}
                      </span>
                    </button>
                  )}
                </div>
              </div>
              <div className="seed-engine-row">
                <span className="hint" aria-live="polite">
                  {apiError ||
                    seedStatus?.message ||
                    "Sprawdzam lokalny status Seed-VC…"}
                </span>
                <button
                  className="secondary-button"
                  type="button"
                  onClick={prepareSeedVC}
                  disabled={switchingEngine || seedStatus?.state === "ready"}
                >
                  {switchingEngine && mode === "seedvc"
                    ? "Przygotowuję…"
                    : seedStatus?.state === "ready"
                      ? "Seed-VC gotowy"
                      : "Przygotuj Seed-VC"}
                </button>
              </div>
              <div className="form-actions conversion-actions">
                <span className="hint">
                  Konwersja nie wymaga transkrypcji ani tekstu.
                </span>
                <button
                  className="primary-button"
                  type="submit"
                  disabled={!canConvert || switchingEngine}
                >
                  {converting ? "Konwertowanie…" : "Konwertuj głos"}{" "}
                  <span aria-hidden="true">↗</span>
                </button>
              </div>
            </form>
          </div>
        )}

        <section className="result-card" aria-labelledby="result-heading">
          <div className="result-icon" aria-hidden="true">
            ↗
          </div>
          <div className="result-copy">
            <div className="result-title-row">
              <h2 id="result-heading">Status i wynik</h2>
              <span className={`result-state ${statusClass}`}>
                {statusLabel}
              </span>
            </div>
            <p aria-live="polite">
              {actionError ||
                (result
                  ? `${result.filename} · ${result.sample_rate.toLocaleString("pl-PL")} Hz`
                  : apiError ||
                    activeStatus?.message ||
                    "Łączenie z lokalnym API…")}
            </p>
            {result && (
              <div className="audio-result">
                <audio
                  key={result.id}
                  controls
                  autoPlay={playAnswer}
                  src={resultUrl(result.audio_url)}
                >
                  Twoja przeglądarka nie obsługuje odtwarzania audio.
                </audio>
                <a
                  className="download-link"
                  href={resultUrl(result.download_url)}
                  download={result.filename}
                >
                  Pobierz WAV <span aria-hidden="true">↓</span>
                </a>
              </div>
            )}
          </div>
          <div className="waveform" aria-hidden="true">
            {Array.from({ length: 19 }, (_, i) => (
              <span
                key={i}
                style={
                  {
                    "--bar": `${12 + ((i * 17 + 13) % 29)}px`,
                  } as React.CSSProperties
                }
              />
            ))}
          </div>
        </section>
      </section>

      <footer>
        <span>
          VOICE STUDIO <span className="footer-sep">/</span> VOXCPM2
        </span>
        <span>Tekst, próbki i wyniki są przetwarzane lokalnie.</span>
      </footer>
    </main>
  );
}

export default App;
