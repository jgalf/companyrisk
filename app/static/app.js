const form = document.querySelector("#search-form");
const message = document.querySelector("#message");
const matches = document.querySelector("#matches");
const matchList = document.querySelector("#match-list");
const report = document.querySelector("#report");
let generation = 0;
let stream = null;
let seenSources = {};

async function getJSON(url) {
  const response = await fetch(url);
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Invalid request.");
  return data;
}

function node(tag, text, className) {
  const result = document.createElement(tag);
  result.textContent = text;
  if (className) result.className = className;
  return result;
}

function text(value) {
  return value === undefined || value === null || value === "" ? "Unknown" : String(value);
}

function statusIcon(symbol, isFailure = false) {
  const icon = node("span", symbol, isFailure ? "status-icon failed" : "status-icon");
  icon.setAttribute("aria-hidden", "true");
  return icon;
}

function appendSourceStatus(target, status) {
  if (status === "ok") {
    target.append(statusIcon("✓"), document.createTextNode(" Retrieved"));
  } else {
    target.append(document.createTextNode(status));
  }
}

function displayTimeline() {
  const target = document.querySelector("#filings");
  const filings = seenSources["filing-history"];
  const officers = seenSources.officers;
  const profile = seenSources.profile;
  const entries = [];
  if (profile?.data.date_of_creation) {
    entries.push([profile.data.date_of_creation, "Incorporation", "profile"]);
  }
  for (const item of filings?.data.items || []) {
    entries.push([item.date, `Filing: ${text(item.description || item.type)}`, "filing history"]);
  }
  for (const item of officers?.data.items || []) {
    if (item.appointed_on) entries.push([item.appointed_on, `Officer appointed: ${text(item.name)}`, "officers"]);
    if (item.resigned_on) entries.push([item.resigned_on, `Officer resigned: ${text(item.name)}`, "officers"]);
  }
  entries.sort((a, b) => text(b[0]).localeCompare(text(a[0])));
  target.replaceChildren(node("p", filings
    ? `Filing source ${filings.status}: ${filings.message} Showing ${filings.data.items?.length || 0} of ${text(filings.data.total_count)} filings. Filing dates may differ from event dates.`
    : "Filing history is loading."));
  target.append(node("p", "Timeline may be incomplete. Filing descriptions can be registry codes."));
  const list = node("ul", "");
  for (const [date, description, source] of entries) {
    list.append(node("li", `${text(date)} — ${description} (${source})`));
  }
  if (!entries.length) list.append(node("li", "No timeline events available yet."));
  target.append(list);
}

function displaySource(source) {
  seenSources[source.id] = source;
  const ids = {profile: "profile", officers: "officers", "filing-history": "filings", "adverse-media": "media", "sfo-cases": "sfo-cases"};
  const target = document.getElementById(ids[source.id]);
  const status = node("p", "", "source-status");
  appendSourceStatus(status, source.status === "ok" ? "ok" : source.status.toUpperCase());
  status.append(document.createTextNode(`: ${source.message}`));
  target.replaceChildren(status);
  const data = source.data;
  if (source.id === "profile") {
    document.querySelector("#report-title").textContent = `Company Name: ${text(data.company_name)}`;
  }
  if (source.id === "profile" && data.company_number) {
    const address = data.registered_office_address;
    const formattedAddress = address ? Object.values(address).filter(Boolean).join(", ") : null;
    const details = [
      ["Name", data.company_name], ["Number", data.company_number],
      ["Status", data.company_status], ["Incorporated", data.date_of_creation],
      ["Registered address", formattedAddress],
      ["Accounts overdue", data.accounts?.overdue],
      ["Confirmation statement overdue", data.confirmation_statement?.overdue],
      ["Insolvency history", data.has_insolvency_history],
    ];
    const list = node("dl", "");
    for (const [label, value] of details) list.append(node("dt", label), node("dd", text(value)));
    target.append(list);
  } else if (source.id === "officers" && data.items) {
    target.append(node("p", `Showing ${data.items.length} of ${text(data.total_results)} officers. Active appointment counts include all roles and may include this company.`));
    const list = node("ul", "");
    for (const item of data.items) {
      const count = item.appointments_status === "ok"
        ? `${item.active_appointments} active appointments`
        : `Appointment count unavailable: ${item.appointments_status}`;
      list.append(node("li", `${text(item.name)} — ${text(item.role)} — appointed ${text(item.appointed_on)} — resigned ${text(item.resigned_on)} — ${count}`));
    }
    if (!data.items.length) list.append(node("li", "No officers returned."));
    target.append(list);
  } else if (source.id === "adverse-media") {
    target.append(node("p", data.fixture_available
      ? "Fixture available. No real search was performed."
      : "No fixture is configured for this company; no real search was performed."));
    for (const item of data.results || []) {
      const entry = node("p", "Manually configured article: ");
      if (item.url) {
        const link = node("a", text(item.title));
        link.href = item.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        entry.append(link);
      } else {
        entry.append(document.createTextNode(text(item.title)));
      }
      entry.append(document.createTextNode(` — ${text(item.excerpt)}`));
      target.append(entry);
    }
  } else if (source.id === "sfo-cases" && data.results) {
    target.append(node("p", `Search: ${data.query}. Showing ${data.results.length} of ${data.total} results.`));
    for (const item of data.results) {
      const link = node("a", item.title);
      link.href = item.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      const entry = node("p", "");
      entry.append(link, document.createTextNode(` — ${text(item.public_timestamp)} — ${text(item.description)}`));
      target.append(entry);
    }
    if (!data.results.length) target.append(node("p", "No search results returned."));
  }
  if (["profile", "filing-history", "officers"].includes(source.id)) displayTimeline();
  displaySourceStatus();
}

