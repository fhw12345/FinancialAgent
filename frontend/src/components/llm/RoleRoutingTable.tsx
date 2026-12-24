import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  decodeTarget,
  encodeTarget,
  extractLLMError,
  testLLMConnection,
  updateLLMRouting,
  type LLMStatus,
  type ModelDescriptor,
  type ModelTarget,
  type ReasoningEffort,
} from "../../services/llm";
import ModelOptions from "./ModelOptions";
import {
  ROLE_GROUPS,
  parseEffort,
  type RoleDraftItem,
} from "./roleRoutingConfig";

type Props = {
  status: LLMStatus;
  onStatus: (next: LLMStatus) => void;
};

export default function RoleRoutingTable({ status, onStatus }: Props) {
  const { i18n } = useTranslation();
  const zh = i18n.language.startsWith("zh");
  const [defaultDraft, setDefaultDraft] = useState<string>(() =>
    encodeTarget(status.default_target),
  );
  const [defaultEffort, setDefaultEffort] = useState<ReasoningEffort | "">(
    () => status.default_target?.reasoning_effort ?? "",
  );
  const [roleDraft, setRoleDraft] = useState<Map<string, RoleDraftItem>>(
    () =>
      new Map(
        Object.entries(status.role_overrides).map(([role, target]) => [
          role,
          {
            encoded: encodeTarget(target),
            effort: target.reasoning_effort ?? "",
          },
        ]),
      ),
  );
  const [fallbackDraft, setFallbackDraft] = useState<Map<string, string>>(
    () =>
      new Map(
        Object.entries(status.role_fallbacks ?? {})
          .filter(([, list]) => list.length > 0)
          .map(([role, list]) => [role, encodeTarget(list[0])]),
      ),
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tested, setTested] = useState<string | null>(null);

  const groupedModels = useMemo(() => {
    const map = new Map<string, { label: string; models: ModelDescriptor[] }>();
    for (const p of status.providers) {
      if (p.connected && p.models.length > 0) {
        map.set(p.id, { label: p.label, models: p.models });
      }
    }
    return map;
  }, [status.providers]);

  const modelByKey = useMemo(() => {
    const map = new Map<string, ModelDescriptor>();
    for (const m of status.available_models) {
      map.set(encodeTarget({ provider: m.provider, model: m.id }), m);
    }
    return map;
  }, [status.available_models]);

  const roleLabels = useMemo(
    () => new Map(status.roles.map((r) => [r.id, r.label])),
    [status.roles],
  );

  const savedRoleEntries = useMemo(
    () =>
      Object.entries(status.role_overrides)
        .map(([r, t]): [string, string, string] => [
          r,
          encodeTarget(t),
          t.reasoning_effort ?? "",
        ])
        .sort(([a], [b]) => a.localeCompare(b)),
    [status.role_overrides],
  );

  const currentRoleEntries = useMemo(
    () =>
      Array.from(roleDraft.entries())
        .map(([r, item]): [string, string, string] => [
          r,
          item.encoded,
          item.effort,
        ])
        .sort(([a], [b]) => a.localeCompare(b)),
    [roleDraft],
  );

  const savedFallbackEntries = useMemo(
    () =>
      Object.entries(status.role_fallbacks ?? {})
        .filter(([, list]) => list.length > 0)
        .map(([r, list]): [string, string] => [r, encodeTarget(list[0])])
        .sort(([a], [b]) => a.localeCompare(b)),
    [status.role_fallbacks],
  );

  const currentFallbackEntries = useMemo(
    () =>
      Array.from(fallbackDraft.entries())
        .filter(([, v]) => Boolean(v))
        .sort(([a], [b]) => a.localeCompare(b)),
    [fallbackDraft],
  );

  const dirty =
    defaultDraft !== encodeTarget(status.default_target) ||
    defaultEffort !== (status.default_target?.reasoning_effort ?? "") ||
    JSON.stringify(currentRoleEntries) !== JSON.stringify(savedRoleEntries) ||
    JSON.stringify(currentFallbackEntries) !==
      JSON.stringify(savedFallbackEntries);

  const handleSave = async () => {
    setBusy(true);
    setError(null);
    setTested(null);
    try {
      const baseDefault = decodeTarget(defaultDraft);
      const defaultTarget: ModelTarget | null = baseDefault
        ? { ...baseDefault, reasoning_effort: defaultEffort || null }
        : null;
      const overrideEntries: Array<[string, ModelTarget]> = [];
      for (const [role, item] of roleDraft.entries()) {
        const parsed = decodeTarget(item.encoded);
        if (parsed) {
          overrideEntries.push([
            role,
            { ...parsed, reasoning_effort: item.effort || null },
          ]);
        }
      }
      const fallbackEntries: Array<[string, ModelTarget[]]> = [];
      for (const [role, encoded] of fallbackDraft.entries()) {
        const parsed = decodeTarget(encoded);
        if (parsed) {
          fallbackEntries.push([role, [parsed]]);
        }
      }
      const fallbacksChanged =
        JSON.stringify(currentFallbackEntries) !==
        JSON.stringify(savedFallbackEntries);
      const next = await updateLLMRouting({
        default_target: defaultTarget,
        role_overrides: Object.fromEntries(overrideEntries),
        ...(fallbacksChanged
          ? { role_fallbacks: Object.fromEntries(fallbackEntries) }
          : {}),
        expected_revision: status.routing_revision,
      });
      onStatus(next);
    } catch (err) {
      setError(extractLLMError(err));
    } finally {
      setBusy(false);
    }
  };

  const handleTestRole = async (role: string) => {
    setBusy(true);
    setError(null);
    setTested(null);
    try {
      const res = await testLLMConnection({ role });
      const effortTag = res.reasoning_effort
        ? ` · effort=${res.reasoning_effort}`
        : "";
      setTested(
        `${role} → ${res.provider} / ${res.model} (${res.protocol}${effortTag})`,
      );
    } catch (err) {
      setError(extractLLMError(err));
    } finally {
      setBusy(false);
    }
  };

  const defaultEfforts = modelByKey.get(defaultDraft)?.reasoning_efforts ?? [];

  return (
    <section
      className="space-y-5 rounded-xl border border-gray-200 bg-white p-5 shadow-sm"
      data-testid="llm-role-routing"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-lg font-semibold text-gray-900">
            {zh ? "默认模型与角色模型分配" : "Default Model & Role Routing"} · v
            {status.routing_revision}
          </h2>
          <p className="text-sm text-gray-600">
            {zh
              ? "可自由跨厂商为每个角色分配已连接 Provider 下的模型与推理强度（Effort）；保存后仅影响新运行，进行中的工具循环保持原绑定。"
              : "Assign any connected provider's model and reasoning effort to each role. Saved changes apply to new runs only; active tool loops keep their binding."}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              setRoleDraft(new Map());
              setFallbackDraft(new Map());
              setTested(null);
            }}
            data-testid="llm-clear-overrides"
            className="rounded-lg border border-gray-300 px-3 py-1.5 text-xs font-medium text-gray-800 disabled:opacity-50"
          >
            {zh ? "全部恢复继承默认" : "Reset overrides to default"}
          </button>
          <button
            type="button"
            disabled={busy || !dirty}
            onClick={() => void handleSave()}
            data-testid="llm-save-routing"
            className="rounded-lg bg-blue-700 px-4 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
          >
            {zh ? "保存模型分配" : "Save routing"}
          </button>
        </div>
      </div>

      {/* Global Default Target */}
      <div className="rounded-lg border border-blue-100 bg-blue-50/50 p-4">
        <label
          htmlFor="llm-default-target"
          className="block text-sm font-medium text-gray-900"
        >
          {zh
            ? "全局默认模型（未单独覆盖的角色均使用此模型与 Effort）"
            : "Global Default Model & Effort"}
        </label>
        <div className="mt-2 flex flex-col gap-2 sm:flex-row sm:items-center">
          <select
            id="llm-default-target"
            data-testid="llm-default-select"
            value={defaultDraft}
            disabled={busy}
            onChange={(e) => {
              const val = e.target.value;
              setDefaultDraft(val);
              const nextEfforts = modelByKey.get(val)?.reasoning_efforts ?? [];
              if (defaultEffort && !nextEfforts.includes(defaultEffort)) {
                setDefaultEffort("");
              }
              setTested(null);
            }}
            className="w-full rounded-lg border border-gray-300 bg-white p-2 text-sm text-gray-900"
          >
            <option value="">
              {zh ? "请选择全局默认模型" : "Select a default model"}
            </option>
            <ModelOptions
              selectedValue={defaultDraft}
              modelByKey={modelByKey}
              groupedModels={groupedModels}
              zh={zh}
            />
          </select>
          <select
            aria-label={zh ? "默认推理强度" : "Default reasoning effort"}
            data-testid="llm-default-effort"
            value={defaultEffort}
            disabled={busy || defaultEfforts.length === 0}
            onChange={(e) => {
              setDefaultEffort(parseEffort(e.target.value));
              setTested(null);
            }}
            className="w-full rounded-lg border border-gray-300 bg-white p-2 text-sm text-gray-900 sm:w-44 disabled:bg-gray-100 disabled:text-gray-400"
          >
            <option value="">
              {defaultEfforts.length > 0
                ? zh
                  ? "Effort: 模型默认"
                  : "Effort: default"
                : zh
                  ? "Effort: 不支持"
                  : "Effort: n/a"}
            </option>
            {defaultEfforts.map((level) => (
              <option key={level} value={level}>
                Effort: {level}
              </option>
            ))}
          </select>
          <button
            type="button"
            disabled={
              busy || dirty || !defaultDraft || !modelByKey.has(defaultDraft)
            }
            onClick={() => void handleTestRole("simple_chat")}
            data-testid="llm-test-default"
            className="shrink-0 rounded-lg border border-blue-300 bg-white px-3 py-2 text-xs font-medium text-blue-800 disabled:opacity-50"
          >
            {zh ? "测试默认连接" : "Test default"}
          </button>
        </div>
        {defaultDraft && !modelByKey.has(defaultDraft) && (
          <p className="mt-1.5 text-xs text-amber-800">
            {zh
              ? "当前默认模型对应的 Provider 已断开或模型不在目录中，请重新选择并保存。"
              : "The provider for this default model is disconnected or the model is unavailable."}
          </p>
        )}
      </div>

      {/* Role Groups */}
      <div className="space-y-5">
        {ROLE_GROUPS.map((group) => (
          <div key={group.id} className="space-y-2">
            <h3 className="border-b border-gray-100 pb-1 text-xs font-semibold uppercase tracking-wide text-gray-500">
              {zh ? group.zh : group.en}
            </h3>
            <div className="space-y-2.5">
              {group.roles.map((roleId) => {
                const draftItem = roleDraft.get(roleId);
                const selected = draftItem?.encoded ?? "";
                const selectedEffort = draftItem?.effort ?? "";
                const selectedFallback = fallbackDraft.get(roleId) ?? "";
                const effective = selected || defaultDraft;
                const invalid =
                  Boolean(effective) && !modelByKey.has(effective);
                const roleEfforts = selected
                  ? modelByKey.get(selected)?.reasoning_efforts ?? []
                  : [];

                return (
                  <div
                    key={roleId}
                    className="grid items-center gap-2 rounded-lg border border-gray-100 p-2.5 sm:grid-cols-[1.1fr_1.6fr_1.4fr_8.5rem_auto]"
                  >
                    <label
                      htmlFor={`llm-role-${roleId}`}
                      className="text-sm font-medium text-gray-800"
                    >
                      {roleLabels.get(roleId) ?? roleId}
                      <span className="block font-mono text-xs font-normal text-gray-500">
                        {roleId}
                      </span>
                    </label>
                    <div>
                      <select
                        id={`llm-role-${roleId}`}
                        data-testid={`llm-role-${roleId}`}
                        value={selected}
                        disabled={busy}
                        onChange={(e) => {
                          const val = e.target.value;
                          const nextEfforts =
                            modelByKey.get(val)?.reasoning_efforts ?? [];
                          setRoleDraft((prev) => {
                            const next = new Map(prev);
                            if (val) {
                              const prevEffort = prev.get(roleId)?.effort ?? "";
                              next.set(roleId, {
                                encoded: val,
                                effort: nextEfforts.includes(prevEffort)
                                  ? prevEffort
                                  : "",
                              });
                            } else {
                              next.delete(roleId);
                            }
                            return next;
                          });
                          setTested(null);
                        }}
                        className={`w-full rounded-lg border p-2 text-sm text-gray-900 ${
                          invalid
                            ? "border-amber-400 bg-amber-50"
                            : "border-gray-300 bg-white"
                        }`}
                      >
                        <option value="">
                          {zh ? "继承全局默认" : "Inherit default"} (
                          {defaultDraft || "—"}
                          {defaultEffort ? ` · ${defaultEffort}` : ""})
                        </option>
                        <ModelOptions
                          selectedValue={selected}
                          modelByKey={modelByKey}
                          groupedModels={groupedModels}
                          zh={zh}
                        />
                      </select>
                      {invalid && (
                        <p className="mt-1 text-xs text-amber-800">
                          {zh
                            ? "所选 Provider 未连接或模型不可用"
                            : "Selected provider disconnected or model unavailable"}
                        </p>
                      )}
                    </div>
                    <select
                      aria-label={`${roleId} fallback model`}
                      data-testid={`llm-fallback-${roleId}`}
                      value={selectedFallback}
                      disabled={busy}
                      onChange={(e) => {
                        const val = e.target.value;
                        setFallbackDraft((prev) => {
                          const next = new Map(prev);
                          if (val) {
                            next.set(roleId, val);
                          } else {
                            next.delete(roleId);
                          }
                          return next;
                        });
                        setTested(null);
                      }}
                      className="w-full rounded-lg border border-dashed border-slate-300 bg-slate-50/60 p-2 text-xs text-slate-800"
                    >
                      <option value="">
                        {zh ? "备用容灾：无（可选）" : "Fallback: None"}
                      </option>
                      <ModelOptions
                        selectedValue={selectedFallback}
                        modelByKey={modelByKey}
                        groupedModels={groupedModels}
                        zh={zh}
                      />
                    </select>
                    <select
                      aria-label={`${roleId} reasoning effort`}
                      data-testid={`llm-effort-${roleId}`}
                      value={selected ? selectedEffort : ""}
                      disabled={busy || !selected || roleEfforts.length === 0}
                      onChange={(e) => {
                        const effort = parseEffort(e.target.value);
                        setRoleDraft((prev) => {
                          const current = prev.get(roleId);
                          if (!current) return prev;
                          const next = new Map(prev);
                          next.set(roleId, { ...current, effort });
                          return next;
                        });
                        setTested(null);
                      }}
                      className="w-full rounded-lg border border-gray-300 bg-white p-2 text-xs text-gray-900 disabled:bg-gray-100 disabled:text-gray-400"
                    >
                      <option value="">
                        {!selected
                          ? zh
                            ? "继承默认"
                            : "Inherited"
                          : roleEfforts.length > 0
                            ? zh
                              ? "Effort: 默认"
                              : "Effort: default"
                            : zh
                              ? "Effort: 不支持"
                              : "Effort: n/a"}
                      </option>
                      {roleEfforts.map((level) => (
                        <option key={level} value={level}>
                          Effort: {level}
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      disabled={busy || dirty || !effective || invalid}
                      onClick={() => void handleTestRole(roleId)}
                      data-testid={`llm-test-role-${roleId}`}
                      className="rounded-lg border border-gray-300 px-2.5 py-2 text-xs font-medium text-gray-700 disabled:opacity-50"
                    >
                      {zh ? "测试" : "Test"}
                    </button>
                  </div>
                );
              })}
            </div>
          </div>
        ))}
      </div>

      {dirty && (
        <p className="text-xs font-medium text-amber-800">
          {zh
            ? "有未保存的模型分配改动；保存后才可测试角色。"
            : "Unsaved routing changes; save before testing roles."}
        </p>
      )}
      {error && (
        <p
          role="alert"
          className="text-sm text-red-700"
          data-testid="llm-routing-error"
        >
          {error}
        </p>
      )}
      {tested && (
        <p
          role="status"
          className="text-sm text-emerald-800"
          data-testid="llm-routing-test-result"
        >
          {tested}
        </p>
      )}
    </section>
  );
}
