'use client';
import { useState } from 'react';
import OrcaLogo from '@/components/OrcaLogo';
import { STU_CSS } from '../ui';

const EXTRA = `
.p-stu h2{font-size:20px;font-weight:700;margin:30px 0 8px}
.p-stu p,.p-stu li{color:#c4ccdb;font-size:14px;line-height:1.7}
.p-stu ul{padding-left:20px;margin:8px 0}
.p-stu pre{background:rgba(0,0,0,.5);border:1px solid var(--line);border-radius:10px;padding:14px 16px;overflow:auto;font-family:'JetBrains Mono';font-size:12.5px;line-height:1.65;color:#cfe8ff;white-space:pre-wrap;word-break:break-word;margin:8px 0}
.p-stu .cp{position:absolute;top:14px;right:8px;font-family:'JetBrains Mono';font-size:10px;letter-spacing:.1em;padding:5px 10px;border-radius:7px;border:1px solid var(--line);background:rgba(255,255,255,.06);color:#c4ccdb;cursor:pointer}
.p-stu table{width:100%;border-collapse:collapse;margin:8px 0;font-size:13px}
.p-stu th,.p-stu td{border-bottom:1px solid var(--line);padding:9px 10px;text-align:left;color:#c4ccdb;vertical-align:top}
.p-stu th{font-family:'JetBrains Mono';font-size:10px;letter-spacing:.12em;text-transform:uppercase;color:var(--dim)}
.p-stu code{font-family:'JetBrains Mono';color:var(--cyan);font-size:12.5px}
`;

const STATIC_DF = `FROM nginxinc/nginx-unprivileged:alpine
USER root
RUN apk update && apk upgrade && rm -rf /var/cache/apk/*
USER 101
COPY index.html /usr/share/nginx/html/index.html
EXPOSE 8080
`;
const LOCAL = `docker build -t mysite .
docker run --rm --read-only --cap-drop ALL --user 10101 \\
  --tmpfs /tmp:size=16m --tmpfs /var/cache/nginx:size=16m \\
  -p 8080:8080 mysite`;
const PROMPT = `Create a Dockerfile in the root of this project. Requirements: the app must run as a non-root user; it must listen on 0.0.0.0 on port 8080; include a literal EXPOSE 8080 line (a number, not a variable); do not write files into the application folder at runtime (use /tmp if scratch space is needed); keep the base image packages up to date (for Alpine images run: apk update && apk upgrade; for Debian or Ubuntu images run: apt-get update && apt-get upgrade -y, as root, before switching to the non-root user); do not put passwords or keys in the image.`;

function Code({ text }) {
  const [c, setC] = useState(false);
  return (
    <div style={{ position: 'relative' }}>
      <pre>{text}</pre>
      <button className="cp" onClick={() => { try { navigator.clipboard.writeText(text); } catch (e) {} setC(true); setTimeout(() => setC(false), 1500); }}>{c ? 'Copied' : 'Copy'}</button>
    </div>
  );
}

export default function RulesPage() {
  return (
    <div className="p-stu">
      <style dangerouslySetInnerHTML={{ __html: STU_CSS + EXTRA }} />
      <div className="in">
        <div className="top"><OrcaLogo size={34} /><div><div className="t1">NEXUS // COLLEGE HOSTING</div><div className="t2">Student projects</div></div></div>
        <h1>Hosting guide for student projects.</h1>
        <p className="lead">The college hosts a selection of student projects. Your project must be dockerized: if you can build and run it in Docker on your own computer, it can run here. <a href="/submit">Go to the submit form</a></p>

        <h2>What a hostable project needs</h2>
        <ul>
          <li>A <b>public GitHub repository</b> with a file named <code>Dockerfile</code> in the root folder.</li>
          <li>An <code>EXPOSE</code> line in the Dockerfile with the port your app listens on, written as a <b>number</b> from 1024 to 65535, for example <code>EXPOSE 8080</code>. A variable like $PORT cannot be read.</li>
          <li>The app must listen on <code>0.0.0.0</code>, not only on localhost.</li>
          <li>It runs <b>without root</b> and with a <b>read-only filesystem</b>. It may write to <code>/tmp</code> (a small, temporary space) but not into its own folders. If it needs permanent storage, say so in the description.</li>
          <li>No passwords or keys in the repository.</li>
        </ul>

        <h2>Which port?</h2>
        <p>You choose it, then write the same number in two places: your app, and the <code>EXPOSE</code> line. If they differ, the site is deployed but does not answer.</p>
        <table>
          <thead><tr><th>Your app</th><th>Where the port is set</th></tr></thead>
          <tbody>
            <tr><td>Static website (nginx)</td><td>8080, already set in the template below</td></tr>
            <tr><td>Flask / Python</td><td>In your code or start command, for example gunicorn with bind 0.0.0.0:8000. Flask's own default is 5000, and it only listens on all addresses if you set host to 0.0.0.0.</td></tr>
            <tr><td>Node / Express</td><td>The number in your <code>listen(...)</code> call</td></tr>
            <tr><td>Anything else</td><td>Whatever number you tell the program to use</td></tr>
          </tbody>
        </table>

        <h2>Fastest path: a plain static website</h2>
        <p>Put your <code>index.html</code> in the repository root and add this <code>Dockerfile</code>. This exact file has been built and hosted on this platform.</p>
        <Code text={STATIC_DF} />
        <p>For more files, add one more COPY line per file or folder, for example <code>COPY style.css /usr/share/nginx/html/style.css</code>. The two package-update lines matter: the platform scans every image and refuses ones with serious known vulnerabilities that already have a fix, and updating packages is how you get the fix.</p>

        <h2>Using an AI assistant to write your Dockerfile</h2>
        <p>Do not just say "dockerize this". Paste this into your assistant (Antigravity, Cursor, Copilot, ChatGPT or similar), change 8080 to your port, then check that the result follows the rules above:</p>
        <Code text={PROMPT} />

        <h2>Test it on your computer first</h2>
        <p>This runs your image the way the platform does: not as root, with a read-only filesystem, and with small temporary folders. If it opens at <code>http://localhost:8080</code>, it should work here. Change 8080 to your port.</p>
        <Code text={LOCAL} />

        <h2>If something goes wrong</h2>
        <ul>
          <li><b>Refused when you submit:</b> the message says what to fix, usually a missing or wrong <code>EXPOSE</code> line.</li>
          <li><b>Build fails:</b> the admin sends you the error. It is the same error you would see running <code>docker build</code> yourself.</li>
          <li><b>Refused by the image scan:</b> your base image has a serious known vulnerability with a fix. Add the package-update line from the template, or use a newer base image.</li>
          <li><b>Site opens but is blank or shows an error:</b> the port in <code>EXPOSE</code> does not match the port your app really listens on, or the app is trying to write into a folder.</li>
        </ul>
        <p style={{ marginTop: 24 }}><a href="/submit">Submit your project</a></p>
      </div>
    </div>
  );
}
