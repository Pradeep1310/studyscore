import React, { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import "./Landing.css";

const STEPS = [
  { k: "Import", t: "Your old lead list, deduped", rows: [["Dormant leads imported", "CSV"], ["Duplicates merged", "email + phone"], ["Consent status", "recorded, never assumed"]] },
  { k: "Score", t: "Who is worth chasing first", rows: [["Recovery score", "87 / 100"], ["Why", "recent reply + budget fit"], ["Segment", "Cold · 90+ days"]] },
  { k: "Counsellor approves", t: "AI drafts. Humans send.", rows: [["WhatsApp draft", "fact-checked"], ["Objection script", "ready"], ["Counsellor decision", "approve / edit"]] },
  { k: "Re-route", t: "When the first country dies", rows: [["Original plan", "Canada"], ["Alternative picks", "Ireland · Germany"], ["Student reply", "received"]] },
  { k: "Enrol", t: "Back into the funnel", rows: [["Board stage", "Inquiry → Enrolled"], ["Documents", "checklist tracked"], ["Commission case", "opens for the owner"]] },
];

const inr = (n) => "₹" + Math.round(n).toLocaleString("en-IN");

export default function Landing() {
  const [step, setStep] = useState(0);
  const [d30, setD30] = useState(184);
  const [d60, setD60] = useState(173);
  const [d90, setD90] = useState(255);
  const [commission, setCommission] = useState(90000);
  const [rate, setRate] = useState(5);

  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return undefined;
    const id = setInterval(() => setStep((s) => (s + 1) % STEPS.length), 2600);
    return () => clearInterval(id);
  }, []);

  const total = (+d30 || 0) + (+d60 || 0) + (+d90 || 0);
  const recovered = useMemo(() => total * (rate / 100) * (+commission || 0), [total, rate, commission]);
  const cur = STEPS[step];

  return (
    <div className="lp">
      <header className="lp-nav"><div className="lp-wrap lp-nav-in">
        <a className="lp-logo" href="#top">Enrol<span>Pulse</span></a>
        <nav className="lp-links">
          <a href="#recovery">Recovery</a><a href="#commission">Commission</a>
          <a href="#calculator">Calculator</a><a href="#pricing">Pricing</a><a href="#faq">FAQ</a>
        </nav>
        <div className="lp-cta">
          <Link className="lp-btn lp-btn-ghost" to="/login">Sign in</Link>
          <Link className="lp-btn" to="/signup">Start free</Link>
        </div>
      </div></header>

      <section className="lp-hero" id="top"><div className="lp-wrap lp-grid">
        <div>
          <div className="lp-eyebrow">For study-abroad agencies</div>
          <h1>Recover the student. Collect the commission.</h1>
          <p className="lp-sub">EnrolPulse works your dormant lead list back into enrolments — then tracks what partners owe you, what arrived, and exactly where money leaked.</p>
          <div className="lp-cta">
            <Link className="lp-btn" to="/signup">Start free</Link>
            <a className="lp-btn lp-btn-ghost" href="#calculator">Estimate your leakage</a>
          </div>
          <p className="lp-note">Free plan available. No card to start. Your counsellors approve every message before it sends.</p>
        </div>
        <div className="lp-app" aria-label="Product preview">
          <div className="lp-appbar"><i className="lp-dot" /><i className="lp-dot" /><i className="lp-dot" /><b>EnrolPulse · Recovery</b></div>
          <div className="lp-appbody">
            <aside className="lp-side">
              {["Dashboard", "Students", "Board", "Recovery", "Commission", "Team", "Settings"].map((x) => (
                <div key={x} className={x === "Recovery" ? "on" : ""}>{x}</div>
              ))}
            </aside>
            <div className="lp-main">
              <div className="lp-step-k">{cur.k}</div>
              <div className="lp-step-t">{cur.t}</div>
              {cur.rows.map(([a, b]) => (
                <div className="lp-row" key={a}><span>{a}</span><span className="lp-pill">{b}</span></div>
              ))}
              <div className="lp-progress">{STEPS.map((s, i) => <i key={s.k} className={i <= step ? "on" : ""} />)}</div>
            </div>
          </div>
        </div>
      </div></section>

      <section className="lp-sec" id="recovery"><div className="lp-wrap">
        <div className="lp-eyebrow">Agencies leak twice</div>
        <h2>Dormant students. Unpaid commission.</h2>
        <p className="lp-sub">Most CRMs record the leak. EnrolPulse is built to close it — recovery on one side, commission assurance on the other.</p>
        <div className="lp-cards">
          <div className="lp-card"><h3>Recovery queue</h3><p>Cold and lost leads bucketed by dormancy — 30, 60, 90+ days — aged automatically, scored by AI, worked by your counsellors.</p></div>
          <div className="lp-card"><h3>Consent-first retargeting</h3><p>Consenting dormant students sync as hashed audiences to Google and Meta. Withdrawal removes them. Minors are blocked. Consent is recorded, never assumed.</p></div>
          <div className="lp-card"><h3>Destination re-routing</h3><p>When a visa policy or budget kills the first plan, counsellors get alternative countries, university shortlists and objection scripts.</p></div>
        </div>
      </div></section>

      <section className="lp-sec soft" id="calculator"><div className="lp-wrap lp-calc">
        <div>
          <div className="lp-eyebrow">Leakage calculator</div>
          <h2>What is sitting in your old lead list?</h2>
          <p className="lp-sub">Your numbers, your assumption. We do the arithmetic — nothing here is a promised result.</p>
          {[["Dormant 30+ days", d30, setD30], ["Dormant 60+ days", d60, setD60], ["Dormant 90+ days", d90, setD90],
            ["Average commission per enrolment (₹)", commission, setCommission],
            ["Your assumed recovery rate (%)", rate, setRate]].map(([label, val, set]) => (
            <div className="lp-field" key={label}>
              <label htmlFor={label}>{label}</label>
              <input id={label} type="number" min="0" value={val} onChange={(e) => set(e.target.value)} />
            </div>
          ))}
        </div>
        <div className="lp-result">
          <span>Sample scenario — at your assumption, recoverable commission</span>
          <b>{inr(recovered)}</b>
          <p>{total.toLocaleString("en-IN")} dormant leads × {rate}% recovered × {inr(+commission || 0)} average commission. Change any input — the estimate is yours, not a claim of ours.</p>
          <Link className="lp-btn" to="/signup">Start recovering — free</Link>
        </div>
      </div></section>

      <section className="lp-sec"><div className="lp-wrap">
        <div className="lp-eyebrow">First 15 minutes</div>
        <h2>From spreadsheet to recovery queue</h2>
        <div className="lp-cards">
          <div className="lp-card"><h3>1 · Import</h3><p>Upload your lead list. Duplicates merge on email and phone; consent status travels with each record.</p></div>
          <div className="lp-card"><h3>2 · Invite counsellors</h3><p>Each counsellor sees only their own students. Routing assigns new leads round-robin, least-busy, or by country.</p></div>
          <div className="lp-card"><h3>3 · Work the queue</h3><p>Score dormant leads, approve AI drafts, send on WhatsApp or email, and watch replies land back on the board.</p></div>
        </div>
      </div></section>

      <section className="lp-sec soft" id="commission"><div className="lp-wrap">
        <div className="lp-eyebrow">For owners</div>
        <h2>Know what you are owed. Collect it.</h2>
        <p className="lp-sub">Partners, rate cards, cases, claims and bank remittances in one ledger — with deductions explained, not hidden.</p>
        <div className="lp-cards">
          <div className="lp-card"><h3>Rate cards that hold</h3><p>Partner-specific rates with commission base, caps and tax treatment. A missing rate is flagged, never guessed.</p></div>
          <div className="lp-card"><h3>Claims with an aging clock</h3><p>Human-raised claims, census-linked installments, delay reasons, and partner risk flags when payment slips.</p></div>
          <div className="lp-card"><h3>Remittance reconciliation</h3><p>Allocate bank receipts to claims; bank charges, withholding and FX variance are categorized line by line.</p></div>
        </div>
        <p className="lp-note">Commission tools are owner/manager only — counsellors never see commercial terms. A recovered-enrolment success fee is available on sales-led plans; ask us at <a href="mailto:support@enrolpulse.com">support@enrolpulse.com</a>.</p>
      </div></section>

      <section className="lp-sec"><div className="lp-wrap">
        <div className="lp-eyebrow">Trust</div>
        <h2>Built for student data and agency money</h2>
        <div className="lp-cards">
          <div className="lp-card"><h3>Consent, recorded</h3><p>Marketing consent carries source and timestamp. Withdrawal removes the student from ad audiences.</p></div>
          <div className="lp-card"><h3>Role-locked access</h3><p>Counsellors see their students. Owners see the money. Platform admins see agency metadata — not student records.</p></div>
          <div className="lp-card"><h3>Audit trail</h3><p>Segment changes, syncs, purges and claim actions are logged. Documents live in private object storage with signed links.</p></div>
        </div>
        <table className="lp-table"><thead><tr><th></th><th>Spreadsheet / generic CRM</th><th>EnrolPulse</th></tr></thead>
          <tbody>
            <tr><td>Dormant leads</td><td>Forgotten rows</td><td>Scored recovery queue + consent-first retargeting</td></tr>
            <tr><td>Commission</td><td>Chased over email</td><td>Ledger: rate card → claim → remittance → reconciled</td></tr>
            <tr><td>Counsellor access</td><td>Everyone sees everything</td><td>Scoped to assigned students; money owner-only</td></tr>
          </tbody></table>
      </div></section>

      <section className="lp-sec soft" id="pricing"><div className="lp-wrap">
        <div className="lp-eyebrow">Pricing</div>
        <h2>Per agency, not per seat</h2>
        <p className="lp-sub">Sample calculator scenario: <b>{inr(recovered)}</b> of recoverable commission at the assumptions entered above — change them to your numbers.</p>
        <table className="lp-table"><thead><tr><th></th><th>Free</th><th>Pro</th><th>Scale</th></tr></thead>
          <tbody>
            <tr><td>Price</td><td><span className="lp-price">₹0</span>/mo</td><td><span className="lp-price">₹5,900</span>/mo</td><td><span className="lp-price">₹19,900</span>/mo</td></tr>
            <tr><td>Students / counsellors</td><td>50 / 2</td><td>500 / 10</td><td>Unlimited</td></tr>
            <tr><td>Recovery queue + AI scoring</td><td>Included</td><td>Included</td><td>Included</td></tr>
            <tr><td>Ads retargeting sync</td><td>—</td><td>Google</td><td>Google + Meta</td></tr>
            <tr><td>Commission ledger</td><td>—</td><td>Included</td><td>Included</td></tr>
            <tr><td>Audit log</td><td>30 days</td><td>1 year</td><td>3 years</td></tr>
            <tr><td></td><td><Link className="lp-btn lp-btn-ghost" to="/signup">Start free</Link></td>
              <td><Link className="lp-btn" to="/signup">Start with Pro</Link></td>
              <td><Link className="lp-btn lp-btn-ghost" to="/signup">Start with Scale</Link></td></tr>
          </tbody></table>
        <p className="lp-note">Prices exclude GST. AI and WhatsApp usage beyond plan credits is billed as add-ons.</p>
      </div></section>

      <section className="lp-sec" id="faq"><div className="lp-wrap">
        <div className="lp-eyebrow">FAQ</div><h2>Straight answers</h2>
        <div className="lp-faq">
          {[
            ["Does EnrolPulse message students automatically?", "No. AI drafts; your counsellor approves or edits before anything sends on WhatsApp or email."],
            ["What happens when a student withdraws consent?", "They are removed from Google and Meta audiences, and the withdrawal is recorded. Minors are never added to ad audiences."],
            ["Can counsellors see commission rates?", "No. Commission is owner/manager only. Counsellors see only their assigned students."],
            ["Do we have to replace our CRM on day one?", "Start with the dormant list: import it, work the recovery queue, and add commission tracking when enrolments land."],
            ["What does the success fee cover?", "A recovered-enrolment success fee is available on sales-led plans. Talk to us and we will put the terms in writing before you commit."],
          ].map(([q, a]) => (
            <details key={q}><summary>{q}</summary><p>{a}</p></details>
          ))}
        </div>
        <p className="lp-note" style={{ marginTop: 28 }}>Built by operators from international education, for the agencies who carry the risk.</p>
      </div></section>

      <section className="lp-final"><div className="lp-wrap">
        <h2>Your next enrolment is in your old lead list.</h2>
        <p>Your missing commission is in your old spreadsheet. In the sample scenario above, that is {inr(recovered)} — run it with your numbers.</p>
        <div className="lp-cta" style={{ justifyContent: "center" }}>
          <Link className="lp-btn" to="/signup">Start free</Link>
          <Link className="lp-btn lp-btn-ghost" to="/login">Sign in</Link>
        </div>
      </div></section>

      <footer className="lp-foot"><div className="lp-wrap lp-foot-in">
        <span>© {new Date().getFullYear()} EnrolPulse · <a href="mailto:support@enrolpulse.com">support@enrolpulse.com</a></span>
        <span><Link to="/privacy">Privacy</Link><Link to="/terms">Terms</Link><Link to="/login">Sign in</Link><Link to="/signup">Start free</Link></span>
      </div></footer>
    </div>
  );
}
