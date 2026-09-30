const KEY = "bis_tender_standards";

export function getTenderStandards(): string[] {
  if (typeof window === "undefined") return [];
  try {
    const parsed = JSON.parse(window.localStorage.getItem(KEY) || "[]");
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export function setTenderStandards(values: string[]) {
  if (typeof window === "undefined") return;
  const unique = Array.from(new Set(values));
  window.localStorage.setItem(KEY, JSON.stringify(unique));
  window.dispatchEvent(new Event("bis-tender-change"));
}

export function addTenderStandard(value: string) {
  setTenderStandards([...getTenderStandards(), value]);
}

export function removeTenderStandard(value: string) {
  setTenderStandards(getTenderStandards().filter((x) => x !== value));
}

export function clearTenderStandards() {
  setTenderStandards([]);
}
