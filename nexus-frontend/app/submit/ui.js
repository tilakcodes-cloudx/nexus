export const STU_CSS = `
.p-stu{min-height:100vh;background:radial-gradient(ellipse 100% 70% at 50% 0%,rgba(34,224,255,.07),#000 70%);padding:28px 16px 80px}
.p-stu .in{max-width:760px;margin:0 auto}
.p-stu .top{display:flex;align-items:center;gap:12px;margin-bottom:26px}
.p-stu .top .t1{font-family:'JetBrains Mono';font-size:9px;letter-spacing:.2em;color:var(--dim)}
.p-stu .top .t2{font-weight:700;font-size:14px}
.p-stu h1{font-size:34px;font-weight:800;line-height:1.1;margin:6px 0 10px;background:linear-gradient(110deg,#fff,#9fd8ff 55%,#f0abfc);-webkit-background-clip:text;background-clip:text;color:transparent}
.p-stu .lead{color:var(--dim);font-size:15px;line-height:1.6;margin-bottom:20px}
.p-stu .rules{border:1px solid var(--line);background:var(--glass);border-radius:14px;padding:16px 20px;margin-bottom:20px;font-size:13px;line-height:1.75;color:#c4ccdb}
.p-stu .rules b{color:var(--cyan)}
.p-stu .rules ul{padding-left:18px}
.p-stu .card{padding:22px;position:relative}
.p-stu label{display:block;font-family:'JetBrains Mono';font-size:10px;letter-spacing:.14em;text-transform:uppercase;color:var(--dim);margin:16px 0 6px}
.p-stu input,.p-stu textarea{width:100%;background:rgba(0,0,0,.35);border:1px solid var(--line);border-radius:10px;padding:12px 14px;color:#fff;font-family:'Inter';font-size:14px;outline:none}
.p-stu input:focus,.p-stu textarea:focus{border-color:rgba(34,224,255,.5)}
.p-stu textarea{min-height:110px;resize:vertical}
.p-stu .row{display:grid;grid-template-columns:1fr 1fr;gap:14px}
@media(max-width:640px){.p-stu .row{grid-template-columns:1fr}.p-stu h1{font-size:27px}}
.p-stu .go{margin-top:22px;width:100%;font-weight:700;font-size:14px;padding:14px;border:none;border-radius:11px;cursor:pointer;color:#001018;background:linear-gradient(100deg,#22E0FF,#A855F7)}
.p-stu .go:disabled{opacity:.6;cursor:not-allowed}
.p-stu .err{margin-top:16px;border:1px solid rgba(244,63,94,.4);background:rgba(244,63,94,.08);color:#ffc4cd;border-radius:10px;padding:12px 16px;font-size:13px;line-height:1.6}
.p-stu .err ul{padding-left:18px}
.p-stu .good{margin-top:16px;border:1px solid rgba(74,222,128,.4);background:rgba(74,222,128,.07);color:#c8f7d9;border-radius:10px;padding:12px 16px;font-size:13px;line-height:1.6}
.p-stu .hp{position:absolute;left:-9999px;width:1px;height:1px;opacity:0;overflow:hidden}
.p-stu .badge{display:inline-block;font-family:'JetBrains Mono';font-size:11px;letter-spacing:.1em;padding:5px 12px;border-radius:999px;border:1px solid currentColor;text-transform:uppercase}
.p-stu .kv{font-size:13px;line-height:1.8;color:#c4ccdb;margin-top:14px;word-break:break-word}
.p-stu .kv b{color:var(--dim);font-family:'JetBrains Mono';font-size:10px;letter-spacing:.12em;text-transform:uppercase;display:inline-block;min-width:110px}
.p-stu a{color:var(--cyan)}
.p-stu .note{margin-top:16px;border-left:3px solid var(--amber);background:rgba(251,191,36,.06);padding:12px 16px;font-size:14px;line-height:1.6;color:#f6e7bb;white-space:pre-wrap}
`;
