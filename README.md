# JobSearch Studio

JobSearch Studio is a human-in-the-loop internship application platform. I wanted to spend less time finding postings and filling out repetitive forms while keeping control over which jobs I apply for and how uncertain cases are handled. The web dashboard lets me review the ranked shortlist and choose what to submit. The phone app shows application progress, inbox updates, and items that need my attention.

## How the pipeline works

- **P2 — Find and rank jobs.** Collects job links from maintained internship lists on GitHub, filters and deduplicates the postings, and scores the remaining roles. I review the ranked shortlist before choosing which jobs to submit.
- **P1 — Apply to selected jobs.** Runs scripts to complete applications. If the workflow has the information it needs and can confidently proceed, it submits the form. Missing information or uncertain cases are marked pending for human review.
- **P4 — Coordinate the workflow.** Runs the pipeline in batches, records the results, and maintains the Excel tracker. The dashboard and phone app show application results and important updates.
- **P3 — Tailor resumes (planned).** Reads the job description, decides whether the existing resume needs changes, and tailors it when appropriate. The current pipeline uses existing resume templates.

I built the original JobSearch workflow before adding Studio. I used OpenAI Codex to build and test the web dashboard, Expo app, and adapter that connects both clients to JobSearch. The [prompt log](prompt_log.md) records the main development decisions.

In the [public web demo](https://ryanzhou123232.github.io/jobsearch-studio/), use **Run** to generate a sample shortlist, select a few jobs, and follow the simulated results in the tracker. My live workspace runs locally. The public demo uses fictional records, and the workbook, reports, credentials, and runtime files stay out of the public repository.

The [hosted mobile demo](https://ryanzhou123232.github.io/jobsearch-studio/mobile/) runs the same Expo interface through React Native Web. When opened on the same browser and device, both public views share demo tracker changes. Expo Go can still connect to the local API for testing on a physical phone.

## AI-generated setup notes

Studio adds a browser dashboard and an Expo mobile inbox to the existing JobSearch engine. The demo uses sample applications, inbox updates, and tracker entries. Both clients read the same API.

### Try the demo

From this directory run `python3 -m server.main` and open `http://127.0.0.1:8765`.

1. Press **Run · rank up to 50** to create a shortlist.
2. Press **Select top 15** or check individual roles, then submit the selected jobs in demo mode.
3. Follow the per-job results and the tracker write status. **Refresh** reloads the tracker and inbox.

For mobile over the same Wi-Fi, start the API with `python3 -m server.main --host 0.0.0.0`. From `mobile/`, using Node.js 22.13 or later and pnpm:

```sh
pnpm install --frozen-lockfile
pnpm start --go
```

On a physical iPhone, sign in to Expo CLI and Expo Go with the same account.

Open the QR code with Expo Go for SDK 58. Enter the Mac's API address in the app, for example `http://192.168.1.10:8765`. The phone shows the latest batch, inbox updates, and applications that need review. Pull down to refresh. See [Expo's device instructions](https://docs.expo.dev/get-started/start-developing/).

### Connect to JobSearch

Use a working local JobSearch checkout with its existing Python environment. In the project directory:

```sh
export JOBSEARCH_ROOT="$HOME/Documents/JobSearch"
python3 -m server.main --port 8766
```

Open `http://127.0.0.1:8766` on the same Mac. Local access requires no token. Use a separate demo instance for public deployment.

The adapter imports the installed engine in a separate process. It calls the existing scraper, deduplication and ranking code, saves up to 50 eligible jobs, and submits only the saved selections after checking the live deduplication ledger. The engine stages Excel changes and applies them using its normal outbox. If Excel is open or the engine is configured to decline writes, the dashboard shows pending changes. Close the workbook and use **Update Excel** to retry the write without resubmitting applications.

**Sync inbox** runs the existing incremental mail sync and applies its pending tracker changes. **Import tracker** refreshes Studio's view from the workbook after manual edits. **Refresh** reads the current state without starting a workflow. The inbox also reads the daily reports produced by the existing Grok workflow. For a remote runner, sync finished reports named `summary-YYYYMMDD-HHMMSS.json` into Studio's private `.runtime/inbox/` directory. Preserve the report timestamp and the existing lists of updates. Studio accepts the original field names or the sanitized `update_type`, `date`, and `needs_review` fields. Demo examples marked `EXAMPLE` and mailbox authorization notices are excluded from the live inbox.

Studio run details live under `.runtime/`. The JobSearch installation supplies the live data, settings and credentials, and continues to own its workbook, outbox, browser profile and attempt ledger.

### Tests

```sh
python3 -m unittest discover -s tests -v
```