function displaySourceStatus(completeness = null) {
  const sources = document.querySelector("#sources");
  sources.replaceChildren(node("p", completeness
    ? `Identity field completeness: ${completeness.filled}/${completeness.total} (${completeness.percentage}%). ${completeness.definition}`
    : "Identity field completeness will be calculated when source gathering finishes."));
  sources.append(node("p", "Source status indicates retrieval, not whether risks were found."));
  const list = node("ul", "");
  for (const id of ["profile", "officers", "filing-history", "adverse-media", "sfo-cases"]) {
    const source = seenSources[id];
    const item = node("li", `${id}: `);
    if (source) {
      appendSourceStatus(item, source.status);
      item.append(document.createTextNode(` — ${source.message} `));
    } else {
      item.append(document.createTextNode("loading"));
    }
    if (source?.url) {
      const link = node("a", "View source");
      link.href = source.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      item.append(link);
    }
    list.append(item);
  }
  sources.append(list);
}

function displayReport(data, isPending = false) {
  document.querySelector("#report-status").textContent =
    isPending
      ? `Partial report available in ${(data.duration_ms / 1000).toFixed(2)}s; the model is still processing. Live adverse-media coverage is not included.`
      : `Report ${data.status.toUpperCase()} in ${(data.duration_ms / 1000).toFixed(2)}s. Live adverse-media coverage is not included.`;
  const indicators = document.querySelector("#indicators");
  indicators.replaceChildren();
  for (const item of data.indicators) {
    indicators.append(node("p", `${item.rating.toUpperCase()} — ${item.title}: ${item.explanation} (rule ${item.rule_version})`, `rating ${item.rating}`));
  }
  const model = document.querySelector("#model");
  const completed = !isPending && data.model_status === "ok" && data.structured;
  const modelStatus = node("p", "Model status: ");
  if (isPending) {
    modelStatus.append(document.createTextNode("Processing"));
  } else if (completed) {
    modelStatus.append(statusIcon("✓"), document.createTextNode(" Completed"));
  } else {
    modelStatus.append(statusIcon("✕", true), document.createTextNode(` ${data.model_status === "ok" ? "Output unavailable." : data.model_status}`));
  }
  model.replaceChildren(modelStatus);
  if (completed) {
    const hasRiskFindings = data.structured.risk_findings.length > 0;
    const hasSfoLeads = data.structured.sfo_findings.some(finding => ["possible_match", "unclear"].includes(finding.relevance));
    const investigation = hasRiskFindings || hasSfoLeads;
    model.append(node("p", investigation ? "Requires Investigation" : "No risk findings identified", "designation"));
    if (!investigation) {
      model.append(node("p", "No potential risk findings or SFO leads requiring investigation were identified in the supplied evidence. This does not mean the company has no risks or is safe."));
    } else {
      if (hasRiskFindings) model.append(node("p", "The model identified potential risk findings to investigate."));
      if (hasSfoLeads) model.append(node("p", "Unverified SFO leads require review. A lead does not establish a company match or wrongdoing."));
    }
    if (data.structured.sfo_findings?.length) {
      model.append(node("h4", "SFO case leads — identity unverified"));
      for (const finding of data.structured.sfo_findings) {
        const evidence = data.evidence.find(item => item.id === finding.evidence_id);
        model.append(node("p", `${text(evidence.data.title)} — ${finding.relevance.replaceAll("_", " ")}`));
        model.append(node("p", finding.explanation));
        if (evidence.url) {
          const link = node("a", "View SFO case");
          link.href = evidence.url;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          model.append(link);
        }
      }
    }
    const riskEvidenceIds = new Set(data.structured.risk_findings.flatMap(finding => finding.evidence_ids));
    const mediaObservations = data.structured.media.filter(observation =>
      !observation.evidence_ids.length || !observation.evidence_ids.every(id => riskEvidenceIds.has(id))
    );
    if (mediaObservations.length) {
      model.append(node("h4", "Media observations"));
      for (const observation of mediaObservations) {
        model.append(node("p", observation.description), node("p", observation.uncertainty, "source-status"));
        for (const id of observation.evidence_ids) {
          const evidence = data.evidence.find(item => item.id === id);
          if (evidence.url) {
            const link = node("a", "View article");
            link.href = evidence.url;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            model.append(link);
          }
        }
      }
    }
    if (!hasRiskFindings && data.structured.sfo_findings.length) {
      model.append(node("p", "No other potential risk findings were identified in the supplied evidence. This does not mean the company has no risks or is safe."));
    }
    for (const finding of data.structured.risk_findings) {
      model.append(node("h4", finding.title), node("p", finding.explanation));
      if (finding.evidence_ids.some(id => {
        const evidence = data.evidence.find(item => item.id === id);
        return data.sources.some(source => source.id === evidence.source_id && source.status === "simulated");
      })) {
        model.append(node("p", "This finding cites a manually configured fixture, not a real media search. Check the linked article and company identity.", "source-status"));
      }
      if (finding.indicator_ids.length) {
        model.append(node("p", `Demonstration indicators: ${finding.indicator_ids.join(", ")}`));
      }
      const details = node("details", "");
      details.append(node("summary", "Evidence and sources"));
      for (const id of finding.evidence_ids) {
        const evidence = data.evidence.find(item => item.id === id);
        const source = data.sources.find(item => item.id === evidence.source_id);
        const label = `${id} — ${evidence.source_id}${source?.status === "simulated" ? " (simulated)" : ""}`;
        details.append(node("p", label), node("pre", JSON.stringify(evidence.data, null, 2)));
        if (evidence.url) {
          const link = node("a", "View source");
          link.href = evidence.url;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          details.append(link);
        }
      }
      model.append(details);
    }
    model.append(node("p", "Potential risk findings are not a payment decision. Verify each against its evidence; valid references do not guarantee the explanation is supported.", "disclaimer"));
    if (data.structured.limitations.length) {
      model.append(node("p", `Limitations: ${data.structured.limitations.join(" ")}`, "disclaimer"));
    }
  }
  displaySourceStatus(data.completeness);
  document.querySelector("#report-json").textContent = JSON.stringify(data, null, 2);
}

