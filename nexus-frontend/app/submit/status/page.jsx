'use client';
import { useEffect, useState } from 'react';
import OrcaLogo from '@/components/OrcaLogo';
import { getSubmissionStatus, resubmitProject } from '@/lib/api';
import { STU_CSS } from '../ui';

const INFO = {
  submitted: ['Waiting for review', 'Your project is in the queue. The admin will review it and this page will update.', 'var(--amber)'],
  needs_changes: ['Changes requested', 'Read the note below, fix your repository, then send it back for review.', 'var(--pink)'],
  approved: ['Approved', 'Your project was approved and will be hosted soon. Check back on this page.', 'var(--cyan)'],
  live: ['Live', 'Your project is live.', 'var(--green)'],
  rejected: ['Not selected', 'This project was not selected for hosting.', 'var(--red)'],
  archived: ['Archived', 'This project is no longer hosted.', 'var(--dim)'],
};

export default function StatusPage() {
  const [token, setToken] = useState('');
  const [state, setState] = useState('loading'); // loading | ok | missing | error
  const [d, setD] = useState(null);
  const [form, setForm] = useState({ description: '', git_url: '', git_ref: '' });
  const [busy, setBusy] = useState(false);
  const [errs, setErrs] = useState(null);

  const load = async (t) => {
    const r = await getSubmissionStatus(t);
    if (r.ok) { setD(r.data); setForm((x) => ({ ...x, git_url: r.data.git_url || '', git_ref: r.data.git_ref || '' })); setState('ok'); }
    else if (r.status === 404) setState('missing');
    else setState('error');
  };
  useEffect(() => {
    const t = new URLSearchParams(window.location.search).get('token') || '';
    setToken(t);
    if (!t) { setState('missing'); return; }
    load(t);
  }, []);

  const resend = async () => {
    setBusy(true); setErrs(null);
    const body = { git_url: form.git_url, git_ref: form.git_ref };
    if (form.description.trim()) body.description = form.description;
    const r = await resubmitProject(token, body);
    setBusy(false);
    if (r.ok) { await load(token); return; }
    setErrs(r.data && Object.keys(r.data).length ? r.data : { detail: 'Could not send it. Try again.' });
  };

  const info = d ? (INFO[d.status] || [d.status, '', 'var(--dim)']) : null;
  return (
    <div className="p-stu">
      <style dangerouslySetInnerHTML={{ __html: STU_CSS }} />
      <div className="in">
        <div className="top"><OrcaLogo size={34} /><div><div className="t1">NEXUS // COLLEGE HOSTING</div><div className="t2">Your project status</div></div></div>
        {state === 'loading' && <p className="lead">Loading...</p>}
        {state === 'missing' && <div className="card"><h1>Link not found.</h1><p className="lead">This status link is wrong or incomplete. Use the exact link you were shown when you submitted. <a href="/submit">Submit a project</a></p></div>}
        {state === 'error' && <div className="card"><h1>Could not load.</h1><p className="lead">The server did not answer. Try again in a minute.</p></div>}
        {state === 'ok' && d && (
          <div className="card">
            <span className="badge" style={{ color: info[2] }}>{info[0]}</span>
            <h1 style={{ marginTop: 14 }}>{d.title}</h1>
            <p className="lead">{info[1]}</p>
            {d.status === 'live' && d.live_url && <div className="good">Your site: <a href={d.live_url} target="_blank" rel="noreferrer">{d.live_url}</a></div>}
            {d.review_note ? <div className="note">{d.review_note}</div> : null}
            <div className="kv">
              <div><b>Repository</b>{d.git_url}{d.git_ref ? ` (${d.git_ref})` : ''}</div>
              {d.requested_subdomain ? <div><b>Site name</b>{d.requested_subdomain}</div> : null}
              <div><b>Dockerfile</b>{d.dockerfile_found === true ? 'found' : d.dockerfile_found === false ? 'missing' : 'not verified yet'}{d.port ? `, port ${d.port}` : ''}</div>
              {d.notes ? <div><b>Notes</b>{d.notes}</div> : null}
              <div><b>Submitted</b>{new Date(d.created_at).toLocaleString()}</div>
            </div>
            {d.status === 'needs_changes' && (
              <>
                <label>Repository</label><input value={form.git_url} onChange={(e) => setForm({ ...form, git_url: e.target.value })} />
                <label>Branch or tag</label><input value={form.git_ref} onChange={(e) => setForm({ ...form, git_ref: e.target.value })} />
                <label>Message to the admin (optional)</label><textarea value={form.description} placeholder="What did you change?" onChange={(e) => setForm({ ...form, description: e.target.value })} />
                {errs && <div className="err"><ul>{Object.entries(errs).map(([k, v]) => <li key={k}>{String(v)}</li>)}</ul></div>}
                <button className="go" disabled={busy} onClick={resend}>{busy ? 'Sending...' : 'Send back for review'}</button>
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
