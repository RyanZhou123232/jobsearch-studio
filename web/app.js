const $ = id => document.getElementById(id);
let token = sessionStorage.getItem("workspace-token") || "";
let workspace;
let filter = "all";
let poll;
let revision = 0;
let requesting = false;
let selectedPlan = "";
let chosen = new Set();

const reviews = {open: "Open", later: "Review later", done: "Reviewed"};
const filters = {all: "All", attention: "Needs review", later: "Review later", done: "Reviewed"};
const operationLabels = {plan: "Ranking jobs", submit: "Submitting selected jobs", mail: "Syncing inbox",
  refresh: "Importing tracker", outbox: "Updating Excel"};

function element(tag, content, className) {
  const node = document.createElement(tag);
  if (content !== undefined) node.textContent = content;
  if (className) node.className = className;
  return node;
}

async function api(path, options = {}) {
  if (typeof publicDemoRequest === "function") return publicDemoRequest(path, options);
  const headers = {"Content-Type": "application/json"};
  if (token) headers.Authorization = "Bearer " + token;
  const response = await fetch("/api" + path, {...options, headers});
  const body = await response.json();
  if (!response.ok) {
    if (response.status === 401) $("auth").hidden = false;
    throw new Error(body.error);
  }
  return body;
}

function message(text) {
  $("message").textContent = text;
  $("message").hidden = !text;
}

function renderRows() {
  if (!workspace) return;
  const search = $("query").value.trim().toLowerCase();
  const rows = workspace.applications.filter(row => {
    const matches = (row.company + " " + row.role).toLowerCase().includes(search);
    return matches && (filter === "all" || (filter === "attention" ? row.needsReview : row.review === filter));
  });
  const container = $("rows");
  container.replaceChildren();
  if (!rows.length) container.append(element("p", "No applications match.", "empty"));
  for (const row of rows) {
    const article = element("article", undefined, "application");
    const basic = element("div");
    basic.append(element("span", row.status, "status"), element("b", row.role),
      element("span", [row.company, row.date].filter(Boolean).join(" · "), "meta"));
    const select = element("select");
    select.setAttribute("aria-label", "Review status for " + row.company);
    for (const [key, label] of Object.entries(reviews)) select.add(new Option(label, key));
    select.value = row.review;
    select.onchange = async () => {
      select.disabled = true;
      try {
        await api("/applications/" + encodeURIComponent(row.id), {
          method: "PATCH", body: JSON.stringify({review: select.value})
        });
        await refresh();
      } catch (error) {
        select.value = row.review;
        message(error.message);
      } finally {
        select.disabled = false;
      }
    };
    article.append(basic, select);
    container.append(article);
  }
}

function submittedJobs() {
  const batch = workspace.submission;
  if (batch?.planId !== workspace.plan?.id) return new Map();
  return new Map(batch?.jobs.map(job => [job.id, job]));
}

function selectableJobs() {
  const results = submittedJobs();
  return (workspace.plan?.jobs || []).filter(job => {
    const status = results.get(job.id)?.status;
    return status !== "Submitted" && status !== "Unconfirmed";
  });
}

function updateSelection() {
  const busy = requesting || Boolean(workspace?.active);
  $("selected-count").textContent = `${chosen.size} selected`;
  $("submit").disabled = busy || chosen.size === 0;
  $("top").disabled = busy || selectableJobs().length === 0;
  $("clear").disabled = busy || chosen.size === 0;
  for (const id of ["rank", "mail", "outbox", "import"]) $(id).disabled = busy;
}

function renderRanked() {
  const plan = workspace.plan;
  if (selectedPlan !== (plan?.id || "")) {
    selectedPlan = plan?.id || "";
    chosen.clear();
  }
  const jobs = plan?.jobs || [];
  const results = submittedJobs();
  const selectable = new Set(selectableJobs().map(job => job.id));
  for (const id of chosen) if (!selectable.has(id)) chosen.delete(id);
  $("selection").hidden = !jobs.length;

  const node = $("jobs");
  const previousScroll = node.scrollTop;
  node.replaceChildren();
  if (!jobs.length) {
    node.append(element("p", plan ? "No eligible jobs in this run." : "Run ranking to create a shortlist.", "empty"));
  }
  for (const [index, job] of jobs.entries()) {
    const row = element("label", undefined, "job");
    const checkbox = element("input");
    checkbox.type = "checkbox";
    checkbox.checked = chosen.has(job.id);
    checkbox.disabled = !selectable.has(job.id) || requesting || Boolean(workspace.active);
    checkbox.setAttribute("aria-label", "Select " + job.company + " " + job.role);
    checkbox.onchange = () => {
      if (checkbox.checked) chosen.add(job.id);
      else chosen.delete(job.id);
      updateSelection();
    };
    const title = element("span", undefined, "job-title");
    title.append(element("b", job.role), element("span", job.company, "meta"));
    const details = element("span", job.template || job.direction || "", "job-detail");
    const result = results.get(job.id);
    const tail = element("span", undefined, "job-tail");
    if (job.score != null) tail.append(element("span", "Score " + job.score));
    if (result) tail.append(element("span", [result.status, result.excel].filter(Boolean).join(" · "), "status"));
    row.append(checkbox, element("span", "#" + (job.rank ?? index + 1), "rank"),
      title, details, tail);
    node.append(row);
  }
  node.scrollTop = previousScroll;
  const active = workspace.active;
  const latest = workspace.runs[0];
  $("progress").textContent = active
    ? active.detail || operationLabels[active.operation]
    : latest?.status === "failed" || latest?.status === "interrupted"
      ? latest.detail
      : plan ? `${jobs.length} ranked jobs` : "";
  $("progress").hidden = !$("progress").textContent;
}

