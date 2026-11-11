/** Customer-owned LLM settings. Secrets are held by the backend OS vault. */
export function createByokController({ document: doc, client, onSaved = () => {} }) {
  const input = id => doc.getElementById(id);
  let busy = false;
  function status(message) { input("byokStatus").textContent = message; }
  function controls(disabled) {
    for (const id of ["byokSave", "byokTest", "byokDelete", "byokProvider", "byokModel", "byokKey"]) {
      input(id).disabled = disabled;
    }
  }
  async function load() {
    const response = await client.get("/settings/llm");
    if (!response.ok) throw new Error("Could not load LLM settings / تعذر تحميل الإعدادات");
    const settings = response.data;
    input("byokProvider").value = settings.provider;
    input("byokModel").value = settings.model || "";
    input("byokKey").value = "";
    status(settings.api_key_configured ? "API key saved / المفتاح محفوظ" : "Enter your API key / أدخل مفتاحك");
    onSaved(settings);
  }
  function payload() {
    const values = {provider: input("byokProvider").value, model: input("byokModel").value.trim()};
    const key = input("byokKey").value.trim();
    if (key) values.api_key = key;
    return values;
  }
  async function action(kind) {
    if (busy) return;
    busy = true; controls(true);
    try {
      const data = kind === "delete" ? {api_key: ""} : payload();
      const response = await client.post(kind === "test" ? "/llm/test" : "/settings/llm", data);
      if (!response.ok || !response.data?.success) {
        throw new Error(response.data?.error || "Request failed / فشلت العملية");
      }
      if (kind !== "test") await load();
      status(kind === "test" ? "Connection succeeded; testing may incur API usage / نجح الاتصال" :
             kind === "delete" ? "API key deleted / حُذف المفتاح" : "Settings saved / حُفظت الإعدادات");
    } catch (error) {
      status(error.message || "Request failed / فشلت العملية");
    } finally { busy = false; controls(false); }
  }
  function bind() {
    for (const [id, kind] of [["byokSave", "save"], ["byokTest", "test"], ["byokDelete", "delete"]]) {
      input(id).addEventListener("click", () => action(kind));
    }
    input("byokProvider").addEventListener("change", () => {
      input("byokKey").value = "";
      input("byokModel").value = input("byokProvider").value === "openrouter" ? "qwen/qwen3.8-flash" : "";
      status("Enter this provider's model and key, then save / أدخل بيانات المزوّد واحفظها");
    });
  }
  return {bind, load, action};
}
