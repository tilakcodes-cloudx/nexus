'use client';
import { useState } from 'react';
import OrcaLogo from '@/components/OrcaLogo';
import { submitProject } from '@/lib/api';
import { STU_CSS } from './ui';

const LABELS = { title: 'Project title', description: 'Description', student_name: 'Your name', email: 'Email', roll_no: 'Roll number', department: 'Department', guide: 'Guide', git_url: 'Repository', git_ref: 'Branch or tag', stack: 'Stack', requested_subdomain: 'Site name', detail: '' };
const EMPTY = { title: '', description: '', student_name: '', email: '', roll_no: '', department: '', guide: '', git_url: '', git_ref: '', stack: '', requested_subdomain: '', website: '' };

export default function SubmitPage() {
  const [f, setF] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [errs, setErrs] = useState(null);
  const [done, setDone] = useState(null);
  const [copied, setCopied] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  const send = async () => {
    setBusy(true); setErrs(null);
    const r = await submitProject(f);
    setBusy(false);
    if (r.ok) { setDone(r.data); return; }
    if (r.status === 404) { setErrs({ detail: 'Project submissions are not open on this site.' }); return; }
    setErrs(r.data && typeof r.data === 'object' && Object.keys(r.data).length ? r.data : { detail: r.error ? 'Could not reach the server. Check your connection and try again.' : 'Something went wrong. Try again.' });
  };

  const link = done && typeof window !== 'undefined' ? `${window.location.origin}/submit/status?token=${done.token}` : '';

  return (
    <div className="p-stu">
      <style dangerouslySetInnerHTML={{ __html: STU_CSS }} />
      <div className="in">
        <div className="top"><OrcaLogo size={34} /><div><div className="t1">NEXUS // COLLEGE HOSTING</div><div className="t2">Student projects</div></div></div>

        {done ? (
          <div className="card">
            <h1>Submitted.</h1>
            <p className="lead">Your project is in the review queue. <b style={{ color: '#fff' }}>Save this link.</b> It is the only way to see your status or answer feedback, and it will not be shown again.</p>
            <input readOnly value={link} onFocus={(e) => e.target.select()} />
            <button className="go" onClick={() => { navigator.clipboard && navigator.clipboard.writeText(link); setCopied(true); }}>{copied ? 'Copied' : 'Copy link'}</button>
            <div className="kv"><a href={link}>Open your status page</a></div>
            {(done.warnings || []).length > 0 && <div className="note">{done.warnings.join('\n')}</div>}
            {done.port ? <div className="good">Dockerfile found. It listens on port {done.port}.</div> : null}
          </div>
        ) : (
          <>
            <h1>Submit your project for hosting.</h1>
            <p className="lead">The college hosts a selection of student projects. Submitting does not guarantee hosting: the admin reviews every project and chooses what goes live.</p>
            <div className="rules">
              <b>What a hostable project needs</b>
              <ul>
                <li>A <b>public GitHub repository</b> with a <b>Dockerfile at the root</b>. This is checked automatically when you submit.</li>
                <li>The app must listen on a port of <b>1024 or higher</b>, declared with an <b>EXPOSE</b> line.</li>
                <li>It runs <b>without root</b> and with a <b>read-only filesystem</b>, so it must not write files into its own folders. If it needs storage, say so in the description.</li>
                <li>No passwords or keys in the repository.</li>
                <li>Not sure how? Read the <a href="/submit/rules">step-by-step hosting guide</a>.</li>
              </ul>
            </div>
            <div className="card">
              <div className="hp" aria-hidden="true"><label>Website</label><input tabIndex={-1} autoComplete="off" value={f.website} onChange={set('website')} /></div>
              <label style={{ marginTop: 0 }}>Project title</label><input value={f.title} onChange={set('title')} maxLength={120} />
              <label>What does it do?</label><textarea value={f.description} onChange={set('description')} maxLength={2000} />
              <div className="row">
                <div><label>Your name</label><input value={f.student_name} onChange={set('student_name')} /></div>
                <div><label>Roll number</label><input value={f.roll_no} onChange={set('roll_no')} /></div>
              </div>
              <div className="row">
                <div><label>College email</label><input type="email" value={f.email} onChange={set('email')} /></div>
                <div><label>Department</label><input value={f.department} onChange={set('department')} /></div>
              </div>
              <div className="row">
                <div><label>Guide (optional)</label><input value={f.guide} onChange={set('guide')} /></div>
                <div><label>Stack (optional)</label><input value={f.stack} placeholder="Flask, React, plain HTML..." onChange={set('stack')} /></div>
              </div>
              <label>GitHub repository</label><input value={f.git_url} placeholder="https://github.com/you/your-project" onChange={set('git_url')} />
              <div className="row">
                <div><label>Branch or tag (optional)</label><input value={f.git_ref} placeholder="main" onChange={set('git_ref')} /></div>
                <div><label>Preferred site name (optional)</label><input value={f.requested_subdomain} placeholder="mysite" onChange={set('requested_subdomain')} /></div>
              </div>
              {errs && (
                <div className="err"><ul>{Object.entries(errs).map(([k, v]) => <li key={k}>{LABELS[k] ? <b>{LABELS[k]}: </b> : null}{Array.isArray(v) ? v.join(' ') : String(v)}</li>)}</ul></div>
              )}
              <button className="go" disabled={busy} onClick={send}>{busy ? 'Checking your repository...' : 'Submit project'}</button>
              <p style={{ marginTop: 12, fontSize: 12, color: 'var(--dim)', lineHeight: 1.6 }}>If your project is hosted, its title, your name, your department and description are shown publicly on the <a href="/showcase">showcase</a>.</p>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
