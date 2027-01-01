import React, { useEffect, useState } from "react";

const metrics = {
  health: "Infant mortality rate",
  agriculture: "Rice yield",
  education: "Secondary school dropout rate",
};

function Series({ title, subtitle, rows, baseline, Sources }) {
  return (
    <div className="series">
      <h3>{title}</h3>
      <p>{subtitle}</p>
      {rows.map((row) => (
        <details key={row.fy || row.period}>
          <summary>
            {row.fy || row.period}
            {baseline && row.period === baseline && <em> · baseline</em>}
            <strong>{row.crore ?? row.value}</strong>
          </summary>
          <Sources items={row.citations} />
        </details>
      ))}
    </div>
  );
}

export default function ProposalStudio({ state, sector, initialPeriod, allowed, api, Sources, pending, setPending }) {
  const [evidence, setEvidence] = useState(null);
  const [proposal, setProposal] = useState(null);
  const [error, setError] = useState("");
  const [baseline, setBaseline] = useState("");
  const [ai, setAi] = useState(false);

  useEffect(() => {
    let stale = false;
    api("planning-evidence?state=" + state + "&sector=" + sector)
      .then((data) => {
        if (stale) return;
        setBaseline(initialPeriod || data.observations.at(-1).period);
        setEvidence(data);
      })
      .catch((err) => { if (!stale) setError(err.message); });
    return () => { stale = true; };
  }, [state, sector, initialPeriod, api]);

  useEffect(() => { if (!allowed) setAi(false); }, [allowed]);

  async function draft(event) {
    event.preventDefault();
    const fields = Object.fromEntries(new FormData(event.currentTarget));
    setPending(true);
    setError("");
    setAi(false);
    setProposal(null);
    try {
      const result = await api("okrs", {
        state, sector, ...fields, baseline_period: baseline, contextual: true,
        improvement: fields.improvement || null, gemini: Boolean(allowed && ai),
      });
      setEvidence(result.planning_evidence);
      setProposal(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setPending(false);
    }
  }

  if (!evidence) return error ? <p role="alert">{error}</p> : <p role="status">Loading planning evidence…</p>;
  const { observations, actuals, historical_policy: historical } = evidence;
  const publication = evidence.publication_policy;
  const policy = evidence.policy || historical || publication;
  const kind = observations[0].period_type;
  const unit = observations[0].unit.replaceAll("_", " ").replace("1000", "1,000");
  const selected = observations.find((row) => row.period === baseline);
  return (
    <>
      <section className="planning">
        <small>Evidence for planning</small>
        <div className="series-grid">
          <Series title="Actual expenditure" subtitle="Financial year · ₹ crore" rows={actuals} Sources={Sources} />
          <Series title={metrics[sector]} subtitle={kind + " year · " + unit} rows={observations}
            baseline={baseline} Sources={Sources} />
        </div>
        <p className="planner-note">{evidence.interpretation}</p>
        <details>
          <summary>{publication ? publication.title :
            (historical ? "Historical background" : "Policy background") + " · FY " + (policy?.document_fy || evidence.document_fy)}
            {" · "}{evidence.policy_relevance || "No matching passage"}</summary>
          {policy ? <>
            {publication && <p className="planner-note">The year identifies the publication. It does not establish when activities took place or verify results.</p>}
            {historical && <p className="planner-note">This earlier document does not establish current policy or programme delivery.</p>}
            <p>{policy.text}</p>
            <Sources items={[policy]} />
          </> : <p>No verified passage matched the planning topic across the available years. Proposed actions use general guidance.</p>}
        </details>
      </section>
      <form onSubmit={draft} onChange={() => { setError(""); setProposal(null); }}>
        <fieldset className="scenario" disabled={pending}>
          <legend>Proposed scenario</legend>
          <label>Baseline · {kind} year
            <select value={baseline} onChange={(e) => setBaseline(e.target.value)}>
              {observations.map((row) => <option key={row.period} value={row.period}>{row.period} · {row.value}</option>)}
            </select>
          </label>
          <label>Proposed {kind} year
            <input required name="target_period" defaultValue={kind === "calendar" ? "2028" : "2027-28"} />
          </label>
          <label>Planning focus
            <select name="focus">
              <option value="measurement">Measurement</option>
              <option value="access">Access</option>
              <option value="outreach">Outreach</option>
            </select>
          </label>
          <label>Relative improvement (%)
            <input name="improvement" type="number" min="0.0001" max="100" step="0.0001" placeholder="Optional" />
          </label>
          <p className="planner-note">Leave improvement blank to keep the numeric target open for review.</p>
          {allowed && <label className="planner-choice">
            <input type="checkbox" checked={ai} onChange={(e) => setAi(e.target.checked)} />
            Ask Google Gemini to draft this proposal using the objective stem, focus, indicator, trend directions and any matching policy text.
          </label>}
          <button className="primary" disabled={!selected}>{pending ? "Preparing…" : "Draft proposal"}</button>
        </fieldset>
      </form>
      {error && <p role="alert">{error}</p>}
      {proposal && <section className="proposal" aria-live="polite">
        <small>{proposal.status}</small>
        <h2>{proposal.objective}</h2>
        <p className="planner-note">{proposal.action_method === "gemini_contextual_draft" ? "Gemini-assisted draft"
          : proposal.action_method.startsWith("template_fallback") ? "Gemini draft unavailable or rejected. Local template used."
          : "Local template"}</p>
        <h3>Proposed key result</h3>
        <p>{proposal.key_result}</p>
        <p>Baseline · {proposal.baseline.period} · {proposal.baseline.value} {unit}</p>
        <p>{proposal.proposed_target.value == null ? "Numeric target pending review."
          : "User scenario · " + proposal.proposed_target.relative_improvement_percent + "% relative improvement."}</p>
        <h3>Proposed actions</h3>
        <ol><li>{proposal.proposed_action}</li>
          {proposal.additional_proposed_action && <li>{proposal.additional_proposed_action}</li>}
        </ol>
        <p>Proposed owner · {proposal.proposed_owner}</p>
        <p>{proposal.measurement}</p>
        <p className="planner-note">{proposal.limitation}</p>
        <Sources items={proposal.baseline.citations} />
      </section>}
    </>
  );
}
