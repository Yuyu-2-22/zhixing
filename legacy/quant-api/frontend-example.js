export async function calculate(kind, parameters = {}, demo = false) {
  const response = await fetch(`http://127.0.0.1:8765/api/quant/${kind}`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ parameters, demo })
  });
  const data = await response.json();
  if (!response.ok) throw data;
  return data;
}
// calculate("market-entry", {}, true)
// calculate("remittance", {}, true)
// Render status=blocked as a blocking warning; never treat it as approval.