function showCompany(number) {
  const current = ++generation;
  if (stream) stream.close();
  matches.hidden = true;
  report.hidden = false;
  message.textContent = "";
  seenSources = {};
  document.querySelector("#report-title").textContent = "Company Name: Loading…";
  const registration = document.querySelector("#report-registration");
  registration.replaceChildren(document.createTextNode(`Registration number: ${number} — `));
  const link = node("a", "View official Companies House record");
  link.href = `https://find-and-update.company-information.service.gov.uk/company/${encodeURIComponent(number)}`;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  registration.append(link);
  document.querySelector("#report-status").textContent = "Gathering information…";
  for (const id of ["profile", "filings", "officers", "media", "sfo-cases"]) document.getElementById(id).textContent = "Loading…";
  document.querySelector("#indicators").textContent = "Waiting for report…";
  document.querySelector("#model").textContent = "Waiting for sources…";
  document.querySelector("#sources").textContent = "Waiting for sources…";
  document.querySelector("#report-json").textContent = "Waiting for report…";

  stream = new EventSource(`/api/report/${encodeURIComponent(number)}`);
  const currentStream = stream;
  currentStream.addEventListener("source", event => {
    if (generation === current) displaySource(JSON.parse(event.data));
  });
  currentStream.addEventListener("model", event => {
    if (generation === current) document.querySelector("#model").textContent = "Model status: Processing";
  });
  currentStream.addEventListener("partial_report", event => {
    if (generation === current) displayReport(JSON.parse(event.data), true);
  });
  currentStream.addEventListener("report", event => {
    currentStream.close();
    if (generation === current) displayReport(JSON.parse(event.data));
  });
  currentStream.onerror = () => {
    currentStream.close();
    if (generation === current) {
      if (!seenSources.profile) document.querySelector("#report-title").textContent = "Company Name: Unknown";
      const modelStatus = node("p", "Model status: ");
      modelStatus.append(statusIcon("✕", true), document.createTextNode(" Report stream interrupted."));
      document.querySelector("#model").replaceChildren(modelStatus);
      document.querySelector("#report-status").textContent = "Report stream interrupted. Displayed source data may be incomplete; retry the search.";
    }
  };
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  const current = ++generation;
  if (stream) stream.close();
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
      const button = node("button", `${item.title || "Unnamed company"} — ${item.company_number} — ${item.company_status || "status unknown"} — ${item.address_snippet || "address unavailable"}`);
      button.type = "button";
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
