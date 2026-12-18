import { Link } from "react-router-dom";

// DRAFT — for Pradeep/legal review only. Do not treat as published policy.
export function PrivacyDraft() {
  return (
    <main className="max-w-3xl mx-auto p-8">
      <p className="label-eyebrow">Draft — pending legal review</p>
      <h1 className="font-serif text-3xl my-4">Privacy Policy (Draft)</h1>
      <p>EnrolPulse processes agency and student data only to provide the
      recovery and commission-tracking service to the agency that supplied it.
      Student data belongs to the agency; it is not sold. Marketing audiences
      are built only from hashed identifiers for students with recorded
      marketing consent, and consent withdrawal removes them. Documents are
      stored in access-controlled object storage with signed, expiring links.
      Agencies may request export or deletion of their data.</p>
      <p className="mt-4 text-sm">Contact, retention periods, subprocessors and
      grievance details to be completed before publication.</p>
      <Link to="/login" className="text-brand">← Back to sign in</Link>
    </main>
  );
}

export function TermsDraft() {
  return (
    <main className="max-w-3xl mx-auto p-8">
      <p className="label-eyebrow">Draft — pending legal review</p>
      <h1 className="font-serif text-3xl my-4">Terms of Service (Draft)</h1>
      <p>EnrolPulse is provided to study-abroad agencies for lead recovery and
      commission tracking. Agencies are responsible for the accuracy and lawful
      basis of data they upload, including student consent. Fees, plan limits,
      liability, governing law and termination terms to be completed before
      publication.</p>
      <Link to="/login" className="text-brand">← Back to sign in</Link>
    </main>
  );
}
