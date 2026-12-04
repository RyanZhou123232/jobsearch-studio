/* Browser-only simulator for the GitHub Pages demo. */
const demoData = fetch(new URL("./demo-data.json", document.currentScript.src)).then(response => {
  if (!response.ok) throw new Error("Could not load the sample jobs.");
  return response.json();
});
const demoStateKey = "jobsearch-studio-demo";
function readDemo() {
  try {
    return JSON.parse(localStorage.getItem(demoStateKey) || sessionStorage.getItem(demoStateKey))
      || {reviews: {}, submitted: {}, runs: []};
  } catch {
    return {reviews: {}, submitted: {}, runs: []};
  }
}

function saveDemo(state) {
  localStorage.setItem(demoStateKey, JSON.stringify(state));
}

async function publicDemoRequest(path, options) {
  const data = await demoData;
  const demoState = readDemo();
  if (path === "/workspace") {
    const tracked = [...data.applications, ...Object.values(demoState.submitted)];
    return {
      mode: "demo", active: null, lastInboxSync: null, activity: data.activity,
      plan: demoState.plan, submission: demoState.submission, runs: demoState.runs,
      applications: tracked.map(row => {
        const review = demoState.reviews[row.id] || "open";
        return {...row, review, needsReview: row.needsReview && review === "open"};
      }),
    };
  }
  const request = JSON.parse(options.body);
  if (path.startsWith("/applications/")) {
    const id = decodeURIComponent(path.split("/").pop());
    demoState.reviews[id] = request.review;
    saveDemo(demoState);
    return {id, review: request.review};
  }
  if (path !== "/runs") throw new Error("This action is unavailable.");
  const run = {id: crypto.randomUUID(), operation: request.operation, status: "completed"};
  if (request.operation === "plan") {
    const jobs = data.jobs.filter(job => !demoState.submitted[job.id]).slice(0, request.count);
    demoState.plan = {...run, jobs};
  } else if (request.operation === "submit") {
    if (demoState.plan?.id !== request.planId) throw new Error("Run ranking to refresh the shortlist.");
    const chosen = new Set(request.jobs);
    const jobs = demoState.plan.jobs.filter(job => chosen.has(job.id));
    if (!jobs.length || jobs.length !== chosen.size) throw new Error("Choose jobs from the shortlist.");
    const results = jobs.map(job => {
      if (demoState.submitted[job.id]) return {...job, status: "Skipped", excel: ""};
      if (job.rank % 7 === 0) return {...job, status: "Unconfirmed", excel: ""};
      demoState.submitted[job.id] = {
        id: job.id, company: job.company, role: job.role, status: "Applied",
        date: new Date().toISOString().slice(0, 10), needsReview: false,
      };
      return {...job, status: "Submitted", excel: "Written to demo tracker"};
    });
    demoState.submission = {...run, planId: request.planId, jobs: results};
  } else {
    throw new Error("Live tracker tools are available in the local app.");
  }
  demoState.runs = [run];
  saveDemo(demoState);
  return {id: run.id, status: run.status};
}
