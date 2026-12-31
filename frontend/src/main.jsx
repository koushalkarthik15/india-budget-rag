import React, { useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
import {
  Landmark,
  MessagesSquare,
  ChartColumn,
  Goal,
  BookOpen,
  ArrowUp,
  ArrowUpRight,
  Plus,
  ShieldCheck,
  FileText,
  HeartPulse,
  GraduationCap,
  Wheat,
  History,
  Menu,
  MapPin,
  Layers,
  Scale,
} from "lucide-react";
import City from "./City";
import "./style.css";

const tabs = [
  ["Ask Atlas", MessagesSquare],
  ["Budget overview", ChartColumn],
  ["Compare states", Scale],
  ["OKR studio", Goal],
  ["Evidence library", BookOpen],
];
const states = { AP: "Andhra Pradesh", TS: "Telangana" };
const sectors = ["health", "education", "agriculture"];
const prompts = [
  [HeartPulse, "Expenditure", "What was Telangana health actual in 2023-24?"],
  [GraduationCap, "Policy", "What school supplies did AP describe in 2023-24?"],
  [Wheat, "Outcome", "What was Telangana rice yield in crop year 2022-23?"],
];
async function api(path, body) {
  let r;
  try {
    r = await fetch(
      "/api/" + path,
      body
        ? {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          }
        : {},
    );
  } catch {
    throw Error(
      "Cannot reach the budget API. Start the local server and retry.",
    );
  }
  const data = await r.json().catch(() => null);
  if (!r.ok || !data)
    throw Error(
      typeof data?.detail === "string"
        ? data.detail
        : "Check the API connection and request fields, then retry.",
    );
  return data;
}
function Sources({ items = [] }) {
  if (!items.length) return null;
  return (
    <details open>
      <summary>Sources · {items.length}</summary>
      {items.map((c, i) => (
        <a key={i} href={c.url} target="_blank" rel="noreferrer">
          <FileText size={17} />
          <span>
            {c.cell
              ? "RBI · " + c.sheet + " · " + c.cell + " · " + c.issued
              : c.alias
                ? c.state +
                  " · " +
                  c.document_fy +
                  " · PDF p. " +
                  c.physical_page
                : c.id + " · " + c.publication + " · p. " + c.page}
            {c.archive_member && <small>{c.archive_member}</small>}
          </span>
          <ArrowUpRight size={16} />
        </a>
      ))}
    </details>
  );
}
function App() {
  const questionBox = React.useRef(null);
  const [usePlanner, setPlanner] = useState(false);
  const [verifyEvidence, setVerifyEvidence] = useState(false);
  function resetConsent() {
    setPlanner(false);
    setVerifyEvidence(false);
  }
  const [tab, go] = useState(0),
    [menu, toggle] = useState(false),
    [q, set] = useState(""),
    [history, save] = useState([]),
    [active, show] = useState(null),
    [busy, wait] = useState(false),
    [health, status] = useState(null);
  useEffect(() => {
    const refresh = () =>
      api("health")
        .then((info) => {
          status(info);
          if (!info.gemini_allowed) resetConsent();
        })
        .catch(() => {
          status(false);
          resetConsent();
        });
    refresh();
    window.addEventListener("focus", refresh);
    return () => window.removeEventListener("focus", refresh);
  }, []);
  function navigate(i) {
    resetConsent();
    go(i);
    toggle(false);
  }
  function reset() {
    navigate(0);
    set("");
    show(null);
  }
  async function ask(question) {
    if (busy || !question.trim()) return;
    wait(true);
    show(null);
    set(question);
    try {
      const body = { question, follow_up: active?.follow_up ?? null };
      if (usePlanner && health?.gemini_allowed) body.gemini_planner = true;
      if (verifyEvidence && health?.gemini_allowed) body.verify_evidence = true;
      resetConsent();
      const result = { question, ...(await api("query", body)) };
      save((h) => [result, ...h].slice(0, 8));
      show(result);
      set(result.route === "clarify" && !result.follow_up ? question : "");
    } catch (e) {
      show({ error: e.message });
    } finally {
      wait(false);
    }
  }
  return (
    <div className="shell">
      {menu && (
        <button
          className="veil"
          aria-label="Close navigation"
          onClick={() => toggle(false)}
        />
      )}
      <aside className={menu ? "open" : ""}>
        <div className="brand">
          <Landmark size={31} />
          Budget Atlas
        </div>
        <button className="new" disabled={busy} onClick={reset}>
          <Plus />
          New question
        </button>
        <small>Workspace</small>
        {tabs.map(([name, Icon], i) => (
          <button
            key={name}
            className={tab === i ? "selected" : ""}
            onClick={() => navigate(i)}
          >
            <Icon />
            {name}
          </button>
        ))}
        <div className="recent">
          <small>
            <History size={14} />
            Recent questions
          </small>
          {history.map((r, i) => (
            <button
              key={i}
              disabled={busy}
              onClick={() => {
                navigate(0);
                show(r);
                set(r.route === "clarify" && !r.follow_up ? r.question : "");
              }}
            >
              <span>{r.question}</span>
            </button>
          ))}
          {!history.length && (
            <p>Questions from this session will appear here.</p>
          )}
        </div>
        <footer>
          <MapPin /> Andhra Pradesh · Telangana
          <br />
          FY 2021–22 to 2023–24
        </footer>
      </aside>
      <main>
        <header>
          <button
            className="mobile"
            onClick={() => toggle(true)}
            aria-label="Open menu"
          >
            <Menu />
          </button>
          <Layers size={17} /> Budget intelligence <b>/</b> {tabs[tab][0]}
          <span className={health ? "online" : ""}>
            {health
              ? "Evidence ready"
              : health === null
                ? "Connecting"
                : "API offline"}
          </span>
        </header>
        <article>
          {tab === 0 ? (
            <>
              <div className="hero">
                <City />
                <small>State budget research</small>
                <h1>
                  Ask <em>Atlas</em>
                </h1>
                <p>
                  Trace public spending, policy and outcomes
                  <br />
                  back to their original sources.
                </p>
              </div>
              <form
                className="composer"
                onSubmit={(e) => {
                  e.preventDefault();
                  ask(q);
                }}
              >
                {active?.follow_up && (
                  <div className="follow-up">
                    <span>Following up on {Object.values(active.follow_up).filter(Boolean).join(" · ").replaceAll("_", " ")}</span>
                    <button type="button" onClick={reset}>Clear context</button>
                  </div>
                )}
                <textarea
                  ref={questionBox}
                  aria-label="Budget question"
                  disabled={busy}
                  maxLength={1000}
                  value={q}
                  onChange={(e) => set(e.target.value)}
                  onKeyDown={(e) => {
                    if (
                      e.key === "Enter" &&
                      !e.shiftKey &&
                      !e.nativeEvent.isComposing
                    ) {
                      e.preventDefault();
                      ask(q);
                    }
                  }}
                  placeholder={active?.follow_up
                    ? active.route === "clarify" ? "Enter the missing detail…" : "Try “What about 2022-23?” or ask a new question…"
                    : "Ask about a state, sector and year…"}
                />
                {health?.gemini_allowed && (
                  <>
                  <label className="planner-choice">
                    <input type="checkbox" disabled={busy} checked={usePlanner}
                      onChange={(e) => setPlanner(e.target.checked)} />
                    Send the next question to Google Gemini for query planning
                  </label>
                  <label className="planner-choice">
                    <input type="checkbox" disabled={busy} checked={verifyEvidence}
                      onChange={(e) => setVerifyEvidence(e.target.checked)} />
                    Let Google Gemini check the next question against up to three
                    source passages and their context
                  </label>
                  </>
                )}
                <div className="row">
                  <ShieldCheck size={17} /> Verified sources only
                  <button disabled={busy || !q.trim()} className="primary">
                    {busy ? "Searching…" : "Ask Atlas"} <ArrowUp size={18} />
                  </button>
                </div>
              </form>
              <div aria-live="polite">
                {busy && (
                  <p>
                    Checking the evidence. The first search may take a minute.
                  </p>
                )}
                {active?.error && <p role="alert">{active.error}</p>}
                {active?.route && (
                  <section>
                    <small>
                      {active.label ||
                        {
                          sql: "Financial record",
                          indicator: "Indicator",
                          retrieve: "Document evidence",
                          compare: "Spending comparison",
                          clarify: "More detail needed",
                          abstain: "Evidence unavailable",
                        }[active.route]}
                    </small>
                    <h2>{active.question}</h2>
                    {active.context?.map((t) => (
                      <strong key={t}>{t} </strong>
                    ))}
                    <p className="answer-text">{active.answer}</p>
                    {active.route === "clarify" && (
                      <button className="primary" onClick={() => questionBox.current.focus()}>
                        {active.follow_up ? "Reply above" : "Edit the full question above"}
                      </button>
                    )}
                    {active.planning && (
                      <p className="planner-note">
                        {active.planning.fallback_used
                          ? "Gemini was unavailable. The local router handled this question."
                          : active.planning.status === "ok"
                            ? "Gemini interpreted the question."
                            : "The planner response could not be validated."}
                      </p>
                    )}
                    {active.verification_status && (
                      <p className="planner-note">
                        {active.verification_status === "selected"
                          ? "Gemini selected an extract from the cited source."
                          : active.verification_status === "no_candidates"
                            ? "No matching passage was found for this scope."
                          : active.verification_status === "blocked"
                            ? "No eligible passage was sent for verification."
                            : active.verification_status === "unsupported"
                              ? "The passages did not support an answer."
                              : "Verification unavailable. Local evidence checks applied."}
                      </p>
                    )}
                    {active.limitation}
                    <Sources items={active.citations} />
                  </section>
                )}
              </div>
              {!active?.route && (
                <>
                  <h2>Explore a question</h2>
                  <div className="cards">
                    {prompts.map(([Icon, label, text]) => (
                      <button
                        disabled={busy}
                        key={text}
                        onClick={() => ask(text)}
                      >
                        <div className="row">
                          <Icon />
                          <small>{label}</small>
                          <ArrowUpRight size={18} />
                        </div>
                        {text}
                      </button>
                    ))}
                  </div>
                </>
              )}
              <p className="note">
                Coverage includes health, education and agriculture. Spending
                alone cannot establish impact.
              </p>
            </>
          ) : (
            <Workspace key={tab} tab={tab} />
          )}
        </article>
      </main>
    </div>
  );
}
function Workspace({ tab }) {
  const [state, S] = useState("AP"),
    [sector, C] = useState("health"),
    [rows, R] = useState([]),
    [error, E] = useState(""),
    [proposal, P] = useState(null),
    [pending, B] = useState(false);
  useEffect(() => {
    let stale = false;
    R([]);
    E("");
    if (tab !== 3)
      api(tab === 4 ? "coverage" : "finance?sector=" + sector)
        .then((r) => {
          if (!stale) R(tab === 4 ? r.cells : r);
        })
        .catch((e) => {
          if (!stale) E(e.message);
        });
    return () => {
      stale = true;
    };
  }, [sector, tab]);
  async function draft(e) {
    e.preventDefault();
    const fields = Object.fromEntries(new FormData(e.currentTarget));
    B(true);
    P(null);
    E("");
    try {
      P(
        await api("okrs", {
          state,
          sector,
          ...fields,
          contextual: true,
          improvement: fields.improvement || null,
        }),
      );
    } catch (err) {
      E(err.message);
    } finally {
      B(false);
    }
  }
  const filtered = rows.filter((r) =>
    tab === 2
      ? r.stage === "actual"
      : r.state === state && (tab !== 4 || r.sector === sector),
  );
  const max = Math.max(1, ...filtered.map((r) => Number(r.crore)));
  return (
    <>
      <small>State budget research</small>
      <h1>{tabs[tab][0]}</h1>
      <div className="row">
        {tab !== 2 && (
          <select
            aria-label="State"
            value={state}
            disabled={pending}
            onChange={(e) => {
              S(e.target.value);
              P(null);
            }}
          >
            {Object.entries(states).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        )}
        <select
          aria-label="Sector"
          value={sector}
          disabled={pending}
          onChange={(e) => {
            C(e.target.value);
            P(null);
          }}
        >
          {sectors.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
      </div>
      {error && <p role="alert">{error}</p>}
      {tab !== 3 && !error && !rows.length && <p>Loading evidence…</p>}
      {tab < 3 && (
        <>
          <p>
            {tab === 2
              ? "Actual expenditure"
              : "Budget estimate (BE), revised estimate (RE) and actual expenditure"}{" "}
            · ₹ crore
            <br />
            {
              {
                health: "Health and family welfare",
                education: "Education including sports, art and culture",
                agriculture: "Agriculture and allied activities",
              }[sector]
            }{" "}
            · Loans excluded
          </p>
          <section>
            {filtered
              .slice()
              .sort((a, b) => a.fy.localeCompare(b.fy))
              .map((r) => (
                <details key={r.state + r.stage + r.fy}>
                  <summary>
                    {r.fy} · {r.state} · {r.stage}{" "}
                    <strong>
                      ₹
                      {Number(r.crore).toLocaleString("en-IN", {
                        maximumFractionDigits: 3,
                      })}
                    </strong>
                    <div
                      className="bar"
                      style={{
                        width: (r.crore / max) * 100 + "%",
                        background: r.state === "TS" ? "#be772d" : undefined,
                      }}
                    />
                  </summary>
                  <Sources items={r.citations} />
                </details>
              ))}
          </section>
        </>
      )}
      {tab === 4 && (
        <>
          <p>Document coverage by year. Listings confirm presence only.</p>
          {filtered.map((r) => (
            <section key={r.fy}>
              <small>FY {r.fy}</small>
              <h2>{r.narrative_roles.join(" · ")}</h2>
              {r.substantive
                ? "Descriptive evidence available"
                : "Limited evidence"}{" "}
              · {r.stages.join(" / ")}
            </section>
          ))}
        </>
      )}
      {tab === 3 && (
        <>
          <form onSubmit={draft} onChange={() => P(null)} key={sector}>
            <fieldset disabled={pending}>
              <label>
                Proposed{" "}
                {sector === "health"
                  ? "calendar"
                  : sector === "education"
                    ? "school"
                    : "crop"}{" "}
                year
                <input
                  required
                  name="target_period"
                  defaultValue={sector === "health" ? "2028" : "2027-28"}
                />
              </label>
              <label>
                Relative improvement (%)
                <input
                  name="improvement"
                  type="number"
                  min="0.0001"
                  max="100"
                  step="any"
                  placeholder="Optional"
                />
              </label>
              <button className="primary">
                {pending ? "Preparing…" : "Draft proposal"}
              </button>
            </fieldset>
          </form>
          {proposal && (
            <section>
              <small>{proposal.status}</small>
              <h2>{proposal.objective}</h2>
              <p>{proposal.key_result}</p>
              <p>{proposal.proposed_action}</p>
              <p>Proposed owner · {proposal.proposed_owner}</p>
              <p>{proposal.measurement}</p>
              <p>
                Baseline · {proposal.baseline.period} ·{" "}
                {proposal.baseline.value}{" "}
                {proposal.baseline.unit.replaceAll("_", " ")}
              </p>
              {proposal.limitation}
              <Sources items={proposal.baseline.citations} />
            </section>
          )}
        </>
      )}
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);