function renderActivity() {
  $("activity").replaceChildren();
  if (workspace.lastInboxSync) {
    const stamp = new Date(workspace.lastInboxSync).toLocaleString("en-US", {
      timeZone: "America/New_York", month: "short", day: "numeric",
      hour: "numeric", minute: "2-digit", timeZoneName: "short",
    });
    $("activity").append(element("p", (workspace.inboxPreview ? "Last preview " : "Last synced ") + stamp, "quiet"));
  }
  if (!workspace.activity.length) $("activity").append(element("p", "No recent inbox updates.", "quiet"));
  for (const item of workspace.activity) {
    const div = element("article", undefined, "entry");
    div.append(element("b", [item.kind, item.company].filter(Boolean).join(" · ")));
    const context = [item.role, item.date.slice(0, 10)].filter(Boolean).join(" · ");
    if (context) div.append(element("small", context));
    $("activity").append(div);
  }
  const batch = workspace.submission;
  $("batch").hidden = !batch;
  $("batch-results").replaceChildren();
  if (!batch) return;
  if (batch.status === "failed" || batch.status === "interrupted") {
    $("batch-results").append(element("p", "Batch interrupted. Check the results below.", "quiet"));
  }
  const jobs = batch.jobs;
  if (!jobs.length && batch.status === "running") $("batch-results").append(element("p", "Preparing selected jobs.", "quiet"));
  for (const job of jobs) {
    const div = element("article", undefined, "entry");
    div.append(element("b", job.company + " · " + job.role),
      element("p", [job.status, job.excel].filter(Boolean).join(" · ")));
    $("batch-results").append(div);
  }
}

function render() {
  $("mode").textContent = workspace.mode === "demo" ? "Demo workspace" : "Local JobSearch";
  $("auth").hidden = true;
  if (typeof publicDemoRequest === "function") document.querySelector(".inbox-tools").hidden = true;
  $("panel").hidden = false;
  renderRanked();
  renderRows();
  renderActivity();
  updateSelection();
}

async function refresh() {
  const request = ++revision;
  clearTimeout(poll);
  try {
    const result = await api("/workspace");
    if (request !== revision) return;
    workspace = result;
    render();
    if (workspace.active) poll = setTimeout(refresh, 1000);
  } catch (error) {
    if (request !== revision) return;
    message(error.message);
    if (workspace?.active) poll = setTimeout(refresh, 2500);
  }
}

async function start(operation, extra = {}) {
  requesting = true;
  message("");
  updateSelection();
  try {
    await api("/runs", {method: "POST", body: JSON.stringify({operation, ...extra})});
    if (operation === "submit") chosen.clear();
  } catch (error) {
    message(error.message);
  } finally {
    requesting = false;
    await refresh();
    updateSelection();
  }
}

for (const [key, label] of Object.entries(filters)) {
  const button = element("button", label, "filter");
  button.setAttribute("aria-pressed", key === filter);
  button.onclick = () => {
    filter = key;
    for (const item of $("filters").children) item.setAttribute("aria-pressed", item === button);
    renderRows();
  };
  $("filters").append(button);
}
$("query").oninput = renderRows;
$("refresh").onclick = () => { message(""); refresh(); };
$("rank").onclick = () => start("plan", {count: 50});
$("mail").onclick = () => start("mail");
$("outbox").onclick = () => start("outbox");
$("import").onclick = () => start("refresh");
$("top").onclick = () => {
  chosen = new Set(selectableJobs().slice(0, 15).map(job => job.id));
  renderRanked();
  updateSelection();
};
$("clear").onclick = () => { chosen.clear(); renderRanked(); updateSelection(); };
$("submit").onclick = () => {
  const live = workspace.mode === "local";
  $("confirm-summary").textContent = live
    ? `Send ${chosen.size} real applications in ranked order?`
    : `Simulate ${chosen.size} applications in ranked order?`;
  $("confirm-label").hidden = !live;
  $("confirmation").required = live;
  $("confirmation").value = "";
  $("confirm").showModal();
};
$("cancel").onclick = () => $("confirm").close();
$("confirm-form").onsubmit = event => {
  event.preventDefault();
  const confirmation = $("confirmation").value.trim();
  const extra = {planId: workspace.plan.id, jobs: [...chosen], confirmation};
  $("confirm").close();
  start("submit", extra);
};
$("auth").onsubmit = event => {
  event.preventDefault();
  token = $("token").value.trim();
  sessionStorage.setItem("workspace-token", token);
  $("token").value = "";
  message("");
  refresh();
};
refresh();
