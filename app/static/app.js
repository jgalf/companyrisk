const form = document.querySelector("#search-form");
const message = document.querySelector("#message");
const matches = document.querySelector("#matches");
const matchList = document.querySelector("#match-list");
const report = document.querySelector("#report");
const sections = document.querySelector("#sections");
let generation = 0;

async function getJSON(url) {
  const response = await fetch(url);
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Invalid request.");
  return data;
}

function showCompany(number) {
  const current = ++generation;
  matches.hidden = true;
  report.hidden = false;
  message.textContent = "";
  document.querySelector("#report-title").textContent = `Company ${number}`;
  sections.replaceChildren();

  const sources = [
    ["profile", "Companies House: profile"],
    ["officers", "Companies House: officers"],
    ["filing-history", "Companies House: filing history"],
    ["adverse-media", "Adverse media: SIMULATED"],
  ];
  for (const [section, title] of sources) {
    const card = document.createElement("article");
    const heading = document.createElement("h3");
    const status = document.createElement("p");
    const content = document.createElement("pre");
    heading.textContent = title;
    status.textContent = "Loading…";
    card.append(heading, status, content);
    sections.append(card);
    getJSON(`/api/company/${encodeURIComponent(number)}/${section}`)
      .then(data => {
        if (generation !== current) return;
        status.textContent = section === "adverse-media"
          ? "Simulated data only — no real search performed."
          : "Loaded. Lists show the first 10 results where applicable.";
        content.textContent = JSON.stringify(data, null, 2);
      })
      .catch(error => {
        if (generation !== current) return;
        status.textContent = `Unavailable: ${error.message}`;
      });
  }
  const link = document.createElement("a");
  link.href = `https://find-and-update.company-information.service.gov.uk/company/${encodeURIComponent(number)}`;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.textContent = "View official Companies House record";
  document.querySelector("#report-title").append(" ", link);
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  const current = ++generation;
  const query = document.querySelector("#query").value.trim();
  matches.hidden = true;
  report.hidden = true;
  message.textContent = "";
  if (!query) {
    message.textContent = "Enter a company name or registration number.";
    return;
  }
  if (document.querySelector("#search-type").value === "number") {
    if (!/^[a-z0-9]{1,12}$/i.test(query)) {
      message.textContent = "Enter a valid registration number using letters and digits.";
      return;
    }
    showCompany(query.toUpperCase());
    return;
  }
  message.textContent = "Searching Companies House…";
  try {
    const data = await getJSON(`/api/search?q=${encodeURIComponent(query)}`);
    if (generation !== current) return;
    const items = data.items || [];
    matchList.replaceChildren();
    if (!items.length) {
      message.textContent = "No matches found. Try a different name or a registration number.";
      return;
    }
    for (const item of items) {
      if (!item.company_number) continue;
      const li = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = `${item.title || "Unnamed company"} — ${item.company_number} — ${item.company_status || "status unknown"} — ${item.address_snippet || "address unavailable"}`;
      button.addEventListener("click", () => showCompany(item.company_number));
      li.append(button);
      matchList.append(li);
    }
    if (!matchList.childElementCount) {
      message.textContent = "No usable matches found. Try a registration number.";
      return;
    }
    message.textContent = "Showing up to 10 matches; select one to continue.";
    matches.hidden = false;
  } catch (error) {
    if (generation === current) message.textContent = `Search unavailable: ${error.message}`;
  }
});
