import { useEffect, useState } from "react";
import type { AiProvider, AiProtocol, AiSettingsPublic } from "../../types";
import { Field, Select } from "../../components/ui";
import { api } from "../../lib/api";

const MASK = "sk-••••••••••••";

const PROVIDER_BASE: Record<AiProvider, string> = {
  openai: "https://api.openai.com",
  anthropic: "https://api.anthropic.com",
  custom: "",
};

function isMasked(value: string): boolean {
  return !value || value.includes("••••");
}

export function AiVisualSettings({
  onStatus,
}: {
  onStatus: (s: { hasKey: boolean; enabled: boolean }) => void;
}) {
  const [provider, setProvider] = useState<AiProvider>("openai");
  const [baseUrl, setBaseUrl] = useState(PROVIDER_BASE.openai);
  const [protocol, setProtocol] = useState<AiProtocol>("auto");
  const [model, setModel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [hasKey, setHasKey] = useState(false);
  const [keyDirty, setKeyDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [testMsg, setTestMsg] = useState<string | null>(null);
  const [testOk, setTestOk] = useState<boolean | null>(null);

  const apply = (s: AiSettingsPublic) => {
    setProvider(s.provider);
    setBaseUrl(s.baseUrl);
    setProtocol(s.protocol);
    setModel(s.model);
    setHasKey(s.hasKey);
    setApiKey(s.hasKey ? s.apiKeyMasked || MASK : "");
    setKeyDirty(false);
    onStatus({ hasKey: s.hasKey, enabled: s.enabled });
  };

  useEffect(() => {
    api.aiSettings().then(apply).catch(() => onStatus({ hasKey: false, enabled: false }));
  }, []);

  const keyPayload = (): string | undefined => {
    if (!keyDirty) return undefined;
    if (isMasked(apiKey)) return undefined;
    return apiKey.trim();
  };

  const persist = async (extra: Partial<AiSettingsPublic> = {}) => {
    const patch: Partial<AiSettingsPublic> & { apiKey?: string } = {
      provider,
      baseUrl,
      protocol,
      model,
      ...extra,
    };
    const key = keyPayload();
    if (key !== undefined) patch.apiKey = key;
    const next = await api.saveAiSettings(patch);
    apply(next);
    return next;
  };

  const onProvider = (v: AiProvider) => {
    const nextBase = !baseUrl || Object.values(PROVIDER_BASE).includes(baseUrl)
      ? PROVIDER_BASE[v]
      : baseUrl;
    setProvider(v);
    setBaseUrl(nextBase);
    void persist({ provider: v, baseUrl: nextBase }).catch(() => undefined);
  };

  const test = async () => {
    setBusy(true);
    setTestMsg(null);
    setTestOk(null);
    try {
      const key = keyPayload();
      const result = await api.testAi({
        provider,
        baseUrl,
        protocol,
        model,
        ...(key !== undefined ? { apiKey: key } : {}),
      });
      setTestOk(true);
      setTestMsg(result.message);
      await persist();
    } catch (e) {
      setTestOk(false);
      setTestMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <details className="rounded-sm border border-line bg-canvas/40 px-2.5 py-2">
      <summary className="cursor-pointer text-[12px] font-medium text-ink-2">Advanced: AI credentials</summary>
      <p className="mt-2 text-[12px] leading-snug text-ink-3">Optional provider credentials for refining visual search terms. These settings stay on this machine.</p>
      <div className="mt-3 flex flex-col gap-2.5">
        <Field label="AI provider" htmlFor="ai-provider">
          <Select id="ai-provider" value={provider} onChange={(v) => onProvider(v as AiProvider)}>
            <option value="openai">OpenAI</option>
            <option value="anthropic">Anthropic</option>
            <option value="custom">Custom</option>
          </Select>
        </Field>
        <Field label="API base URL" htmlFor="ai-base" hint="Host only, or a versioned root such as …/v1 or …/v4. Do not add /chat/completions yourself unless the field already includes it.">
          <input
            id="ai-base"
            className="qvs-input"
            value={baseUrl}
            onChange={(e) => setBaseUrl(e.target.value)}
            onBlur={() => void persist().catch(() => undefined)}
            placeholder="https://api.openai.com"
            autoComplete="off"
          />
        </Field>
        <Field label="API protocol" htmlFor="ai-protocol">
          <Select
            id="ai-protocol"
            value={protocol}
            onChange={(v) => {
              const next = v as AiProtocol;
              setProtocol(next);
              void persist({ protocol: next }).catch(() => undefined);
            }}
          >
            <option value="auto">Auto</option>
            <option value="openai_responses">OpenAI Responses</option>
            <option value="openai_chat">OpenAI Chat Completions</option>
            <option value="anthropic_messages">Anthropic Messages</option>
          </Select>
        </Field>
        <Field label="Model" htmlFor="ai-model" hint="Use the exact model id from your provider. Nothing is hardcoded.">
          <input
            id="ai-model"
            className="qvs-input"
            value={model}
            onChange={(e) => setModel(e.target.value)}
            onBlur={() => void persist().catch(() => undefined)}
            placeholder="Model name"
            autoComplete="off"
          />
        </Field>
        <Field label="API key" htmlFor="ai-key" hint="Stored only on this machine. Sent only to the base URL you set.">
          <input
            id="ai-key"
            type="password"
            className="qvs-input font-mono"
            value={apiKey}
            placeholder={hasKey ? MASK : "Paste key"}
            autoComplete="off"
            onFocus={() => {
              if (!keyDirty && isMasked(apiKey)) {
                setApiKey("");
                setKeyDirty(true);
              }
            }}
            onChange={(e) => {
              setApiKey(e.target.value);
              setKeyDirty(true);
            }}
            onBlur={() => {
              if (!keyDirty) return;
              if (!apiKey.trim() && hasKey) {
                setApiKey(MASK);
                setKeyDirty(false);
                return;
              }
              void persist().catch(() => undefined);
            }}
          />
        </Field>
        <div className="flex items-center gap-2">
          <button type="button" className="qvs-btn qvs-btn-ghost px-3" disabled={busy} onClick={() => void test()}>
            {busy ? "Testing…" : "Test Connection"}
          </button>
          {testMsg ? (
            <p className={`text-[12px] ${testOk ? "text-ink-2" : "text-danger"}`} role="status">
              {testMsg}
            </p>
          ) : null}
        </div>
      </div>
    </details>
  );
}
