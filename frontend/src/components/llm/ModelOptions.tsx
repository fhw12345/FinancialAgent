import { encodeTarget, type ModelDescriptor } from "../../services/llm";

type Props = {
  selectedValue: string;
  modelByKey: Map<string, ModelDescriptor>;
  groupedModels: Map<string, { label: string; models: ModelDescriptor[] }>;
  zh: boolean;
};

export default function ModelOptions({
  selectedValue,
  modelByKey,
  groupedModels,
  zh,
}: Props) {
  return (
    <>
      {selectedValue && !modelByKey.has(selectedValue) && (
        <option value={selectedValue}>
          {selectedValue} ({zh ? "当前不可用 / Provider 已断开" : "unavailable"})
        </option>
      )}
      {Array.from(groupedModels.entries()).map(([pid, group]) => (
        <optgroup key={pid} label={group.label}>
          {group.models.map((item) => {
            const val = encodeTarget({ provider: item.provider, model: item.id });
            return (
              <option key={val} value={val}>
                {item.name} ({item.id})
              </option>
            );
          })}
        </optgroup>
      ))}
    </>
  );
}
